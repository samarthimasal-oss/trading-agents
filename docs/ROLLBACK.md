# Rollback runbook

Use this when a config change, code update or state restore must be undone.
Run every command from the repository root. The system is PAPER/dry-run by
default; never force-push or reset a shared branch.

## 1. Stop new risk first

Stop the runner from the dashboard or `POST /api/v1/runner/stop`. If a runner
is running in a terminal, `Ctrl+C` is enough. Do not copy or delete `state/`
while it is still writing.

If positions are open and the change may affect exits, flatten them from the
Risk Centre (or `POST /api/v1/risk/emergency-close` with the confirmation
phrase) **before** restoring state. A rollback must never leave an old position
unmanaged.

## 2. Restore the config

The tuner writes `config.json.bak_pre_tune` before any accepted change. The
pre-upgrade backup is under `backups/2026-11-02/config.json`.

```powershell
# prefer the most recent tuner backup
Copy-Item config.json.bak_pre_tune config.json

# or the pre-upgrade backup
Copy-Item backups/2026-11-02/config.json config.json

python -m pytest tests/test_config_schema.py tests/test_rollback.py -q
```

`config.json` is local and never committed. If neither backup exists, restore
the values from the last known-good settings export; do not reconstruct them
from a report, because reports record only a config hash.

## 3. Roll back code

Prefer a revert commit so the history stays auditable:

```powershell
git log --oneline -5
git revert <bad-commit>
git push origin upgrade/performance-reliability
```

To run an older release, switch to its tag/branch instead of resetting:

```powershell
git switch <tag-or-branch>
python -m pytest -q
```

Do **not** use `git reset --hard`, `git clean -fdx`, or a force-push without
explicit approval. Those can destroy local config/state that is not tracked.

## 4. Restore state and guardian lockout

Stop the runner, make a safety copy of the current state, then restore only the
files that belong to the rollback:

```powershell
Copy-Item state/agents.sqlite state/agents.sqlite.before-rollback
Copy-Item state/live.json state/live.json.before-rollback
Copy-Item state/executor_state.json state/executor_state.json.before-rollback

Copy-Item backups/2026-11-02/state/agents.sqlite state/agents.sqlite
Copy-Item backups/2026-11-02/state/live.json state/live.json
Copy-Item backups/2026-11-02/state/executor_state.json state/executor_state.json
```

`state/agents.sqlite` contains the journal and the persisted guardian row. If
the restored row is an old lockout that should not apply today, flatten any
open positions first and clear it from the Risk Centre or:

```powershell
# authenticated; requires the dashboard token and mutation permission
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/api/v1/risk/reset-guardian
```

Token files (`state/ea_token.txt`, the dashboard token) are credentials. Restore
them only if the EA/dashboard clients still use the same values; otherwise
regenerate the EA token with `python main.py ea-token --force` and update the
dashboard token in its local config.

## 5. Verify before restarting

```powershell
python -m pytest -q
python scripts/audit_secrets.py
git status -sb
```

`python main.py check` additionally requires a running MT5 terminal and is the
final connectivity/symbol check. Start the runner in PAPER mode first and watch
the funnel before considering any live mode.

## 6. Drill record

The config and guardian-state restore paths are covered by
`tests/test_rollback.py` (2026-11-28): a patched config is restored byte-for-byte
from `config.json.bak_pre_tune`, and a guardian lockout is restored from a
copied `agents.sqlite`.

On 2026-12-03 a supervised demo-only open-position drill exercised the
Python-bridge side of a mid-trade rollback. The drill refused to run unless MT5
reported a demo account and the EA reported `mode=PAPER`, `dry_run=true`; it
left `config.json`, the strategy selection and the EA magic unchanged. Sequence:

1. Account 5057915388 (`MetaQuotes-Demo`) flat at 100,142.95; XAUUSD
   3764.98/3765.13 (15 pts).
2. Halted new EA entries, then placed one 0.01-lot BUY at 3762.70 with SL
   3760.13 and TP 3773.13 (ticket 59652569715).
3. Reconciled: broker and EA state both had the ticket, zero mismatches/unknown
   keys.
4. Stopped the Python bridge while the EA stayed attached; restarted it; the EA
   reconnected in ~6 s with the same PAPER/dry-run hello and magic (20261102).
5. Reconciled again: same ticket, SL/TP intact, zero mismatches.
6. Closed through the EA: `filled`, retcode `10009`
   (`TRADE_RETCODE_DONE`), then reconciled flat (0 positions, 0 orders,
   balance 100,143.08).

Scope and limits: this proves a Python bridge restart mid-trade, EA
reconnection/reconciliation, and EA-side close on a demo account. It does **not**
prove a full terminal/EA restart with an open position, or live
`missing_in_python` with a real position (that needs a second demo order and is
covered by a regression test). The recompiled two-way `SendReconcile` was
activated by a graceful terminal restart while flat; a raw loopback harness
confirmed the EA's own bootstrap/flat `[]` and phantom `missing_at_broker`.

A rollback during an open position should therefore still follow sections 1–5:
stop/halt new entries, flatten through the EA or Risk Centre, verify flat, then
restore state. Do not rely on a terminal restart to preserve an open position
until that drill has been run.
