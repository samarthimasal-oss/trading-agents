# V2 Implementation Plan

Branch: `upgrade/next-generation`
Foundation: `upgrade/performance-reliability` @ `333f552`
Audit: `docs/UPGRADE_AUDIT.md`
Design: `docs/ARCHITECTURE.md`

The plan is incremental. Every phase leaves the suite green and the legacy
path working. Live execution is opt-in and remains disabled by default.

## Phase 0 — Audit and design (done)

Deliverables:

- foundation branch verified and `upgrade/next-generation` created;
- `docs/UPGRADE_AUDIT.md`: inventory, live path, gaps, risks;
- `docs/ARCHITECTURE.md`: target layers, contracts, invariants;
- this plan.

Exit gate: documents reviewed; no code behaviour changed.

## Phase 1 — Trade journal (done when tests pass)

Why: performance attribution and the dashboard both need closed trades, not
just order fills.

Tasks:

1. Add `trades` table to `core/state_store.py` (created automatically for
   existing databases).
2. Add store methods: `open_trade`, `update_trade_extremes`, `close_trade`,
   `open_trades`, `trade_history`, `trade_stats`.
3. Add `core/trade_journal.py`:
   - `record_entry(plan, position, quote)`;
   - `observe(position, price)` → MFE/MAE in R;
   - `note_exit_reason(position_id, reason)`;
   - `sync(open_positions, history_rows)` → close rows, fill exit price/net;
   - `stats()`.
4. Extend `TradePlan` with optional attribution fields (`strategy`, `setup_id`,
   `regime`, `session`, `ai_confidence`, `ai_verdict`).
5. Wire the journal into the runner after a confirmed fill and on every poll.
   Journal failures must never stop the loop.
6. Tests: schema migration, R/MFE/MAE maths, sync with broker history, stats,
   no crash on missing history.

Exit gate: a fake entry/exit lifecycle produces one complete trade row.

## Phase 2 — Risk governor (done when tests pass)

Why: one module must own the final approve/reject decision.

Tasks:

1. `core/risk_governor.py` with `RiskGovernor`, `GovernorDecision`,
   `GovernorCheck`.
2. Persisted state: emergency stop, loss streak, lockout, day start, peak.
3. Checks: emergency, account, daily loss, drawdown, margin, spread,
   slippage, position limits, duplicate, gross exposure, per-trade risk,
   stop distance, R:R, loss streak, daily trade count, funded caps.
4. `note_entry()`, `note_result()`, `emergency_stop()`, `resume()`, `status()`.
5. Unit tests for every rejection path and for scaling.
6. Wire into the V2 pipeline only. Guardian stays as the account backstop.
7. Dashboard/status API exposes `status()`.

Exit gate: no V2 plan reaches the executor without a passing decision; a
rejected decision carries a reason for every failed check.

## Phase 3 — AI veto (done when tests pass)

Why: the requirement allows AI to reject, never to choose.

Tasks:

1. `core/ai_veto.py` with `AIVeto`, `AIVetoResult`, metadata validation.
2. Artifact + metadata format documented; model loaded read-only.
3. Refuse models with no OOS metrics, no feature list or too-low AUC.
4. `evaluate(features)` returns allow/reject with probability and reason.
5. Default disabled; missing model is not an error.
6. Tests with a tiny fake estimator: below threshold rejects, above allows,
   missing features fail closed, missing metadata refuses to load.
7. Add veto counts to the journal/dashboard.

Exit gate: AI cannot return a direction or a volume; every rejection is
explainable and recorded.

## Phase 4 — Arbiter and live pipeline (done when tests pass)

Why: connect the research engines to live decisions without silent behaviour
changes.

Tasks:

1. `strategies/promotion.py`: read `research/strategy_status.json`, require
   `live` + passing trial + matching digest, expose `approved_engines()`.
2. Extend `StrategyArbiter`: allowed engines, cooldowns, open-setup dedup,
   one-decision cap, conflict rejection reasons.
3. `core/strategy_pipeline.py`: evaluate → arbitrate → AI veto → plan →
   governor → `PipelineDecision`.
4. `runner.py`: add `strategies.live_enabled` branch. When false, run the
   legacy path exactly as before. When true, use the pipeline for entries and
   keep executor/guardian exits.
5. Journal every decision stage in `evaluations` (`strategies`, `arbiter`,
   `ai`, `governor`, `execution`).
