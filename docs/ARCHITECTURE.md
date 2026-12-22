# V2 Architecture

Status: target design for `upgrade/next-generation`.
The audit that motivates it is in `docs/UPGRADE_AUDIT.md`.

## 1. Design principles

1. **Capital protection outranks signal generation.** No strategy, AI model or
   dashboard control can bypass the risk governor.
2. **One decision per bar, with reasons.** Strategies propose; the arbiter
   selects; AI may veto; the governor approves or rejects; the executor obeys.
3. **Strategies are independent and research-first.** An engine that has not
   passed out-of-sample validation cannot reach live execution.
4. **AI is a veto, not a trader.** A calibrated model may reject a setup. It
   never chooses direction, entry, stop, target or size.
5. **The journal is the source of learning.** A closed trade has strategy,
   setup, regime, session, costs, R multiple, MFE/MAE and exit reason.
6. **Opt-in wiring.** The legacy path remains the default until
   `strategies.live_enabled` is explicitly true and the engine is promoted.
7. **Fail closed at the boundary, fail visible in the journal.** Bad quotes,
   missing data and missing model features stop entries; the reason is logged.
8. **No fabricated edge.** Negative validation results are reported and keep
   live size at zero.

## 2. Layer map

```
market data ──► market/features.py ──► market/structure.py
                        │                    │
                        └──── market/regime.py
                                     │
                                     ▼
                    strategies/ (five independent engines)
                        trend | breakout | smc | momentum | mean_reversion
                                     │  StrategySignal (proposal only)
                                     ▼
                    strategies/arbiter.py (conflict, dedup, cooldown, cap)
                                     │  ArbitrationResult.selected (max 1)
                                     ▼
                    core/ai_veto.py (calibrated reject-only model)
                                     │  AIVetoResult
                                     ▼
                    core/strategy_pipeline.py (plan construction + attribution)
                                     │  PipelineDecision
                                     ▼
                    core/risk_governor.py (final authority)
                                     │  GovernorDecision (approve / scale / reject)
                                     ▼
                    execution/executor.py (broker truth, SL/TP, opposite-consensus close)
                                     │
                                     ▼
                    core/trade_journal.py ──► state_store SQLite ──► dashboard
```

Guardian remains an account-wide backstop beside the governor:

```
account snapshot ──► execution/guardian.py (daily loss, peak DD, flatten)
```

## 3. Contracts

### 3.1 StrategySignal (existing, unchanged)

`strategies/base.py`: immutable proposal with symbol, timeframe, direction,
entry, stop, target, RR, confidence, expiry, setup id, evidence, invalidators,
regime, session and bar time. Strategies never size or send orders.

### 3.2 ArbitrationResult (extended)

`strategies/arbiter.py` keeps `selected` and `rejected`, and adds:

- only live-approved engines may be selected;
- one proposal per strategy and setup id;
- optional cooldown after an entry per strategy/symbol;
- no simultaneous long and short exposure unless explicitly allowed;
- a hard per-bar cap; live uses one;
- every rejection carries a human-readable reason.

### 3.3 AIVetoResult (new)

`core/ai_veto.py`:

```python
@dataclass(frozen=True)
class AIVetoResult:
    allowed: bool
    probability: float | None
    threshold: float
    reason: str
    model_version: str = ""
```

Rules:

- disabled or no artifact → allow, reason `disabled` / `no model`;
- enabled + missing features → reject when `fail_closed`, else allow visibly;
- model probability below threshold → reject;
- model probability at/above threshold → allow;
- metadata must declare out-of-sample metrics, training date, feature names
  and threshold; a model without OOS metadata is refused at load time;
- the model output is never interpreted as a direction.

### 3.4 GovernorDecision (new)

`core/risk_governor.py`:

```python
@dataclass(frozen=True)
class GovernorCheck:
    name: str
    passed: bool
    detail: str

@dataclass(frozen=True)
class GovernorDecision:
    approved: bool
    scale: float                 # 1.0, or a reduction; 0.0 when rejected
    reasons: tuple[str, ...]
    checks: tuple[GovernorCheck, ...]
    lockout_until: float = 0.0
```

