"""A fake ``colab`` for pool tests: accounts, server assignments, and pruning.

The active account is read from the fake keyring's upstream credential. Server
assignments live in ``FAKE_COLAB_SERVER`` as {account: {endpoint: hardware}}.
Like Colab CLI's ``get_session``, a per-session command consults the server
only for records whose proxy token expires within 5 minutes (or has no
expiry): it refreshes those still assigned to the *current* account and prunes
the rest. Every call is logged as JSON lines.

Failure switches (environment variables):

- ``FAKE_COLAB_AUTH_FAIL=ACCOUNT[,...]``: ``sessions`` cannot log in. Like
  Colab CLI, with an empty state file it then prints "No active sessions found
  on server." and exits 0; with local records it exits 1.
- ``FAKE_COLAB_SESSIONS_FAIL=1`` / ``FAKE_COLAB_SESSIONS_GARBAGE=1``:
  ``sessions`` exits 1 / prints unparseable output with exit 0.
- ``FAKE_COLAB_NEW_FAIL_AFTER_ASSIGN=1``: ``new`` allocates the VM and writes
  its record, then exits 1.
- ``FAKE_COLAB_NEW_NO_RECORD=1``: ``new`` allocates the VM, writes no record,
  and exits 0.
- ``FAKE_COLAB_UNAVAILABLE=ACCOUNT[,...]``: ``new`` fails with HTTP 503 and
  reports the attempt count implied by ``COLAB_CLI_ASSIGN_RETRIES`` (default 3
  retries, i.e. 4 attempts).
"""

import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import keyring


def main() -> int:
    arguments = sys.argv[1:]
    if arguments[:1] != ["--config"]:
        return 2
    config = Path(arguments[1])
    subcommand = arguments[2]
    rest = arguments[3:]
    name = None
    if "-s" in rest:
        index = rest.index("-s")
        name = rest[index + 1]
        rest = rest[:index] + rest[index + 2 :]

    raw = keyring.get_password("google-colab-cli", "oauth_token")
    account = json.loads(raw)["token"].removeprefix("fake-access-") if raw else None
    server_path = Path(os.environ["FAKE_COLAB_SERVER"])
    server = json.loads(server_path.read_text()) if server_path.exists() else {}
    mine = server.setdefault(account, {})
    text = config.read_text() if config.exists() else ""
    records = json.loads(text) if text.strip() else {}
    started = time.time()

    def save():
        config.write_text(json.dumps(records))
        server_path.write_text(json.dumps(server))

    code = 0
    auth_failed = account in os.environ.get("FAKE_COLAB_AUTH_FAIL", "").split(",")
    if subcommand == "new":
        refused = os.environ.get("FAKE_COLAB_REFUSE", "").split(",")
        unavailable = os.environ.get("FAKE_COLAB_UNAVAILABLE", "").split(",")
        if account in refused:
            print("[colab] Allocation refused (precondition failed).", file=sys.stderr)
            code = 1
        elif account in unavailable:
            retries = max(0, int(os.environ.get("COLAB_CLI_ASSIGN_RETRIES", "3")))
            print(
                "[colab] Backend returned HTTP 503 while allocating runtime "
                f"(attempts={retries + 1}).",
                file=sys.stderr,
            )
            code = 1
        else:
            hardware = (
                rest[rest.index("--gpu") + 1].upper() if "--gpu" in rest else "NONE"
            )
            endpoint = f"ep-{name}-{account}"
            mine[endpoint] = hardware
            if os.environ.get("FAKE_COLAB_NEW_NO_RECORD") != "1":
                records[name] = {
                    "name": name,
                    "token": "proxy-secret-token",
                    "url": "https://proxy.invalid",
                    "endpoint": endpoint,
                    "token_expires_at": "2999-01-01T00:00:00Z",
                    "accelerator": hardware,
                }
            save()
            if os.environ.get("FAKE_COLAB_NEW_HANG") == "1":
                time.sleep(60)
            if os.environ.get("FAKE_COLAB_NEW_FAIL_AFTER_ASSIGN") == "1":
                print("[colab] Could not start the kernel.", file=sys.stderr)
                code = 1
            else:
                print("[colab] Session READY.")
    elif subcommand == "sessions":
        if os.environ.get("FAKE_COLAB_SESSIONS_FAIL") == "1":
            print("[colab] Could not list assignments.", file=sys.stderr)
            code = 1
        elif auth_failed and not records:
            # Colab CLI's sync_sessions() swallows the SystemExit raised by a
            # failed login when the local state file is empty.
            print("[colab] No active sessions found on server.")
        elif auth_failed:
            print("[colab] Authentication failed.", file=sys.stderr)
            code = 1
        elif os.environ.get("FAKE_COLAB_SESSIONS_GARBAGE") == "1":
            print("<html>Service temporarily unavailable</html>")
        elif not mine:
            print("[colab] No active sessions found on server.")
        else:
            names = {record["endpoint"]: key for key, record in records.items()}
            for endpoint, hardware in mine.items():
                label = "CPU" if hardware == "NONE" else hardware
                print(
                    f"[{names.get(endpoint, '?')}] {endpoint} | Hardware: {label} | "
                    "Shape: Standard | Variant: DEFAULT"
                )
    else:
        now = datetime.now(UTC)
        for key in list(records):
            expires = records[key].get("token_expires_at")
            if expires and datetime.fromisoformat(expires) - now > timedelta(minutes=5):
                continue
            if records[key]["endpoint"] in mine:
                records[key]["token_expires_at"] = (
                    now + timedelta(hours=1)
                ).isoformat()
            else:
                del records[key]
        save()
        if subcommand == "stop":
            failures = os.environ.get("FAKE_COLAB_STOP_FAIL", "").split(",")
            if name not in records:
                print(f"[colab] Session '{name}' not found.")
            elif name in failures or records[name]["endpoint"] in failures:
                print(f"[colab] Could not stop session '{name}'.")
                code = 1
            elif records[name]["endpoint"] not in mine:
                print("[colab] Unassign failed (404).", file=sys.stderr)
                code = 1
            else:
                del mine[records.pop(name)["endpoint"]]
                save()
                print("[colab] Session terminated.")
        elif subcommand == "exec" and os.environ.get("FAKE_COLAB_PRUNE_RECORD") == "1":
            records.pop(name, None)
            save()
            print(
                f"[colab] Session '{name}' appears to be lost (404/401). Cleaning up."
            )
            code = 1
        elif name not in records:
            print(f"[colab] Session '{name}' not found.")
            code = 1
        else:
            data = "" if sys.stdin.isatty() else sys.stdin.read()
            time.sleep(float(os.environ.get("FAKE_COLAB_DELAY", "0")))
            print(f"{subcommand} {name} on {account} args={rest} stdin={data.strip()}")
            if data.startswith("exit:"):
                code = int(data.split(":", 1)[1])
            if data.startswith("signal:"):
                os.kill(os.getpid(), int(data.split(":", 1)[1]))

    with Path(os.environ["FAKE_COLAB_LOG"]).open("a") as log:
        log.write(
            json.dumps(
                {
                    "account": account,
                    "subcommand": subcommand,
                    "name": name,
                    "args": rest,
                    "config": str(config),
                    "assign_retries": os.environ.get("COLAB_CLI_ASSIGN_RETRIES"),
                    "request_timeout": os.environ.get("COLAB_CLI_REQUEST_TIMEOUT"),
                    "start": started,
                    "end": time.time(),
                }
            )
            + "\n"
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
