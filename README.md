# TradingAgents for MetaTrader 5

A multi-agent autonomous trading system for your MetaTrader 5 account. Five
quant agents propose trades, a risk agent sizes and filters them, and an
executor places market orders with broker-side SL/TP and closes on opposite
consensus. **Kronos forecasts are display/scorecard telemetry only** (they do
not vote or trigger exits), and a guardian watches over the whole account. A
local web dashboard gives you the live picture.

**Current focus: XAUUSD (gold), intraday.** XAUUSD is the default primary
symbol; FX pairs remain available as secondary instruments. The project is
being upgraded in phases toward five independent strategies, validated ML,
an independent risk governor and a native MQL5 EA. Read the plan before
running anything:

- [`PROJECT_AUDIT.md`](PROJECT_AUDIT.md) — verified findings and P0/P1/P2 backlog
- [`EXISTING_ARCHITECTURE.md`](EXISTING_ARCHITECTURE.md) — how the current system works
- [`UPGRADE_ROADMAP.md`](UPGRADE_ROADMAP.md) — phased plan and acceptance tests
- [`REPOSITORY_EVALUATION.md`](REPOSITORY_EVALUATION.md) — reference-repo reuse decisions and licenses

**Lean legacy path (2026-12-22):** the active legacy cycle now runs the five
quant agents only. The dead-market ATR veto, trading-hours/cooldown gates,
legacy news blackout, Kronos voting/confluence/exit-watch and live
partial/breakeven/trailing/time-stop management are removed; broker SL/TP,
opposite-consensus closes and all risk/safety checks remain. Old config keys
are still accepted. See
[`docs/reports/lean-legacy-agent-2026-12-22.md`](docs/reports/lean-legacy-agent-2026-12-22.md).

**Phase 1 is complete on branch `upgrade/phase-1-foundation`:** the backtest
import collision is fixed, guardian lockouts survive restarts, sizing and
stops use the last **closed** bar, quotes are quarantined per symbol, config
is validated at startup, and the foundation `pytest` suite is green.

**Phase 2 implementation is complete on branch `upgrade/phase-2-strategies`:** a closed-bar
market-data engine, causal feature layer, market-structure detectors, five
independent strategy engines, a deterministic arbiter, and a conservative
research replay with per-strategy metrics. The engines are **research-only**:
live execution still uses the legacy quant/Kronos path. The 2026-11-12
walk-forward/holdout run (12,000 XAUUSD M15 bars, four expanding folds plus an
untouched 25% holdout) **failed 7 of 9 gates** — OOS 327 trades, -6.87R,
PF 0.95; holdout 102 trades, -8.52R, PF 0.83 — so no engine is wired into live
execution. See section 6 and
[`docs/reports/phase2_walkforward_2026-11-12.md`](docs/reports/phase2_walkforward_2026-11-12.md).

**Phase 3 native EA implementation is complete on the same branch:** an MQL5
Expert Advisor with native five-strategy signals, broker-side SL/TP, risk
sizing, partial/breakeven/trailing/time exits, idempotent intents, halt/resume,
reconciliation and Strategy Tester reports. It compiles with zero errors and
zero warnings and runs in the tester without Python. The Python↔EA PAPER
smoke test passed on 2026-11-11 (dry-run ack, duplicate rejection,
bridge-restart reconnect, zero-mismatch reconciliation). The three older
in-sample tester passes lost money; the 2026-12-15 soak was break-even within
noise (+1.97R, t=0.21, 125 trades) with no runtime or structural errors, which
validates execution paths rather than edge. The EA stays PAPER/dry-run by
default and is not authorised for live trading.
Reports: [`docs/reports/`](docs/reports/README.md). Protocol:
[`docs/PROTOCOL.md`](docs/PROTOCOL.md). See section 7.

**Reliability/performance upgrade (`upgrade/performance-reliability`):**
broker-calculated
sizing from the actual entry/SL with round-down and min-lot rejection,
deal-confirmed execution and reconciliation, real-data funnel analytics, and a
causal research replay with gap fills, next-bar spread, commission/slippage,
live partial/breakeven/trailing/time-stop parity, no pre-entry stop management
and M5/M15 caches. The 2026-11-26 measurement found that the old engine booked
$23,303 of stops better than the bar open; after correcting that and charging
labelled costs, all four symbols are negative (aggregate -$169,409, PF 0.75),
so nothing is promoted. A follow-up cost-aware train/validation/holdout study
of 119 challengers also failed every profit gate on the untouched holdout, and
its aggregate winner worsened XAUUSD, so the tuner now also gates on the
primary symbol; `config.json` was not changed. The holdout was then replayed
with 10.1M real XAUUSD ticks (100% bar coverage) and variable per-bar spread;
every tick scenario was more negative than the recorded-spread replay, so the
primary-symbol gate fails more strongly. Research reports now embed
data/config/code manifests for reproducibility. Full numbers and caveats:
[`docs/reports/upgrade-performance-reliability.md`](docs/reports/upgrade-performance-reliability.md).

