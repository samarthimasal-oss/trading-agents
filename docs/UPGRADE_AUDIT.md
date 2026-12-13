# V2 Upgrade Audit

Date: 2026-12-12
Branch: `upgrade/next-generation`
Foundation: `upgrade/performance-reliability` @ `333f552`
Scope: XAUUSD-first, multi-symbol capable, demo-safe, funded-gated.

This audit records what exists before V2 changes. It is deliberately blunt:
the repository has good safety plumbing and a weak live decision path. V2 must
fix the decision path without weakening the plumbing.

## 1. Branch and test baseline

- `upgrade/performance-reliability` is the current clean branch at `333f552`.
- `upgrade/phase-1-foundation`, `upgrade/phase-2-strategies` and
  `upgrade/phase-7-dashboard` are ancestors of it.
- `upgrade/next-generation` is branched from `333f552`.
- Full suite at audit time: **472 tests, all passing**.
- `config.json` is untouched. SHA-256:
  `80F43BE164FD63BDF1C670BD960CB07749977EDEAD2BB6D71CCCDC1DD1D49BF9`.

## 2. Runtime inventory

| Area | Module(s) | State | Notes |
|---|---|---|---|
| Orchestration | `runner.py` | Working legacy path | Account supervisor, per-symbol cycle, Kronos, quant consensus, risk plan, executor |
| Config | `core/config_schema.py` | Working | Fails fast; validates `strategies` if present; no V2 live/ai/governor keys yet |
| Broker wrapper | `core/mt5_client.py` | Working | Connect/ensure, symbols, ticks, bars, order send with retries, history reconstruction |
| Quant agents | `agents/quant.py` | Working legacy | Five indicator votes (trend, momentum, reversion, breakout, pullback) |
| Kronos | `agents/kronos_agent.py`, `core/kronos_score.py` | Working, heavy | Optional forecast model; multi-timeframe cache; forecast grading |
| Risk sizing | `agents/risk_agent.py` | Working | Broker-calculated loss per lot, risk %, leverage cap, margin cap, floor-to-step |
| Risk profile | `core/risk_profile.py` | Working | `standard` and hard `funded` caps |
| Funded gate | `core/funded_preflight.py` | Working | Login pin, demo refusal, DD floor, passing trial + source digest |
| Guard | `core/guardian.py` | Working | Account-wide daily loss and peak drawdown lockout, flatten |
| Execution | `execution/executor.py` | Working | `order_check`, send, fill confirmation, SL/TP, partials, breakeven, trailing, time stop, journal |
| Reconciliation | `core/reconciler.py` | Working | Broker is source of truth; adopts/prunes local risk records |
| Strategy engines | `strategies/*.py` | Working research code | Trend, breakout, SMC, momentum, mean reversion; proposal-only |
| Arbiter | `strategies/arbiter.py` | Working research code | Confidence/RR filters, one signal per strategy, setup dedup, direction conflict |
| Replay | `strategies/replay.py` | Working research code | Next-bar fills, costs, MFE/MAE, session/regime/month stats |
| Walk-forward | `research/walkforward.py` | Working research code | Expanding folds, untouched holdout, Monte Carlo, sensitivity gates |
| Trials | `research/trials.py` | Working research code | Pre-registration, decisions, JSONL registry |
| Journal | `core/state_store.py` | Partial | Decisions/events/evaluations/fills/equity/guardian; **no closed-trade table** |
| Legacy dashboard | `dashboard.py` | Working | Flask, port 5005, start/stop/reset, read-only views |
| API dashboard | `main.py dashboard`, `api/` | Working | FastAPI + React, port 8766, token auth, read-only journal adapter |
| EA bridge | `execution/ea_client.py`, `mql5/` | Working, opt-in | EA-side protection retained |
| Research evidence | `docs/reports/` | Negative | Four-window signal study returned NO INFORMATION; 4 registry trials fail |

## 3. Live decision path (as-is)

`TradingAgentRunner.start()`
→ config validation → risk profile → funded gate → MT5 ensure → guardian/store/executor
→ loop `_cycle_inner()`:

1. Broker account snapshot + bot daily P/L.
2. `Guardian.check()`: daily loss / peak DD lockout, optional flatten.
3. Periodic `reconcile(executor)`.
4. Per symbol:
   1. Build context and bars; compute indicators.
   2. Quarantine zero/crossed/wide quotes.
   3. Manage open positions (partials, breakeven, trailing, time stop).
   4. Refresh Kronos forecasts and news status.
   5. Act once per closed bar.
   6. Dead-market ATR-ratio gate.
   7. Five `agents/quant.py` votes + optional Kronos vote.
   8. Weighted consensus vs `agents.consensus_threshold`.
   9. Optional H1/H4/D1 Kronos confluence nudge.
   10. Kronos exit-watch and opposite-consensus exit.
   11. News blackout for new entries.
   12. `RiskAgent.pre_trade_gate()`: quote, spread, positions, hours, cooldown, margin level.
   13. `RiskAgent.build_plan()`: ATR SL/TP, broker minimums, sizing.
   14. `Executor.place()`: final broker-side checks and fill.