6. Tests with fake strategies/account/broker: no promoted engines → flat;
   promoted engine → plan; AI veto → flat; governor reject → flat; happy path
   → executor called once.
7. Ensure funded gate still runs first.

Exit gate: enabling V2 with zero promoted engines never trades; enabling one
promoted engine produces at most one governed plan per bar.

## Phase 5 — Validation and promotion evidence (done; no engine promoted)

Why: no engine should be promoted on in-sample results.

Tasks:

1. Ensure replay/walk-forward reports include costs, OOS/holdout, drawdown,
   frequency, session and regime stats (already present; verify).
2. Add a `strategy_status.json` schema and a helper to write entries from a
   trial/report.
3. Add a promotion CLI/check that refuses mismatched source digests.
4. Run the five engines on XAUUSD with realistic costs across multiple
   windows; report negative results honestly.
5. Do not promote any engine unless a pre-registered forward trial passes.

Exit gate: status file and live allowlist are consistent; no unvalidated
engine can be enabled.

## Phase 6 — Dashboard and operations (done)

Tasks:

1. FastAPI endpoints: governor status, AI status, strategy promotion status,
   journal trades/stats.
2. React views: risk/governor panel, AI panel, strategy status, trade journal.
3. Emergency stop / resume controls routed through the governor.
4. Keep start/stop/reset and the existing funded pill working.
5. Ensure the dashboard journal adapter stays read-only.
6. Demo smoke test: start in dry-run, verify no critical errors, then a short
   demo run with explicit approval.

Exit gate: controls work, governor cannot be bypassed, demo run has no
critical errors.

## Phase 7 — Cleanup and final report (done)

Tasks:

1. Remove duplicate/dead live code only after confirming it is unused.
2. Keep research history, audits and failed trials.
3. Update run instructions and configuration examples.
4. Run the full suite and record exact results.
5. Produce the final report: inspected work, foundation, changes, tests,
   backtests, limitations, remaining tasks, run instructions.
6. Commit and push with verified remote state.

Exit gate: clean working tree, full suite green, remote head matches local.

## Test strategy

- Unit tests for pure logic: governor, arbiter, AI veto, journal maths,
  promotion.
- Integration tests with fakes: pipeline decisions, runner branch, executor
  call count, journal lifecycle.
- Regression: the original 472 tests keep passing; V2 and post-merge work add
  97 tests (569 total at the latest run).
- Research: replay + walk-forward with costs; negative results are valid
  outcomes and must be reported.
- Demo: dry-run first; live demo only with explicit user approval.

## Validation evidence (2026-12-13)

- Full suite: `540 passed`.
- Legacy XAUUSD M15 replay, offline cache 2026-06-22..2026-10-26, costs
  (spread floor 20 pts, commission $7/lot round turn, 2 pts slippage):
  **1289 trades, 16.1/day, win 36.8%, net -$15,631, PF 0.96, max DD 30.4%,
  expectancy -0.01R**. Gross was -$10,431 and commission $5,200.
- Forward window 2026-10-26..2026-12-09 on the unchanged live config:
  **455 trades, net -0.178R, PF(R) 1.00, bootstrap interval [-0.087, +0.086],
  verdict FORWARD FAIL**. The pass gates require positive net R, PF > 1 and a
  bootstrap low above zero.
- Session/regime split is written into every backtest report
  (`by_session`, `by_regime`, `by_session_regime`, `trades_per_day`).
- Demo dry-run (`main.py run --dry-run --once`) completed one cycle on
  MetaQuotes-Demo with no traceback and no orders sent. The legacy path
  proposed three entries and blocked USDJPY on the dead-market gate.
- All five registered trials are `fail`; `research/strategy_status.json`
  promotes nothing. The V2 path is flat when enabled today. The newest trial
  pre-registered H4-aligned SMC on the frozen forward window: 32 aligned trades,
  -4.45R, PF 0.71, every gate failed.
  See `docs/reports/xauusd-htf-smc-2026-12-14.md`.

### Additional evidence (2026-12-15)

- Native EA compiled (0 errors, 0 warnings) and soaked in the MT5 Strategy
  Tester: XAUUSD M15, 2026-10-01 → 2026-12-01, every-tick generation. 125
  trades in 60.2 days, no runtime errors, no structural defects, money and R
  totals reconcile exactly. Net **+1.97R** (PF 1.05, max DD 7.84R / 3.89%)
  with **t-stat 0.21**, so this is execution coverage, not edge evidence.
  See `docs/reports/phase3_ea_soak_2026-12-15.md`.