```
                       +-----------------------+
  MT5 market data ---> |  Quant agents         |  trend / momentum / reversion
                       |  + breakout / pullback|  / breakout / pullback
                       +----------+------------+
                                  v  consensus (strength + confidence)
                       +-----------------------+
                       |  Risk agent           |  sizing, quote/spread,
                       +----------+------------+  position caps, margin/equity
                       +-----------------------+
                       |  Executor             |  --> MT5 terminal API
                       |  (market orders with  |      broker SL/TP
                       |   SL/TP, opposite-    |
                       |   consensus close)    |
                       +----------+------------+
                                  ^  override
                       +-----------------------+
                       |  Guardian             |  daily-loss + max-drawdown
                       |  (account supervisor) |  -> flatten + lockout
                       +-----------------------+

  H1/H4/D1 + M15 Kronos forecasts -> dashboard / scorecard only (no vote, no exits)
```

## Run the dashboard

### The Lean Ledger (branch `simplify/agent-filters`)

This branch ships its own read-only observatory, built from scratch with
Flask and vanilla HTML/CSS/JS under `leanboard/` (no React/Tailwind, no
`web/dist` assets, no build step):

```powershell
python -m leanboard --config config.json --port 8767
```

It binds to loopback only (`127.0.0.1:8767`) and exposes GET routes only:
`/api/board`, `/api/voices/<symbol>` and `/api/health`. The page recomputes
the five `agents.quant` voices live from closed bars (the forming bar is
discarded), and shows the weighted consensus against its threshold,
quote/spread quarantine, ATR SL/TP geometry, the price tape with EMA
overlays, runner board and Kronos telemetry (display only), Guardian,
governor and active risk limits, broker positions, the pending `trial1` lock,
the runner journal and the branch's removed-vs-kept manifest. It also shows
structural consensus warnings (single-voice clears, active quorum, opposition,
freshness of blended confidence), closed-bar consensus persistence (current
run, direction flips, 24-bar history; descriptive, not a forecast), an
entry-side quote-spread hurdle shown as % of stop/target distance (not a gate;
excludes commission, slippage, swap and exit costs), and a read-only research
dossier with the current "no validated positive edge" verdict, the official
trial counts (0 passed / 5 failed / 1 sealed), all five rejected pre-registered
lab holdouts from
[`docs/research-labs-2026-12-24.json`](docs/research-labs-2026-12-24.json),
and verified external-repository metadata from
[`docs/external-repos-2026-12-23.json`](docs/external-repos-2026-12-23.json);
no external code is installed or imported. Removed config keys are not
advertised as active limits. Reproduce the spent-sample structure and
consecutive-bar stability audit with `python scripts/voice_quality_audit.py`
(`--no-stability` skips the stability pass; descriptive only; never reads
`trial1`).

There is no order entry, runner control, settings write or live switch. A
missing feed or journal is shown as unavailable, never invented. Strict CSP
and security headers are set by `leanboard/app.py`; `config.json` is read for
non-secret display settings only and credentials never enter API payloads.
Tests: `python -m pytest tests/test_leanboard.py tests/test_voice_quality_audit.py`.
The separate fake-broker-only reproducer
`python scripts/execution_risk_audit.py` documents post-freeze execution and
indicator edge cases (expected exit code 1 while defects remain); it never
connects to MT5, places orders or reads `trial1`. See
[`docs/reports/execution-risk-audit-2026-12-24.md`](docs/reports/execution-risk-audit-2026-12-24.md).

The legacy Flask dashboard remains available while the Phase 7 React console
reaches feature parity:

```powershell
python dashboard.py          # opens http://localhost:5005 in your browser
```

Dashboard highlights:

- **LIVE / DRY-RUN / STOPPED** badge, MT5 connection state, auto-refresh
  countdown + wall-clock pills
- **LIVE FEED ticker** — real broker events (fills, closes, rejects, plus
  any historical SL/partial events in the journal) streamed from the
  execution journal, with flash animation on new events
- Equity / balance / today P&L / floating P&L cards
- **Risk guard gauges** — day-loss budget and peak-drawdown bars
- **Market analysis chart** with timeframe tabs (M15/H1/H4/D1), EMA overlays,
  volume bars, and the **Kronos forecast path** drawn after the last candle
- **Multi-timeframe outlook chips** per symbol (clickable → jumps the chart)
- **Trade Plan card** — for every symbol, the next trade at a glance:
  entry / stop / target / lots / risk $ / R:R / blockers, plus the H1–D1
  confluence chips
- **Kronos accuracy card** — live hit-rate dial, per-timeframe split,
  recent graded calls, and "unanimous vs split ensemble" comparison
- **Today's committee funnel** — filled / vetoed / risk-blocked / flat
- Equity curve, strategy desk, decision journal, live log
- Buttons: Start DRY-RUN, Start LIVE, Stop, Reset guardian

### Phase 7 control room (FastAPI + React)

The replacement console is served by the Python API on loopback:

```powershell
cd web; npm install; npm run build; cd ..
python main.py dashboard     # http://127.0.0.1:8766
```

By default the bearer token is generated once at `state/dashboard_token.txt`;
the startup message prints the path, never the value. Paste it into the unlock
screen. For loopback-only use without a login screen, disable auth locally with
`state/dashboard_auth.json` containing `{"enabled": false}` (or
`TRADING_AGENTS_DASHBOARD_AUTH=off`); set `enabled` back to `true` or remove
the file to restore token login and generate a fresh token when needed.
The console pages are live: Overview, Risk Centre, Settings, Live Trading, AI
Committee, AI Veto, Strategy Desk, Market Intelligence, Backtesting, Learning
Centre, Signal Funnel, Trade Journal, Math Diagnostics and System & Logs:

