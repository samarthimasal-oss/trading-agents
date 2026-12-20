# Operations: dashboard, paper runner and trial collection

This page covers the local processes that keep the pre-registered forward
trial observable. Nothing here can promote a strategy, change `config.json`
or place a live order.

## What runs locally

| Process | Purpose | State |
|---|---|---|
| `python -u main.py dashboard` | FastAPI + React console on `127.0.0.1:8766` | `state/dashboard.log`, `state/dashboard.err.log` |
| `python -u main.py run --dry-run --config config.paper-candidate.json` | Paper runner; no real orders | `state/dashboard.json`, `state/run.log` |
| MT5 terminal | Demo login and market data | terminal-managed |
| `scripts/legacy_london_tp4.py` | Collects post-cutoff trial bars and later evaluates the frozen gates | `state/bt_XAUUSD_trial1.csv`, `state/bt_sig_XAUUSD_trial1.pkl`, `state/legacy_london_tp4_collection.json` |

The runner is always started in DRY-RUN mode. The API refuses live starts with
`403 live_disabled`, and the watchdog has no live code path.

## Watchdog

`scripts/ensure_services.ps1` checks the dashboard health endpoint and the
runner PID, then restarts only what is missing:

- dashboard down and no dashboard process: start it and wait for `/health`;
- dashboard process present but unhealthy: log it and do **not** spawn a
  duplicate;
- runner missing or dead: POST `/api/v1/runner/start` with `mode=dry-run` and
  `config.paper-candidate.json` (when that file exists);
- otherwise: stay quiet.

Run it manually:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ensure_services.ps1
```

Log: `state/watchdog.log`. Exit code `0` means healthy or repaired; `1` means
an action failed and needs a human look. The dashboard's **System & Logs** page
tails this watchdog log alongside the runner, bridge and dashboard logs, and
shows the live health checks and runtime paths.

Pause automatic restarts (for example while editing config or testing by
hand):

```powershell
New-Item -ItemType File -Path state/watchdog.disabled
# ... work ...
Remove-Item state/watchdog.disabled
```

The scheduled task runs every 10 minutes with `StartWhenAvailable`, so a
missed run catches up after sleep or logout.

## Scheduled tasks

Created with Windows Task Scheduler under the current user:

| Task | Schedule | Command |
|---|---|---|
| `TradingAgents Paper Watchdog` | every 10 minutes | `scripts/ensure_services.ps1` |
| `TradingAgents Trial Collect` | daily at 05:45 local (00:15 UTC for IST) | `python -m scripts.legacy_london_tp4 collect` |

Inspect them:

```powershell
Get-ScheduledTask -TaskName "TradingAgents*" | Select TaskName, State
Get-ScheduledTaskInfo -TaskName "TradingAgents Paper Watchdog"
Get-ScheduledTaskInfo -TaskName "TradingAgents Trial Collect"
```

Remove them (this does not stop the running processes):

```powershell
Unregister-ScheduledTask -TaskName "TradingAgents Paper Watchdog" -Confirm:$false
Unregister-ScheduledTask -TaskName "TradingAgents Trial Collect" -Confirm:$false
```

`Trial Collect` only fetches fresh post-cutoff XAUUSD M15 bars and rebuilds the
tagged signal cache. It never evaluates trades, never writes the trial
registry and never touches `config.json`. The evaluator still refreshes bars
online at evaluation time, so a missed daily collection does not silently
change the pre-registered window.

## Manual checks

```powershell
python -m scripts.legacy_london_tp4 status
python main.py check
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8766/api/v1/health
```

`status` reports coverage only (registration, digest match, evaluation lock,
fresh bars and cache period). Do **not** run `evaluate`, `replay` or
`backtest` on `trial1` bars before `2027-01-27 23:59 UTC`; interim R-multiple
and P&L are intentionally hidden.

`/api/v1/health` includes a `config` check: `ok: true` only when `config.json`
is a readable JSON object whose top-level sections have object shapes. A
corrupt, missing or wrong-shaped config makes the overall status `degraded`
and the settings/risk/strategy endpoints return `503 config_invalid` with the
offending section names. Fix `config.json` (or restore a backup) before
restarting services; the dashboard itself stays reachable for inspection.

## Recovery

If the dashboard is unhealthy but a process is still present, inspect
`state/dashboard.err.log`, stop that PID, and rerun the watchdog. If the runner
dies, the watchdog restarts it; if it repeatedly dies, inspect
`state/run.log` and leave the trial cache alone.

If MT5 is logged out or closed, start it and confirm the demo login
`5057915388`; then run `collect` manually and check `status`. A collection
started while MT5 is still loading can fetch stale bars, so rerun it once the
terminal reports connected.