- Read-only broker execution audit (new
  `scripts/broker_execution_audit.py`): account/terminal switches, trade mode,
  volume limits, stops/freeze, filling modes, swaps, spread gates and
  value-per-point consistency. All four config symbols pass; no orders placed,
  so fill quality, slippage and commission remain unaudited. See
  `docs/reports/broker-execution-audit-2026-12-15.md`.
- Full suite after both: **569 passed**; `config.json` hash unchanged.

## Rollback

- Set `strategies.live_enabled=false` to return to the legacy path.
- The governor has no bypass flag: emergency/lockout state must be reviewed
  and cleared explicitly (`core.governor_status.request_resume` or the
  dashboard). Removing the state file while the runner is live is unsupported.
- `git revert` the phase commit; funded gate and guardian are untouched.
- The governor state file can be deleted to clear a lockout after review.

## Status board

| Phase | Status |
|---|---|
| 0 Audit/design | done |
| 1 Trade journal | done |
| 2 Risk governor | done |
| 3 AI veto | done |
| 4 Arbiter/pipeline | done |
| 5 Validation/promotion | done; no engine promoted |
| 6 Dashboard | done: governor/risk/AI/trade journal + HALT/resume in Flask; FastAPI trades/risk + governor-stop/resume + read-only `GET /ai`; React risk-governor panel, Trade Journal and AI Veto view (metadata gate + live counters) built |
| 7 Cleanup/report | done: docs, final report, tests, demo smoke |

Post-plan verification (2026-12-15): native EA soak completed (125 trades, no
runtime or structural errors, +1.97R, t=0.21 — soak evidence, not edge) and the
read-only broker parameter audit passed on all four symbols. A fill-level
execution audit and the legacy live-path decision remain open.

Filter/management study (2026-12-16): cached-vote replay across dev, the spent
October–December forward window and one year of H1 shows relaxing the consensus
threshold, dead-market gate, cooldowns or exit management does not produce a
robust improvement; strength is not monotonic in outcomes and cooldown optima
flip between windows. Only London + overlap entries (07–16 UTC) with a 4-ATR
target improved risk-adjusted metrics in all three windows (dev +0.025R,
later +0.069R, H1 +0.040R; lower max drawdown), but all bootstrap CIs cross
zero. Verdict: **NO CHANGE to `config.json`**; the candidate is isolated in a
local `config.paper-candidate.json` and pre-registered for a fresh forward test
from 2026-12-17
(`docs/reports/legacy-london-tp4-forward-trial-2026-12-16.md`). The dry-run
runner service now accepts a validated `config*.json` name (default unchanged),
research replay gained opt-in `session_allow` / `max_trades_per_day` /
`loss_cooldown_seconds` / `opposite_close` flags, and the pre-registered
collector/evaluator is `scripts/legacy_london_tp4.py` (`collect` after the
cutoff, operational `status`, hard-gated `evaluate --record` from 2027-01-27
23:59 UTC with all seven gates and tick-median sensitivity). The evaluator
also freezes the vote-generating quant indicator parameters so the tagged
signal cache cannot drift. A tick fetch failure in any chunk aborts
evaluation instead of silently skipping gate 7. The evaluator refuses source
digest drift against the registered `code_digest` before touching caches or
MT5 and before recording a result, and online evaluation always refetches
tick stats instead of reusing a possibly partial CSV. The legacy Flask
dashboard also refuses live runner starts with `live_disabled`. The FastAPI
console also renders the read-only Kronos forecast scorecard
(`GET /learning/kronos-scorecard`) in the Learning Centre, fill-quality
telemetry (`GET /fills` plus an Overview panel) and the pre-registered
forward-trial coverage panel (`GET /trial/status`, operational fields only) on
the Strategy Desk, and a System & Logs page over health checks, runtime paths
and tailed runner/dashboard/watchdog logs. Overview and Live Trading treat an
unavailable MT5 account or position fetch as unknown/unavailable (never flat or
zero P/L), and the dashboard's read-only MT5 adapter reconnects once after a
terminal-restart IPC/initialization failure before retrying the read. Shared
web formatters treat blanks/non-finite values as `—` and normalise `-0`, symbol
pickers list configured symbols before the default, and the candle chart drops
malformed forecast rows. Unavailable journal/fill data stays explicitly unknown on
Funnel, Journal, Overview, Risk Centre and Learning Centre: order tiles, closed-trade
rates and daily budget-used show `—` instead of zeros, missing equity yields
`daily_loss_limit_usd: null`, and failed/unreadable journal or deal-history reads
render an error state rather than an empty-state claim. The read-only journal
adapter distinguishes a missing journal, a corrupt/unreadable file and a file
with no schema, and journal endpoints plus Overview, Live Trading, Committee and
Execution Quality expose per-source availability and reasons so a corrupt
database never renders as empty activity, equity, fills or decisions. The
read-only Kronos scorecard, committee board, AI-veto live snapshot and risk
governor also report an unreadable/corrupt state file with a reason instead of
pretending it is empty, a fresh governor state or a clear board; corrupt
research overrides are surfaced on the Strategy Desk and block scans, replays
and override writes rather than being silently treated as defaults. A corrupt
runner pid file (`state/dashboard.json`) is reported as an unknown runner state
and makes starts and settings saves fail closed, so the watchdog cannot spawn a
duplicate runner. Wrong-shaped `news_calendar.json` or `kronos_tf_cache.json`
payloads render as unavailable with the reason instead of raising, and a
`config.json` that is not a JSON object or has a wrong-shaped top-level
section (for example `trading` as a list) is rejected with `503 config_invalid`
naming the sections; `/health` reports `config.ok=false` and degrades, while
startup tolerates malformed sections and uses safe loopback bridge defaults.
The read-only Math Diagnostics service, `/math` page and CLI
(`scripts/math_diagnostics.py`) expose descriptive statistics over 12
allow-listed spent caches (never `trial1`): Hurst/DFA, robust variance ratios,
block-bootstrap and split-half checks, realized/Parkinson/Garman-Klass/
Rogers-Satchell volatility, Jarque-Bera, ARCH-LM and squared-return memory,
leverage proxies, one-bar historical VaR/expected shortfall, causal EWMA
volatility scaling (lambda 0.94) re-tests and Hill/Pareto EVT 99% tails; they
change no strategy or permission. The full suite is **719 passed** (web 127
across 31 test files, typecheck and build pass).