- Overview: equity curve, open positions, runner/bridge/guardian state, committee
  freshness, journal activity, and execution quality from the fill journal
  (fill rate, absolute average/P90 slippage, `order_send` latency and recent
  broker-bound requests). Empty or stale data is labelled, never synthesised;
  an unavailable MT5 account or position list is shown as unavailable, never
  as flat or zero P/L.
- Risk Centre: allow-listed risk limits, runner start/stop, guardian reset, and
  dry-run or typed-confirmation emergency close-all.
- Settings: non-secret config edits with validation and backups. Secrets stay
  redacted and writes are refused while the runner is active.
- Live Trading: bot-magic positions and pending orders, floating P/L, live
  quote, and the read-only decisions/events feed. Until the first WebSocket
  snapshot arrives it shows `—` and a waiting state instead of assuming flat or
  zero floating P/L; a snapshot whose position fetch failed is also shown as
  unavailable rather than flat.
- Committee: the runner's `state/live.json` board with agent votes and Kronos
  context, plus recorded decisions from the journal.
- AI Veto: the read-only reject-only gate — enabled/loaded, OOS AUC and trade
  count, training date, threshold, feature contract, fail-closed state, live
  counters and last verdict. It cannot choose direction, size, entry, stop,
  target or send orders; it is disabled by default.
- Strategy Desk: a read-only forward-trial panel for the pending pre-registered
  London + 4-ATR XAUUSD candidate (registration/decision, source-digest match,
  evaluation lock and fresh-bar cache coverage only — interim trades, expectancy
  and P&L stay hidden until the evaluation date), research-only engine
  overrides (`state/strategy_overrides.json`), a closed-bar signal scan that
  discards the forming bar, and an in-sample replay with next-bar fills. Results
  always carry `validation.walkforward_passed: false` until the walk-forward
  gate passes.
- Market Intelligence: timeframe-aware quote/candles/features, spread against
  its configured limit, news calendar windows, and the cached Kronos forecast
  (stale caches are labelled, and a stale or detached path is not drawn).
- Backtesting: starts real walk-forward runs as queued subprocess jobs
  (`python main.py walkforward`, one at a time, capped queue, every failure
  recorded with its log tail) and indexes the resulting JSON artifacts from
  `docs/reports` and `state/backtests` with gate counts, out-of-sample and
  untouched-holdout metrics.
- Learning Centre: closed trades reconstructed from the MT5 deal history of
  the configured bot magic — entry/exit, net P/L, session, and realized R when
  the entry order carried a stop. Fields the deal record cannot provide
  (strategy, MFE/MAE, exit reason, committee reasoning) are listed as honest
  gaps and rendered as `—`, never inferred. The same page renders the
  read-only Kronos forecast scorecard from `state/kronos_score.json`: next-bar
  and recent hit rates, accuracy by horizon (1/4/16 bars) and timeframe, the
  pending forecast queue, calibration (Brier/ECE, unanimous vs split
  ensembles, reliability bins) and recent graded calls. It never changes vote
  weights, config or trading permissions.
- Math Diagnostics: read-only descriptive statistics over an allow-list of 12
  spent research caches (Hurst via aggregated variance and an order-1 DFA
  cross-check, variance-ratio ladder with homoskedastic and Lo-MacKinlay
  heteroskedasticity-robust z/p, autocorrelation and Ljung-Box,
  AR(1)/Ornstein-Uhlenbeck half-life, efficiency ratio, permutation entropy,
  circular block-bootstrap 95% intervals, split-half stability,
  realized/Parkinson/Garman-Klass/Rogers-Satchell volatility, skew, excess
  kurtosis, Jarque-Bera, ARCH-LM lags 5/10, squared-return autocorrelation and
  Ljung-Box, leverage-style next-bar proxies, empirical one-bar 95%/99%
  historical VaR/expected shortfall, causal EWMA volatility scaling (lambda
  0.94) that re-tests clustering on standardized returns, Hill tail indices and
  a Pareto EVT 99% loss estimate). The pending `trial1` cache is not
  allow-listed and cannot be selected; values are descriptive only, carry no
  edge claim, and never change config or trading permissions. Also available as
  `python scripts/math_diagnostics.py`.
- System & Logs: read-only health checks (database, MT5, bridge, runner, token,
  config), runtime paths and a selectable log tail over the runner, bridge,
  dashboard and watchdog logs with line-count selection, size/modified
  metadata and honest empty/unavailable states. It polls health every 10s and
  logs every 15s and mutates nothing.