The five `strategies/` engines and `strategies/arbiter.py` are **not** in this
path. They are used only by replay, the FastAPI strategy service, and tests.
That is the central V2 gap: research logic and live logic are different systems.

## 4. Gaps against V2 requirements

### G1. Live path does not use modular strategies
- Consequence: independent validation cannot gate live execution per strategy.
- Requirement: each engine must be independently validated, and failed engines
  must remain research-only.
- Status: missing live promotion layer and missing explicit opt-in wiring.

### G2. No central signal arbiter in live trading
- Existing `StrategyArbiter` handles confidence/RR/dedup/conflict for research.
- Missing for live: cooldowns per strategy/symbol, simultaneous exposure
  checks, portfolio heat, and a single transparent execution decision.
- Consequence: legacy consensus can accumulate correlated risk.

### G3. No AI setup rejection
- No calibrated model artifact, no feature contract, no OOS metadata, no
  reject-only interface.
- Requirement: AI may veto, never choose direction or size.

### G4. Risk authority is split
- `RiskAgent`: sizing + spread/position/hours/cooldown.
- `Guardian`: daily loss + peak DD.
- `Executor`: duplicate entry, margin, SL/TP validity.
- Missing in one place: exposure/heat cap, loss-streak lockout, slippage
  guard, per-symbol duplicate window, emergency shutdown state, and a single
  final `approve/reject/scale` decision with reasons.
- Funded caps exist but are applied by profile rewriting, not by an explicit
  governor object.

### G5. Journal cannot support learning
- `fills` records orders, not trades.
- No entry/exit, strategy, setup, regime, session, reasons, SL/TP, costs,
  AI confidence, R multiple, MFE/MAE, or exit reason.
- FastAPI learning centre explicitly marks these fields missing.
- Consequence: no reliable expectancy attribution or loss classification.

### G6. Validation-to-live bridge is incomplete
- Walk-forward, replay and trials exist and are honest.
- Live promotion does not read any per-strategy validation status.
- `strategies` default `enabled: true` in the registry when config omits the
  section. Wiring that naively would enable unvalidated engines.
- All four registered trials are `fail`; no engine has a live licence.

### G7. Dashboard surface is split
- Legacy Flask (`5005`) and FastAPI/React (`8766`) duplicate some views.
- Neither exposes governor decisions, per-strategy promotion status, AI veto
  statistics, or closed-trade analytics from the journal.
- Emergency controls exist but are not explicitly governor-aware.

### G8. Legacy and dead weight
- Legacy quant consensus remains the live brain.
- LLM columns and config remain for compatibility; no live LLM decision is
  required by V2.
- Kronos is a large optional dependency; it must not become a hard requirement
  for the V2 path.
- Two dashboards increase maintenance and drift risk.

### G9. Execution/reconciliation gaps
- Strong order-level safety already exists.
- Closed positions are removed from `_risk_state` without a trade-level close
  record.
- Partial closes are journaled as events but not attributed to a trade.
- Broker-side SL/TP exits are only visible through history reconstruction.

### G10. Configuration and defaults
- `config.json` has no `strategies`, `ai`, `validation`, `market`, or `ea`
  sections. The `ea` section is defaulted empty by the schema.
- Adding V2 sections must be backwards compatible and default to **off** for
  live execution.

## 5. What must be preserved

- Funded gate ordering: refusal happens before symbol setup/orders.
- Guardian account-wide daily loss and peak drawdown semantics, including
  server-day boundary and per-login peak scoping.
- Broker-derived sizing (`order_calc_profit`) and floor-to-step rounding.
- Executor duplicate-entry guard, margin guard, SL/TP validation, fill
  confirmation, and failure journaling.
- EA-side protective stops.
- Read-only dashboard journal access.
- Research honesty: no holdout tuning, no hidden negative results.
- `config.json` unchanged without approval.

## 6. Evidence from prior research

- `docs/reports/signal-information-2026-12-10.md`: M15/H1 train and forward
  windows returned **NO INFORMATION**.
- `research/trials/trials.jsonl`: four trials, all `fail`.
- Consequence: V2 must not claim an edge. It may improve process, safety,
  attribution and validation. Live size remains `0.00` until a pre-registered
  forward trial passes on the deployed source digest.

## 7. Audit verdict

The repository is a solid **execution and capital-protection shell** with a
**research system that is not connected to live decisions**. The correct V2
move is not a rewrite:

1. Keep the broker, executor, guardian, funded gate and reconciliation.
2. Add a first-class decision layer: strategies → arbiter → AI veto → risk
   governor → executor.
3. Add a trade-level journal so performance claims become measurable.
4. Add a promotion gate so only validated engines can reach live execution.
5. Wire the new path opt-in; default behaviour stays legacy until explicitly
   enabled.
6. Keep the honest negative research record.

The architecture and phased plan are in `docs/ARCHITECTURE.md` and
`docs/IMPLEMENTATION_PLAN.md`.