## Where the V2 pieces live

| Piece | Module | Default |
|---|---|---|
| Trade journal | `core/trade_journal.py`, `trades` table | always on (failure-safe) |
| Risk governor | `core/risk_governor.py`, `state/governor_state.json` | always evaluated in V2 |
| AI veto | `core/ai_veto.py`, `models/ai_veto.joblib` + `.json` | disabled |
| Promotion gate | `strategies/promotion.py`, `research/strategy_status.json` | nothing promoted |
| Arbiter extensions | `strategies/arbiter.py` | research defaults |
| Live pipeline | `core/strategy_pipeline.py` | off until `strategies.live_enabled` |
| Runner wiring | `runner.py` (`_build_pipeline`, `_v2_cycle`) | legacy path |
| Operator controls | `core/governor_status.py`, `state/*.flg` | flags consumed once |
| Flask dashboard | `dashboard.py` (`/api/governor`, `/api/trades`, halt/resume) | reads only |
| FastAPI console | `api/routers/control.py`, `api/services/risk_service.py` | reads only |

## Enabling the V2 entry path

1. A trial must be registered and pass with costs, out-of-sample and the
   deployed source digest (`research/trials/trials.jsonl`).
2. Record the promotion explicitly with
   `strategies.promotion.record_engine_status(...)`.
3. Add the engine to `strategies.live_engines` and set
   `strategies.live_enabled=true`.
4. Leave `ai.enabled` false until a calibrated model with a recorded
   out-of-sample AUC exists. If it is enabled without a valid artifact, the
   pipeline fails closed and does not trade.
5. Start with `--dry-run`; the legacy path is untouched while
   `strategies.live_enabled=false`.

Current evidence: five registered trials are `fail`, one pre-registered
London + 4-ATR trial is `pending` until 2027-01-27 23:59 UTC, and the signal
study returned NO INFORMATION, so `research/strategy_status.json` deliberately
promotes nothing. The V2 path, when enabled today, stays flat. The H4-aligned
SMC trial is also negative and underpowered, so `htf_filter` stays off. The
2026-12-15 EA soak (+1.97R, t=0.21) does not change this: it validates
execution paths, not edge.