The console defaults to DRY-RUN and refuses non-loopback binds. API docs live
at `/api/docs`. Bearer auth is on by default; when enabled the WebSocket
authenticates with the same token in its first message, and when disabled
locally it connects without a token. Mutation guards (`X-Dashboard-Request`,
`Idempotency-Key`) stay enforced either way. The dashboard's read-only MT5
adapter reconnects once and retries the read if the terminal restarts
underneath it (IPC/initialization errors); ordinary domain errors are not
retried, and close-all is never auto-retried. Shared formatters render blank
strings and non-finite numbers as `—` (never as zero or `-0.00`), malformed
chart forecast rows are ignored rather than drawn, and the symbol pickers list
configured trading symbols first, then the default symbol, then a small
fallback list. An unreadable journal or deal-history source renders unknown
values (`—`) and an explicit error state instead of zero tiles or empty-state
claims: Funnel order tiles, Journal closed-trade rates and row count, Overview
journal metrics/equity/activity, Live Trading's execution feed, Execution
Quality's recent fill rows, Committee decision history, Risk Centre daily P/L
and budget-used (missing equity returns a null `daily_loss_limit_usd`), and
Learning Centre's closed trades. The read-only journal adapter distinguishes a
journal that does not exist yet from a corrupt/unreadable file or a file with
no schema, and journal API payloads expose availability and the reason so a
corrupt database never masquerades as an empty healthy journal. The same rule
covers the other dashboard state files: a corrupt or wrong-shaped
`kronos_score.json`, `live.json`, `governor_state.json`,
`strategy_overrides.json`, `news_calendar.json`, `kronos_tf_cache.json` or
runner `dashboard.json` pid file is reported as unreadable instead of rendering
as an empty scorecard, an absent runner, a clear governor, a clear news
calendar or default strategy settings; corrupt research overrides also block
scans, replays and override writes, and an unreadable pid file makes runner
starts and settings saves fail closed (409) rather than spawning a duplicate
runner, until the file is fixed or removed. A `config.json` that is valid JSON
but not an object, or that has a wrong-shaped top-level section (for example
`trading` or `risk` as a list/string), is rejected with `503 config_invalid`
naming the offending sections rather than crashing the settings, strategy or
risk pages; `/health` marks `config.ok=false` and the dashboard degraded, and
startup tolerates malformed sections by falling back to loopback bridge
defaults (`127.0.0.1:8765`) instead of failing to boot.

For unattended paper operation, `scripts/ensure_services.ps1` restarts a dead
dashboard or dry-run runner and never starts live trading. Windows tasks
`TradingAgents Paper Watchdog` (every 10 minutes) and `TradingAgents Trial
Collect` (daily) keep the console and the post-cutoff trial cache alive. See
[`docs/OPERATIONS.md`](docs/OPERATIONS.md) for pause, inspect and removal
commands.

## 1. Install

```powershell
cd trading_agents
pip install -r requirements.txt
copy config.example.json config.json    # then edit your copy
python main.py check
```

`config.json` is **not committed** (gitignored) — it holds your private keys.
The `vendors/Kronos` folder (NeoQuasar/Kronos, Apache-2.0) ships with the
repo; model weights download automatically from Hugging Face on first use.

At startup the config is validated against `core/config_schema.py`. A missing
or out-of-range value stops the process with a readable list of every problem
(exit code 2) instead of failing with a `KeyError` mid-cycle. Quotes are also
checked before use: a zero, crossed, stale or too-wide feed is labelled
`QUARANTINED` and cannot open new risk.

## 2. MetaTrader 5 terminal

- Install **MetaTrader 5** (the desktop terminal) and log in.
- **Strongly recommended: use a DEMO account first.** Leave `mt5.login`
  as `0` and `mt5.password` empty to auto-attach to the running terminal,
  or fill them to force a specific account.
- `main.py check` verifies the connection.

## 3. Keys (optional Telegram)

- `telegram.bot_token` (or `telegram.token_file`) — optional phone alerts
  from **@BotFather**: send `/newbot`, paste the token, and the notifier
  reports fills / closes / flatten-all automatically. It auto-discovers
  your `chat_id` via `getUpdates` after you send the bot any message.

## 4. Legacy news & dead-market gates (removed from live entries)

The live legacy runner no longer blocks entries on the economic-calendar news
window or on a dead-market ATR ratio. The old keys remain accepted so existing
configs keep validating:

- `news.enabled` / `news.window_*` — not consulted by the live legacy cycle;
  the dashboard calendar widget and the dormant V2 path still use the feed.
- `risk.dead_market_atr_ratio` — the ATR ratio is reported as `regime` context
  only and never vetoes a signal.

## 5. Multi-timeframe forecasts (Kronos v2, telemetry only)

`kronos.timeframes` (default `["H1","H4","D1"]`) makes the runner forecast
each additional timeframe **only when that timeframe's bar closes** — cached
to disk (`state/kronos_tf_cache.json`) so restarts keep the current forecast
and its grading history. Forecasts feed the dashboard outlook strip, trade
plan chips and scorecard only. They do **not** vote in consensus, nudge the
M15 consensus via `htf_confluence`, or trigger exits. `weight_kronos`,
`htf_confluence` and `exit_watch` remain accepted config keys and are ignored
by the live runner (the research replay still calls `forecast_signal`).

- `ensemble_runs` — independent forecast passes per timeframe (default 3).
  The median path is used; `agreement` is the share of runs that voted the
  same direction. A split ensemble **abstains** below `min_agreement`
  (default 0.6) and confidence is scaled by agreement.
