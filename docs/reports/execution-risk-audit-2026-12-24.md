# Post-freeze execution and indicator edge-case audit — 2026-12-24

**Status: four pre-existing frozen-path defects reproduced with fake brokers;
none fixed here because `trial1` is pending and the frozen source must not
change.** This is a safety and correctness audit, not an edge claim. No real
MT5 connection was used, no order was placed/modified/closed, no `trial1` data
was read, and `config.json`, funded size and live permissions were untouched.

## 1. Why this audit exists

The five-voice consensus has no validated positive edge: 0 passed trials,
5 failed after costs, and 1 sealed pending (`trial1`, until 2027-01-27
23:59 UTC). That verdict is unchanged. Separately, the frozen execution path
still matters for capital safety once any strategy is eventually promoted, and
for the pending forward trial's integrity. This audit checks whether the risk
budget computed by `RiskAgent.build_plan` survives the handoff to
`Executor.place`, and whether a close error can interrupt the runner.

The reproducer is [`scripts/execution_risk_audit.py`](../../scripts/execution_risk_audit.py)
with tests in [`tests/test_execution_risk_audit.py`](../../tests/test_execution_risk_audit.py).
It imports the frozen modules read-only and injects fake broker objects. The
machine-readable output is
[`execution-risk-audit-2026-12-24.json`](execution-risk-audit-2026-12-24.json).

```powershell
python scripts/execution_risk_audit.py
# expected exit code 1 while the documented defects remain unfixed
python scripts/execution_risk_audit.py --json --out state/execution_risk_audit_2026-12-24.json
```

## 2. Findings

### F1 — Price movement between plan and execution can breach the risk budget

`RiskAgent.build_plan` sizes volume against a stop computed from the quote at
plan time. `Executor.place` then fetches a fresh tick and keeps the original
absolute stop (`min(plan.sl, price - min_dist)` for a buy), without resizing
the volume. If the buy quote moves **up** before the order is sent, the
entry-to-stop distance grows while volume stays the same. The actual loss at
the stop exceeds the configured risk budget.

Reproduced with equity $10,000, 0.5% risk budget ($50), ATR 2.0, 1.5 ATR stop,
0.16 lots, plan ask 2000.20, plan SL 1997.20:

| Scenario | Execution ask | Sent SL | Stop distance | Loss at stop | vs $50 budget |
|---|---:|---:|---:|---:|---:|
| Same quote (control) | 2000.20 | 1997.20 | 3.00 | $48.00 | 0.96× PASS |
| Quote +0.10% | 2002.20 | 1997.20 | 5.00 | **$80.00** | **1.60× FAIL** |

A 0.10% gold move is small relative to a 15-minute bar and can occur between
the plan's tick read and the executor's re-read, especially under latency.
The stop is not widened by the `min` branch here; it is simply left at the
planned absolute level while the entry price moved. The pre-trade risk check
has already passed and no post-fill risk check catches the overrun.

### F2 — Broker freeze distance can be larger than the risk agent's stop assumption

`RiskAgent.build_plan` assumes the broker minimum stop is
`2 × stops_level × point`. `Executor.place` instead uses
`max(stops_level, freezing_level) × point`. When `freezing_level > 2 ×
stops_level`, the executor moves the stop farther from price after volume was
already sized, again without resizing.

