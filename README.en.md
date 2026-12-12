# Colab Account Changer

**[中文](README.md) | English**

Multi-account manager for Google Colab CLI: switch accounts, check compute-unit balances, and manage sessions by name across accounts.

## Installation

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/):

```bash
uv tool install "google-colab-cli>=0.8.0"
uv tool install .
```

## Accounts

```bash
colab-account list --usage   # Import existing accounts and refresh balances
colab-account add            # Sign in (link copied to clipboard); alias defaults to the email name
colab-account add work       # Choose the alias
colab-account use work       # Switch accounts
colab-account current        # Show the active account
colab-account usage work     # Show one account's balance
colab-account remove work    # Remove an inactive account
```

## Session pool

`colab-pool` (same as `colab-account pool`) manages sessions by name and switches to the owning account automatically.

```bash
colab-pool new node-x --gpu g4              # Create a session on the primary account
colab-pool new --if-missing node-x --gpu g4 # Reuse if registered and alive
colab-pool new --single-attempt node-x -- --gpu g4  # Disable assignment POST retries only
colab-pool exec node-x -f train.py          # Run a script
colab-pool upload node-x data.tgz /content/data.tgz
colab-pool list                             # Balances and server instances per account
colab-pool stop node-x                      # Stop and deregister
colab-pool stop-all                         # Stop instances on every account
colab-pool reconcile                        # Find unregistered or vanished sessions
colab-pool primary work --threshold 3       # Set the primary account and threshold
colab-pool limits --max-per-account 6       # Session limits
colab-pool disable old --reason "quota"     # Disable an account
```

See `--help` for all options. `--single-attempt` only passes `COLAB_CLI_ASSIGN_RETRIES=0` to that `colab new` subprocess so a compatible [`google-colab-cli >= 0.8.0`](https://github.com/googlecolab/google-colab-cli/blob/v0.8.0/docs/01_session_management.md#http-timeout-and-allocation-recovery) skips assignment POST retries on 502/503/504 or read timeout; it does not change request timeouts or bound total command duration, and other CLIs ignore it. If `new` exits `1` on 503, timeout, or another ambiguous error (distinct from exit `69` for capacity or limit refusals), a timed-out POST may still leave an unrecorded server VM—run `colab-pool reconcile --all` to check account and server state before another attempt instead of retrying in a loop or switching accounts to work around limits. See the [Wiki](https://github.com/mizorewww/colab-account-changer/wiki) for detailed behavior, and [skills/colab-pool](skills/colab-pool/SKILL.md) for operating rules aimed at AI agents.