- **Accuracy scorecard** — every forecast is graded at 1, 4 and 16 closed
  bars: direction hit, realized %, average error, pending queue and ensemble
  calibration. Results are stored in `state/kronos_score.json` and shown in
  the legacy dashboard and the FastAPI Learning Centre (overall, per timeframe,
  per horizon, calibration bins and "unanimous vs split" form), so you can see
  whether Kronos is earning its keep as a display signal.

## 6. Five independent strategy engines (research)

`market/` turns MT5 bars into a strictly closed-bar `BarSeries`, adds causal
features (`ema20/50/200`, RSI, ATR, ADX, MACD, Bollinger, ROC, volume z-score,
session, previous-day levels, VWAP), and detects structure (confirmed swings,
BOS/CHoCH, liquidity sweeps, fair-value gaps, order blocks, premium/discount).
`strategies/` contains five independent engines:

| Engine | Idea | Default sessions |
|---|---|---|
| `trend` | EMA20/50/200 stack + ADX/ROC + pullback | London / overlap / NY |
| `breakout` | Asia or London range break with compression + volume | London / overlap / NY |
| `smc` | Liquidity sweep + displacement + FVG/order block in discount/premium | London / overlap / NY |
| `momentum` | MACD/ROC acceleration with RSI in the healthy middle | London / overlap / NY |
| `mean_reversion` | Quiet range + band extreme + turn, target the mid-band | London / overlap / NY |

An engine returns a `StrategySignal` proposal, never an order.
`strategies/arbiter.py` drops expired/low-confidence/low-R proposals, keeps
one proposal per strategy, de-duplicates setup ids, blocks simultaneous
long/short exposure unless configured otherwise, and caps proposals per bar
with an explicit rejection reason.

The replay harness is deliberately conservative:

```powershell
python main.py strategies --csv demo_1min.csv          # all five engines
python main.py strategies --csv demo_1min.csv --only trend
python main.py strategies --bars 5000                  # live MT5 history
```

```text
signal at close of bar i -> fill at open of bar i+1
same bar touches stop and target -> stop is assumed first
gap through stop -> fill at the gap open, not the stop
costs -> configured spread + slippage on entry and exit
```

It reports trades, win rate, total/expectancy R, profit factor, max drawdown,
sample Sharpe, MFE/MAE, exit reasons, and session/regime/month breakdowns.
The default replay allows one concurrent position, which keeps the sample near
the 2-3 trades/day design target instead of stacking correlated entries.
`demo_1min.csv` is synthetic FX-like fixture data, **not** an edge claim. The
CLI infers an FX-like point/digits/spread scale for it; override with
`--point`, `--digits`, `--spread-points`, and `--slippage-points` for other
instruments.

The walk-forward harness adds expanding folds, an untouched holdout, bootstrap
Monte Carlo and a parameter-sensitivity grid:

```powershell
python main.py walkforward --bars 12000 --folds 4 --holdout 0.25 --mc-runs 2000 --seed 42
python main.py walkforward --csv docs\reports\xauusd_m15_12000_2026-11-12.csv `
  --symbol XAUUSD --json docs\reports\wf.json
```

It prints fold-by-fold OOS metrics, holdout metrics, Monte Carlo percentiles,
sensitivity variants and explicit PASS/FAIL gates, then exits 1 when the
verdict is FAIL. Trades are attributed by entry time; a position may resolve
after a fold boundary, but no decision sees future bars. The holdout is
evaluated once and never used for selection. The 2026-11-12 run failed 7/9
gates; a PASS is necessary but not sufficient and never promotes anything
automatically.

Configuration lives in `strategies`: `enabled`, `min_confidence`,
`max_signals_per_bar`, `allow_opposite_directions`, `min_rr`, `weights`,
per-engine `engines.<name>` blocks, and a `replay` block. The engines are not
yet wired into the live executor; `signal_mode=engines` is a later phase.

### Research replay of the live quant stack (`research/backtest.py`)

The historical five quant agents + Kronos path is measured by
`research/backtest.py`. Its execution model is causal and conservative:

```text
decision on bar i -> fill at bar i+1 open
long buys the ask; short exits at the ask
gap through SL/TP -> fill at the gap open (sl_gap / tp_gap)
one bar touches SL and TP -> SL first
commission per round turn + adverse slippage on every fill
spread = max(recorded bar spread, configured floor)
1R partial close (50%) + forced breakeven, commission on both legs
trailing stop only moves by trailing_step_atr * ATR
optional time stop from risk.time_stop_minutes
cooldown = ceil(live seconds / bar seconds), never shorter than live
```

The replay keeps the historical partial/breakeven/trailing/time-stop, cooldown
and dead-market model so existing research stays comparable; the live legacy
runner no longer applies those rules.

The optional `backtest` config block documents the cost assumptions:

| Key | Meaning |
|---|---|
| `commission_per_lot_round_turn` | round-turn commission per lot |
| `slippage_points` | adverse points charged on each fill |
| `spread_points` / `spread_points_by_symbol` | minimum spread when the feed records zero |
| `start_equity`, `bars_history` | replay account and warmup |

M15 keeps the legacy cache names `state/bt_{symbol}.csv` /
`bt_sig_{symbol}.pkl`; other timeframes use `_{TF}`. M5 and M15 are configured
independently:

```powershell
python -m research.backtest --symbols XAUUSD --timeframe M5 --days 60 --dump-signals
python -m research.backtest --symbols XAUUSD --timeframe M5 --days 60 --offline `
  --spread-points 20 --commission 7 --slippage-points 2
python -m research.tune --timeframe M15 --offline
```