Reproduced with `stops_level = 10`, `freezing_level = 50`, point 0.01, ATR 0.05
(so the risk agent's minimum stop distance is 0.20), equity $10,000, 0.5% budget
($50):

| Step | Plan | Executed order |
|---|---:|---:|
| Stop distance | 0.20 (2 × 10 pts) | 0.50 (50 pts) |
| Volume | 2.50 lots | 2.50 lots |
| Loss at stop | $50.00 (budget) | **$125.00** |
| Ratio to budget | 1.00× | **2.50× FAIL** |

This branch is latent on the current demo broker: the 2026-12-15
[`broker execution audit`](broker-execution-audit-2026-12-15.md) recorded
`stops_level = 0` and `freezing_level = 0` for all four symbols. It is a
broker-agnostic correctness gap that would appear if the broker/server changes
or the account moves to a symbol with nonzero freeze distance.

### F3 — `close_position` does not handle an `MT5Error` from `send_order`

`Executor.place` catches `MT5Error` from `send_order` and checks whether a
position appeared before reporting failure. `Executor.close_position` has no
such guard: an exception from `prepare`, `tick` or `send_order` propagates out
of the method. The fake-broker probe confirms `MT5Error("simulated
disconnect")` escapes `close_position`; one fake request was recorded, no real
order was sent.

The runner consequence is worse than a single missed call. In
`runner._cycle_symbol`, `self._last_bar_time[symbol]` is updated **before**
the opposite-consensus exit loop. The exception propagates out of
`_cycle_symbol` and `_cycle_inner` to the top-level `cycle()` handler. On the
next poll of the same forming bar, `_cycle_symbol` returns early because
`forming_bar_time == self._last_bar_time[symbol]` — so the opposite-consensus
close is not retried until the **next bar closes** (up to 15 minutes on M15),
and any remaining symbols in that poll's loop are also skipped. A rejected
close that returns a retcode is journaled; an exception is not.

### F4 — RSI maps a pure-gain series to 50 instead of 100

In `agents/quant.py`, `rsi()` computes `rs = gain / loss.replace(0, np.nan)`
and then `out.fillna(50.0)`. When every change in the window is a gain, average
loss is zero, `rs` becomes NaN, and the final fill maps the RSI to **50.0**
instead of the standard 100.0 limit. A strict 40-bar rising series reproduces
`rsi_last = 50.0`. Conversely a pure-loss series maps to 50 instead of 0.
This is a warning-level correctness defect, not a claim that it explains the
negative research results: real liquid M15 series rarely have exactly zero
losses after warm-up, and the consensus already fails for other, stronger
reasons. It can still distort `MomentumAgent` on warm-up/flat/low-volatility
or limit-move sequences.

## 3. Suggested post-freeze remediation (not applied)

1. **Make the executable stop and risk budget agree.** Use the same broker
   minimum-distance definition in risk and execution (including
   `freezing_level`), and either size from the actual execution quote and final
   stop or reject/resize when the entry-to-stop distance differs materially
   from the planned distance. Add an invariant test that actual loss at the
   sent stop is always ≤ the pre-trade budget across quote moves and broker
   stop/freeze parameters.
2. **Make opposite-consensus closes fault-tolerant.** Catch `MT5Error` around
   close preparation/sending, reconcile whether the position is actually gone
   after an ambiguous error, and ensure one symbol's close error does not abort
   later symbols or mark the exit as processed before the close handling
   completes. Keep the existing quote-quarantine refusal for invalid feeds.
3. **Fix RSI zero-loss/zero-gain handling.** Return 100 when average loss is
   zero and average gain is positive, 0 for the mirror case, and 50 only when
   both are zero; keep warm-up handling explicit.

These changes touch frozen paths (`agents/`, `execution/`, `runner.py`) and
must wait until the pending `trial1` freeze is resolved. They were **not**
applied in this commit.

## 4. Current market-broker context

The 2026-12-15 demo audit found `stops_level = 0`, `freezing_level = 0` and
healthy contract/tick values on XAUUSD, EURUSD, GBPUSD and USDJPY. That removes
the F2 trigger on that demo server today but does not remove F1 or F3. F1 is a
general consequence of re-reading the tick in `Executor.place` after sizing;
F3 is a general robustness gap on any broker disconnect or send error.

## 5. Evidence state (unchanged)

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Pre-registered trials passed / failed / pending | **0 / 5 / 1** |
| Pending trial | `trial1`, sealed until **2027-01-27 23:59:00 UTC** |
| Lab hypotheses (separate from official registry) | 4 pre-registered, 4 rejected on fresh holdouts |
| Live state | Paper only; live disabled; funded size `0.00`; live start refused |

No finding here changes the conclusion that the five-voice signal has **NO
INFORMATION** and no demonstrated per-trade edge after costs. This audit
improves safety documentation only.

## 6. Verification and constraints

- Targeted tests: `python -m pytest tests/test_execution_risk_audit.py -o addopts="" -q` — **7 passed**.
- Full suite: `python -m pytest -o addopts="" -q` — **809 passed** (re-run after this report).
- Reproducer: `python scripts/execution_risk_audit.py` — exit 1 expected with
  4 failed checks out of 5 (control passes; F1, F2, F3, F4 fail).
- Secret audit: `python scripts/audit_secrets.py` — clean.
- Frozen paths (`agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py`, `runner.py`), `config.json` and
  `research/trials/trials.jsonl` have an empty diff since `836dcc7`.
- Pending-trial guard: `scripts.legacy_london_tp4.check_source_digest()` still
  refuses branch drift as designed; no evaluator was run and `trial1` was not
  read.
- `git diff --check`: clean.

Paper only. No validated edge. No live switch.
