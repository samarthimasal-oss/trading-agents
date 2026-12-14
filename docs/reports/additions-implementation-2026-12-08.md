# Additions implemented — measurement first, no over-filtering

**Date:** 2026-12-08<br>
**Branch:** `upgrade/performance-reliability`<br>
**Scope:** Implement the highest-value additions from
`docs/reports/additions-research-2026-12-08.md` without adding a hard
meta-label or correlation filter that would starve the system of trades.<br>
**Verdict:** **NO CHANGE** to the strategy. These are measurement, grading and
state-reconciliation additions; entry logic and risk limits are unchanged.

## What was added

### 1. Execution fill journal

A new additive `fills` table records every broker-bound request:

| Column | Meaning |
|---|---|
| `symbol`, `side`, `volume` | what was requested |
| `requested_price`, `filled_price` | market price at send vs broker fill |
| `spread_points` | spread at send |
| `slippage_points` | adverse price movement in symbol points |
| `latency_ms` | `order_send` round-trip time |
| `retcode`, `check_retcode` | send result and `order_check` result |
| `order_id`, `deal_id`, `position_id` | broker identifiers |
| `status` | `filled`, `rejected`, `placed`, `error` |
| `magic`, `comment`, `detail` | attribution and diagnostics |

Entries, full closes and partial closes are all recorded. The executor helper
is failure-safe: if the journal write fails, trading continues.

Read it with:

```python
from core.state_store import StateStore
store = StateStore("state/agents.sqlite")
print(store.fill_stats())
for row in store.fills(20):
    print(row)
```

The legacy `decisions` table is untouched (13 columns, empty `llm_*` fields on
new rows).

### 2. `order_check` and latency telemetry

`MT5Client.send_order` now returns the `order_check` retcode, margin,
free-margin and comment, plus measured `order_send` latency. Hard failures,
successful sends and final rejects all carry the same fields, so the executor
can persist one shape regardless of outcome.

### 3. Horizon-correct Kronos scorecard

The old scorecard graded only the **next bar** even though Kronos predicts 16
bars. Forecasts are now queued and graded at **1, 4 and 16 bars** (or `pred_len`
when shorter), counted in bars so weekend gaps cannot stall a grade.

- `core/kronos_score.queue_forecast(...)` stores the predicted close at each
  horizon.
- `core/kronos_score.grade_due(...)` grades whichever horizons have closed.
- Records carry `horizon`, `pred_pct`, `realized_pct`, `error_pct` and `hit`.
- `summary()["by_horizon"]` exposes the split; the headline and `by_tf` stay
  next-bar so history remains comparable.

The queue and the records live in the existing capped
`state/kronos_score.json`; no new state file.

### 4. ATR-relative Kronos OOD guard

The old guard used only `max_path_move_pct=0.10` (10%), which cannot fire on
M15 gold. The guard now also tests the path as a multiple of ATR:

- `max_path_move_pct` remains the absolute sanity cap.
- `max_path_move_atr` (default **8.0**) catches paths that are absurd relative
  to current volatility.
- The forecast payload now includes `path_atr` and `atr_pct`.

A normal 16-bar path is well under 8 ATR, so this is not a trade filter; it only
makes the existing abstain path meaningful when the model truly blows up.

### 5. Broker/local reconciliation

`core/reconciler.reconcile()` compares the executor's local `_risk_state` with
live broker positions:

- adopts positions the local ledger missed (restart, manual entry);
- drops local records whose tickets no longer exist (manual close, broker-side
  SL/TP while offline);
- journals a `RECONCILE` event only when the two views disagreed.

The runner calls it on a throttle (`risk.reconcile_seconds`, default **300**).
It never opens or closes a trade.

### 6. Dashboard visibility

The legacy dashboard's journal line now shows p90 slippage and average send
latency when fills exist. The Kronos scorecard JSON exposes `by_horizon` and
`pending` for the API and future UI work.

## Deliberately not added

- **No hard meta-label filter.** It is the strongest alpha candidate, but it
  needs a trained, calibrated model and a purged CV harness first. A premature
  filter could stop most trades, which is exactly what was avoided.
- **No correlation cap.** Exposure is already capped at two positions at 0.5%
  risk each. A correlation cap is a plausible later experiment, but at current
  frequency it risks blocking the second (often correlated FX) trade without
  evidence that drawdown improves.
- **No new forecaster.** TimesFM/Chronos/Moirai are benchmark-only until the
  harness can tell a real edge from selection noise.
- **No re-adding an LLM layer.**

## Verification

- `python -m pytest -q`: **339 passed** (324 before + 15 new).
- `python main.py check`: 3/3 OK on demo account `5057915388`, all four symbols
  quoting.
- New tests cover the fill journal, horizon grading, OOD thresholds and
  reconciliation.
- Existing config still loads; `config.example.json` gained only
  `kronos.max_path_move_atr` and `risk.reconcile_seconds`.

## How to use the new data

1. After a demo session, compare `fills.spread_points` and
   `fills.slippage_points` with the replay's assumptions by session and
   volatility bucket.
2. Check `kronos_score.summary()["by_horizon"]`: if h=16 is materially worse
   than h=1, the model's 16-bar vote is not earning its weight.
3. Treat a `RECONCILE` event as a state-drift warning, not a trading signal.

*Implementation only. The strategy verdict remains NO CHANGE.*