`research/tune.py` is a cost-aware study, not a blind optimiser. It splits the
bars chronologically into train/validation/holdout, charges the same
commission/slippage/spread floors as the replay, enforces a frequency floor
(120 trades per 1,000 symbol-bars by default), selects the winner on validation
only, and evaluates the untouched holdout once for the winner and the live
baseline. `--apply` writes `config.json` (with a `.bak_pre_tune` backup) only
if the holdout has positive expectancy, PF >= 1.05, enough frequency and
better PnL, expectancy and PF than the baseline, **and** the configured
primary symbol (XAUUSD) is positive and beats the baseline on PnL and
expectancy. The 2026-11-26 study failed those gates — its aggregate winner
worsened XAUUSD — so the live config was not changed; results are in
`state/tuning_result.json` and section 10 of the performance report.

`research/measure_upgrade.py` replays the same cached votes through the engine
at a chosen baseline commit and the current engine, and reports the fill-model
bias. The 2026-11-26 run is in
[`docs/reports/upgrade-performance-reliability.md`](docs/reports/upgrade-performance-reliability.md).

Every report from these tools embeds a `manifest`: content hashes for the bars
and signal cache, a SHA-256 of the config (never its values), the git commit and
a source-tree hash that also covers dirty worktrees, plus costs, split and
environment. A result is reproducible only when the data and source hashes
match; `dirty: true` identifies uncommitted code. The offline backtest CLI now
writes its report again (the agent-scoring block previously crashed on an
undefined local). Manifest tests cover hash stability, secret-free config
hashing, relative paths and missing inputs.

## 7. Native MQL5 EA (PAPER by default)

`mql5/` contains the Expert Advisor and its modules:

```text
mql5/Experts/TradingAgents/TradingAgentsEA.mq5   entry point
mql5/Include/TradingAgents/*.mqh                 JSON, protocol, socket,
                                                 features, signals, risk,
                                                 state, trade manager, report
```

Install (Windows, MT5 installed):

```powershell
# copy/compile into the MT5 data folder (default: auto-detect)
powershell -ExecutionPolicy Bypass -File scripts\install_ea.ps1 -Compile

# create the loopback token; also writes the MT5 common-files copy
python main.py ea-token

# start the Python bridge, then attach TradingAgentsEA to XAUUSD M15
python main.py ea-server
```

Before the first attach, allow loopback sockets in the terminal:

1. **Tools → Options → Expert Advisors**.
2. Enable **Allow WebRequest for listed URL**.
3. Add `127.0.0.1` (host only, no scheme or port; this is the address passed to
   `SocketConnect`). On build 6361, adding only `http://127.0.0.1:8765` did
   not authorize `SocketConnect`; the host-only row is required.
4. Double-click the empty row below the last entry, type `127.0.0.1`, press
   **Tab** to commit the row, then click **OK**. In testing, pressing Enter
   alone closed the dialog without saving.

MT5 stores the list encrypted in `common.ini`; hand-editing the file with a
plaintext URL has no effect. With **Tab** then **OK**, the host-only entry was
written (the saved hash changed at 2026-11-28 13:55) and survived a normal
launch and a `[StartUp]`-only `/config` restart. A `/config` file that contains
`[Experts] WebRequestUrl=127.0.0.1` can override the saved list and reproduce
**4014**; use a start file without `[Experts]`, such as
`TradingAgentsEA.restart.ini`. `SocketConnect` fails with **4014** when the host
is not allowed, and with **5272** when the whitelist is fine but the bridge is
down.

On 2026-12-01 the saved `Default` profile was extended with `chart82.chr`
(XAUUSD, M15, PAPER EA) and `order.wnd` lists it. A plain `terminal64.exe`
launch now loads the EA without a `/config` start file, and the `<expert>` block
survives clean shutdowns. On a slow reconnect the EA logs
`waiting for terminal connection before feature warmup` and only then reports
`utc_offset=7200`; it no longer caches a startup-time `utc_offset=0`. The
`[StartUp]`-only `TradingAgentsEA.restart.ini` path remains a fallback. See the
normal-launch evidence in
[`docs/reports/upgrade-performance-reliability.md`](docs/reports/upgrade-performance-reliability.md).

MT5 bars and ticks are broker **server time**, not UTC. The Python client
converts them once at the data boundary (`utc = server - offset`); the offset
is detected from a fresh tick, rounded to 15 minutes and cached in the ignored
`state/server_clock.json` with the inferred broker zone (`Europe/Athens` for
this demo). Research CSV/signal caches carry a `time_basis=utc` sidecar and are
migrated once, DST included. The EA subtracts the same offset for session and
daily labels, so the EA, backtests and dashboard now agree. If no live tick is
available, the cached offset is used; `TRADING_AGENTS_SERVER_TZ` can pin the
zone explicitly.

EA inputs of interest:

| Input | Default | Meaning |
|---|---|---|
| `InpMode` | `PAPER` | `PAPER` validates intents and sends nothing; `LIVE` needs a fresh Python heartbeat; `TESTER` uses native signals only |
| `InpUseNativeSignals` | `true` | native five-strategy engine on closed bars |
| `InpNativeInLive` | `false` | require explicit opt-in before native entries in LIVE |
| `InpRiskPercent` | `0.50` | risk per trade (% equity) |
| `InpMaxTotalLots` | `0.30` | exposure cap; valid orders are reduced, not rejected |
| `InpMaxSpreadPoints` | `80` | XAUUSD spread cap |
| `InpTokenFile` | `TradingAgents\token.txt` | token relative to MT5 common files |
| `InpDisconnectGraceSec` | `30` | block new entries after Python goes stale |

Safety model:

- Python sends authenticated, newline-delimited JSON intents with an
  idempotency key; the EA re-validates symbol, price, stops, spread, session,
  margin, volume and exposure before any order.
- The EA persists seen keys, position state and daily equity, so a restart does
  not duplicate a trade. A timed-out intent becomes `UNKNOWN` and must be
  reconciled, never retried blindly.
- `PAPER` returns `dry_run` acks. `LIVE` requires `InpMode=LIVE` plus a live
  heartbeat. If Python disappears, existing positions keep their broker-side
  SL/TP and management rules; new entries stop after the grace period.
- No martingale, grid or uncontrolled averaging exists in the EA.
- Sockets are unavailable in the Strategy Tester, so `TESTER` mode never waits
  for Python.

Honest tester evidence: the archived passes lost money (202 trades, -18.66R,
PF 0.77 over 2026-08-01 → 2026-11-01; 65 trades, -14.33R on the one-month
check). The 2026-12-15 soak completed 125 trades with no runtime or structural
errors but only +1.97R (PF 1.05, t-stat 0.21), which is noise. No pass
demonstrates an edge, so the EA is therefore **not** promoted to live
execution. A read-only broker parameter audit on 2026-12-15 passed on all four
symbols; a fill-level audit remains open. The Python live configuration is
equally negative on genuinely new bars: 2,010 trades after 2026-10-26 produced
-381.9R, PF 0.61 and -$64,636.78, and no session/regime cell survived a Reality
Check family test. `config.json` is unchanged. Full reports, caveats and the
sizing bug found during the pass are in
[`docs/reports/README.md`](docs/reports/README.md).

## 8. Test before going live (in this order)

```powershell
python main.py backtest --csv demo_1min.csv --bars 500   # legacy quant replay
python main.py strategies --csv demo_1min.csv           # five-engine research report
python main.py walkforward --bars 12000                # folds + holdout + Monte Carlo
python -m research.backtest --offline --timeframe M15  # causal quant/Kronos replay
python -m research.measure_upgrade --baseline-ref a88a920  # before/after report
python main.py run --dry-run --once        # one real cycle, NO real orders
python main.py run --dry-run --seconds 60  # bounded loop, NO real orders
python -m pytest                           # regression suite (472 tests)
```

For the native EA, also verify the bridge before attaching it:

```powershell
python main.py ea-token
python main.py ea-server --seconds 30      # expect a clean bind/stop, no token error
python scripts\ea_live_smoke.py            # PAPER-only; run during session hours
```

`ea_live_smoke.py` sends a PAPER intent, verifies the `dry_run` and duplicate
acks, restarts the bridge and reconciles. Run it during London/overlap/New
York hours; outside those it prints `SKIP` and exits 2. It refuses to run
unless the EA reports `mode=PAPER`.

On 2026-11-28 the bounded dry-run wrote 16 funnel rows in one cycle: XAUUSD was
quarantined for a 262-point spread, EURUSD had no consensus, and GBPUSD/USDJPY
stopped at `execution/skip: dry run`; no orders were sent. A second `--once` run
on 2026-11-29 with the M15 EA attached also exited 0: XAUUSD was quarantined,
EURUSD had no consensus, and GBPUSD/USDJPY produced dry-run plans; no orders
were sent. The same pass had 302 Python tests and 30 frontend tests green, a
passing web build, 64% reported coverage (risk/execution modules 67–94%, with
new guard tests lifting `main.py` to 37% and `runner.py` to 21%), a
clean EA compile (0 errors, 0 warnings), and a clean secret audit (0 credential
hits). On 2026-12-12 the suite stands at 472 tests, including 15
server-clock/session parity tests, 4 two-way reconciliation/coalescing
regressions, a malformed-frame redaction/connection-survival regression, 8
tick-spread aggregation/alignment tests, the signal-information suite, and 42
funded-profile tests (caps, sizing, live gate, pinned login, drawdown floor,
code-digest binding, status buffers, account-wide daily loss, server-day
boundary, per-login peak scoping, startup refusal); the pre-registered
validation, session/regime and forward-test suites; the frontend suite (30) and
production build still pass.

On Monday 2026-11-30, with the market open, the PAPER lifecycle passed:
`ea_live_smoke.py --timeout 120` returned `ACK1 dry_run`, `ACK2 duplicate`
(retcode 10025), a clean bridge restart/reconnect, and zero reconciliation
mismatches. `check` exited 0 with XAUUSD at 15 points, and a `--once` dry-run
exited 0 with all four symbols flat; no orders were sent.

