# Portfolio heat, correlation and Kronos calibration — visibility only

**Date:** 2026-12-09<br>
**Branch:** `upgrade/performance-reliability`<br>
**Scope:** Read-only telemetry. No order, sizing, entry or exit rule changed.<br>
**Verdict:** **NO CHANGE** to the strategy. Nothing here blocks or promotes a
trade.

## Why visibility, not another filter

The research already rejected a hard meta-label filter and an aggressive
correlation cap: with a two-position book and a small live sample, another block
would mostly reduce trading rather than improve it. The missing piece was
measurement. If two open positions are the same bet, or if the whole book risks
more than the per-trade budget implies, that should be **visible** before anyone
decides to change a rule.

## 1. Portfolio heat (`core/portfolio.py`)

For every open position the runner now estimates the USD loss if the stop is
hit:

- USD-quoted symbols (XAUUSD, EURUSD, GBPUSD): `distance × volume × contract`.
- USD-base symbols (USDJPY, USDCHF): the same value divided by the entry price.
- Crosses/metals that do not quote in USD are flagged `approx`.

The summary reports `open_risk_usd`, `heat_pct` (risk / equity), `gross_lots`,
per-symbol concentration, and counts of positions with no stop or no known
contract size. It is an approximation for visibility, not a replacement for
broker margin accounting.

## 2. Correlation of the open book

When at least two symbols are open, the runner reads the last 96 bars for those
symbols only, converts closes to simple returns and computes pairwise Pearson
correlation. The summary exposes the full matrix, every pair and the largest
absolute pair. A 60-second cache keyed by `(ticket, volume, stop)` prevents
repeated bar reads while the book is unchanged; a new, closed or resized
position refreshes it immediately.

Like the heat figure, this is **not** a gate. There is no suppression of a
second trade and no correlation-based veto.

## 3. Non-blocking wiring

`TradingAgentRunner._portfolio_snapshot(...)` runs after the per-symbol cycle
and before the live-board write. The whole method is wrapped: a broker error
returns the previous summary (or an empty one) and can never break trading. The
result is written to `state/live.json` under `portfolio` and logged:

```text
portfolio: 2 pos, heat 0.31% ($310.00), unprotected 0, max |corr| 0.82
```

The dashboard appends `heat` and `ρ` (largest absolute pair) to the position
line. No new config key is required.

## 4. Kronos calibration

The scorecard already reports hit rate, average error and an
agreement/unanimous split. It now adds Brier score, expected calibration error
(ECE) and reliability bins for **multi-run** forecasts, where `agreement` is a
real probability (share of independent passes voting the same way). Single-run
forecasts always report `agreement=1.0` and are excluded.

Current `state/kronos_score.json` sample (37 graded next-bar calls, 34 from the
ensemble):

| Metric | Value |
|---|---:|
| Base hit rate | 47.1% |
| Brier score | 0.477 |
| ECE | 0.452 |
| Unanimous bin, mean predicted | 1.00 |
| Unanimous bin, observed hit rate | 46.2% (26 calls) |
| Split bin, mean predicted | 0.67 |
| Split bin, observed hit rate | 50.0% (8 calls) |

The honest read: on this small live sample, ensemble agreement is **not** a
calibrated probability. Unanimous Kronos calls hit less than half the time. That
does not authorise a new filter by itself; it says the confidence scaling in the
consensus deserves scrutiny and more grading before the model gets more weight.
The dashboard shows the Brier/ECE line next to the existing hit-rate panel.

## Verification

- `python -m pytest`: **385 passed** (370 before this batch).
- `python -m py_compile core/portfolio.py core/kronos_score.py runner.py
  dashboard.py`: clean.
- New tests cover heat math, USD-base conversion, missing stops, correlation
  extremes, runner caching, book changes and failure isolation.
- `config.json` unchanged; no tracked `state/` changes.

## Limits

- Heat is a stop-risk estimate, not mark-to-market exposure; a position without
  a stop is counted as unprotected, not as infinite risk.
- Correlation uses M15 closes over a short window and is descriptive. Regime
  shifts can change it quickly.
- The Kronos calibration sample is small. Treat it as a monitoring signal, not
  proof that the model is useless or that a filter would help.
- The strategy verdict remains **NO CHANGE**.