Checks, in order:

1. emergency stop / manual lockout;
2. account valid: equity > 0, trading allowed;
3. daily loss cap (`max_daily_loss_percent`) from day-start equity;
4. peak-equity drawdown cap (`max_equity_drawdown_percent`);
5. margin level floor;
6. spread cap (per-symbol override);
7. entry slippage cap versus the proposal;
8. max positions total and per symbol;
9. duplicate entry: same symbol/direction/setup still open;
10. gross exposure cap after the new position;
11. per-trade risk cap and minimum stop distance in ATR;
12. minimum R:R;
13. loss-streak lockout and optional size reduction;
14. daily trade-count cap;
15. funded-profile hard caps (the profile already tightens config; the
    governor still enforces them explicitly).

The governor keeps its own persisted state for emergency stop, loss streak,
lockout and day/peak baselines. Guardian remains an independent backstop.

### 3.5 PipelineDecision (new)

`core/strategy_pipeline.py`:

```python
@dataclass
class PipelineDecision:
    action: str                  # "trade" | "flat"
    signal: StrategySignal | None
    plan: TradePlan | None
    arbitration: ArbitrationResult
    ai: AIVetoResult | None
    governor: GovernorDecision | None
    reasons: list[str]
```

The pipeline:

1. receives a closed-bar feature frame, symbol context and account;
2. evaluates only promoted + enabled engines;
3. arbitrates;
4. applies AI veto;
5. converts the surviving signal into a `TradePlan` using the **signal's own
   structural stop** and `RiskAgent.size_position()` for volume;
6. asks the governor for final approval and scale;
7. returns one decision with full attribution.

### 3.6 Trade record (new)

`core/trade_journal.py` + `core/state_store.py` table `trades`.

Fields: position id, symbol, side, strategy, setup id, entry/exit time and
price, volume, initial SL/TP, planned RR, market regime, session, reasons, AI
probability/verdict/reason, spread and slippage at entry, gross/commission/
swap/net P/L, R multiple, MFE/MAE in R, exit reason, status.

Lifecycle:

- `record_entry()` after a confirmed fill;
- `observe()` while open, updating MFE/MAE from the current price;
- `note_exit_reason()` before an intentional close;
- `sync()` matches disappeared positions to broker history, fills exit price,
  net P/L and close time; broker-side SL/TP exits are recovered here;
- `stats()` gives trade count, win rate, expectancy R, profit factor, average
  MFE/MAE and exit-reason distribution.

## 4. Runtime sequence (live, V2 enabled)

```
start:
  validate config → apply risk profile → funded gate → MT5 ensure
  → build legacy components + governor + journal + (optional) AI veto
  → load promoted engines (empty unless explicitly approved)

each poll:
  account snapshot → daily P/L → guardian.check()
  → reconcile positions → journal.sync()
  → per symbol: data, quote, forecasts (display/scorecard only)
  → once per closed bar:
       regime classification
       if strategies.live_enabled and promoted engines exist:
           pipeline.decide()
           if trade: executor.place(plan) → journal.record_entry()
       else:
           legacy quant consensus path (unchanged)
  → write live report / dashboard state
```

Exit management stays with broker-side SL/TP and the opposite-consensus
close; the legacy path has no partial/breakeven/trailing/time-stop layer.
Strategies may add `should_exit()` decisions later; the first V2 milestone
keeps exits on the proven broker-stop and opposite-consensus path.

## 5. Configuration

New optional sections, all defaulting to safe values:

```json
{
  "strategies": {
    "enabled": true,
    "live_enabled": false,
    "live_engines": [],
    "promotion_file": "research/strategy_status.json",
    "cooldown_seconds": 1800
  },
  "ai": {
    "enabled": false,
    "model_path": "models/ai_veto.joblib",
    "metadata_path": "models/ai_veto.json",
    "threshold": 0.55,
    "fail_closed": true,
    "min_oos_auc": 0.55
  },
  "risk": {
    "max_gross_leverage": 1.0,
    "max_daily_trades": 6,
    "max_loss_streak": 3,
    "loss_streak_cooldown_hours": 12,
    "soft_loss_streak": 2,
    "soft_loss_scale": 0.5,
    "max_entry_slippage_atr": 0.25,
    "min_stop_atr": 0.25,
    "min_rr": 1.5,
    "governor_state_file": "state/governor_state.json"
  }
}
```

Rules:

- `strategies.live_enabled` defaults to **false**;
- `strategies.live_engines` defaults to **empty**;
- an engine must also be `live` in the promotion file **and** have a passing
  trial recorded against the deployed source digest;
- AI defaults to **off** and cannot create a trade;
- the funded gate is independent of all of the above and still runs first.

## 6. Validation and promotion

```
research replay (costs, next-bar fills)
  → walk-forward (expanding folds)
  → untouched holdout
  → Monte Carlo + sensitivity
  → pre-registered forward trial
  → research/strategy_status.json (per-engine decision)
  → strategies.live_engines (explicit opt-in)
  → runner
```

- A failed engine stays research-only; its code is not deleted.
- The holdout is never used for tuning.
- A promotion entry records the trial id, decision, source digest and date.
- Live promotion is refused when the digest does not match the running code.
- No engine is promoted by this upgrade. The current evidence is negative.

## 7. Dashboard

The FastAPI console remains the primary UI. Additions:

- governor status: state, day P/L, drawdown, loss streak, lockout, emergency;
- AI veto status: `GET /ai` exposes enabled/loaded, model version, OOS AUC and
  trades, training date, feature contract, threshold, fail-closed state, runner
  counters and the last verdict; the endpoint is read-only;
- Kronos forecast scorecard: `GET /learning/kronos-scorecard` exposes the
  read-only `state/kronos_score.json` summary (hit rate, pending queue,
  accuracy by horizon and timeframe, ensemble calibration, recent graded
  calls) and the Learning Centre renders it; it never changes vote weight or
  trading controls;
- Execution fill telemetry: `GET /fills` lists recent rows from the additive
  `fills` table and the Overview renders fill rate, absolute average/P90
  slippage, `order_send` latency and recent requests; read-only, never a
  trading signal;
- Forward-trial status: `GET /trial/status` returns an allow-listed,
  read-only operational view of the pending pre-registered trial
  (`scripts.legacy_london_tp4 status`): registration, decision, source-digest
  match, evaluation lock and fresh-bar cache coverage. Trade/P&L fields are
  stripped at the service boundary, and the Strategy Desk renders it;
- Diagnostics: `GET /system/logs` tails only the last N lines of the runner,
  bridge, dashboard and watchdog logs with size/mtime metadata, and the
  System & Logs page renders health, runtime paths and that tail; read-only;
- strategy status: engine, promotion decision, trial id, last validation;
- journal analytics: expectancy R, win rate, PF, MFE/MAE, exit reasons;
- emergency stop and resume controls that call the governor, never the
  executor directly.

The legacy Flask dashboard remains available; the React console now covers the
AI veto status, governor HALT/resume controls, risk snapshot and trade journal.
Neither dashboard may bypass the governor.

## 8. Safety invariants

1. No live order without a governor approval.
2. No funded live start without a passing trial bound to the source digest.
3. No order with a missing/invalid stop.
4. No duplicate position beyond configured limits.
5. No entry on a quarantined quote.
6. No AI-generated direction or size.
7. No journal write failure may crash the trading loop.
8. No dashboard control may bypass risk checks.
9. No secret in logs, commits or the journal.
10. No claim of profitability without out-of-sample, cost-inclusive evidence.

## 9. Non-goals for V2

- Guaranteeing a profitable XAUUSD strategy.
- Replacing MT5 or the EA.
- Training an LLM to trade.
- Automatically promoting engines from backtest results.
- Rewriting the research history or deleting failed experiments.