On 2026-12-03 a supervised demo-only drill placed one 0.01-lot XAUUSD order
(ticket 59652569715, SL/TP attached), reconciled it, restarting the Python
bridge while the EA stayed attached, reconciled again, closed through the EA
(retcode 10009), and confirmed the account flat with zero mismatches. The EA was
then reloaded by a graceful terminal restart and checked with a raw loopback
harness: the `{}` bootstrap snapshot returns `[]`, a phantom Python ticket
returns `missing_at_broker`, and an explicit flat view returns `[]`.

On 2026-12-04 a second supervised demo drill closed the remaining live gate:
one 0.01-lot XAUUSD position (ticket 59672931006, entry 3725.11, SL 3720.17,
TP 3733.17) was opened, then the bridge and MT5 were stopped while it was open.
MT5 was restarted; the EA reattached in PAPER/dry-run with the same magic
20261102 and, given an explicit empty Python view, reported
`missing_in_python` for the ticket with SL/TP intact. The bridge reconnected,
reconciled cleanly, closed through the EA (retcode 10009), and the account
finished flat at 100,139.60 with 0 positions/0 orders. The final run had no
rejected or unparsed frames. The drill exposed a post-close `BuildSnapshot()`
comma bug (`"positions":[,{...}]`), fixed before the final pass; short socket
sends now loop to completion and malformed frames are logged with the token
redacted. The EA was recompiled 0/0 and reloaded; it remains on XAUUSD M15 in
PAPER, the hello reports `utc_offset=7200`, and the system remains PAPER/dry-run.

Then:

```powershell
python main.py run                         # live, MT5 terminal must be connected
python main.py status                      # account, positions, journal
```

Research tooling lives in `research/`: `backtest.py` (full replay engine with
per-timeframe caches), `tune.py` (cost-aware train/validation/holdout study),
`manifest.py` (data/config/code hashes embedded in reports),
`horizon_edges.py` (per-agent horizon sweeps), and `measure_upgrade.py`
(baseline/current fill-model comparison). The top-level `backtest.py` remains
the CLI facade. `demo_1min.csv` is a synthetic fixture for determinism tests,
**not** a performance claim.

## 9. What it does on your account (per poll cycle)

- Pulls current prices, spread, equity/margin. A quarantined feed cannot open
  risk or drive a decision.
- Exits are the broker-side SL/TP placed with the order, plus close on
  opposite consensus. There is no partial-close, breakeven, ATR trailing or
  time-stop management layer.
- Once per closed bar: runs the five quant agents and builds their weighted
  consensus. Kronos forecasts are fetched for display/scorecard only and do
  not vote. On non-zero consensus the risk agent gates + sizes (quote/spread,
  position caps, margin/equity, ATR SL/TP sizing), and market orders go out
  with ATR-based broker SL/TP.
- Every event is journaled to `state/agents.sqlite` (decisions, fills,
  closes) and rendered on the dashboard. Initial risk per ticket is persisted
  in `state/executor_state.json` for reconciliation/telemetry.

## 10. Risk knobs (defaults)

| Knob | Default | Meaning |
|---|---|---|
| `profile` | standard | `funded` tightens every limit and gates live entries |
| `risk_percent_per_trade` | 0.5 | equity % risked per trade (ATR-sized) |
| `max_positions` / `max_open_same_symbol` | 2 / 1 | concurrency limits |
| `max_daily_loss_percent` | 3.0 | day loss → flatten + rest of day |
| `max_equity_drawdown_percent` | 15.0 | peak-to-now drop → flatten + lockout |
| `max_spread_points` | 40 | global spread ceiling in MT5 points |
| `max_spread_points_by_symbol` | XAUUSD 80, FX 20 | per-symbol override; XAUUSD is wider than FX |

These historical knobs remain accepted in `config.json` for compatibility but
no longer affect live legacy entries: `trading_hours_utc`,
`min_gap_seconds_between_same_symbol_trades`, `breakeven_atr`,
`trailing_atr`, `trailing_step_atr`, `partial_close_*`, `time_stop_minutes`
and `dead_market_atr_ratio` (reported as regime context only).

### Funded profile

`risk.profile = "funded"` is a hard prop-firm profile: 0.25% risk, 1.0x
notional per position, 2 positions, 2% account-wide daily loss and 5% peak
drawdown. It only ever tightens the config. A funded **live** start is
refused until `risk.funded_validation_trial_id` names a `pass` record in
`research/trials/trials.jsonl`, so a good-looking backtest cannot put funded
capital at risk on its own. See [docs/funded-account.md](docs/funded-account.md).

```powershell
python main.py check --profile funded
python main.py funded-status --profile funded   # read-only buffers + gate
python main.py run --dry-run --profile funded
```

## 11. Agents section (tuning)

- `ema_fast/ema_slow` — trend crossover
- `rsi_*` + roc thresholds — momentum
- `weight_*` + `consensus_threshold` — weighted committee math of the five
  quant agents (`weight_kronos` remains accepted but no longer votes in live
  consensus)
- `atr_sl_mult/atr_tp_mult` — stops in ATR multiples

## 12. Disclaimers

Trading CFDs/FX carries significant risk of loss. Bugs, broker differences,
and market gaps can all produce outcomes different from the backtest — and
backtests cannot replay Kronos or the live committee. This software is
provided as-is, without warranty; **you** are responsible for every order
it places on your account. Test on demo first.
