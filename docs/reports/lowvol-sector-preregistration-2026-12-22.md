# Low-volatility sector rotation - pre-registration (2026-12-22)

Status: **PRE-REGISTERED before the 2000-2017 sector ETF holdout was
evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Two prior pre-registered momentum hypotheses failed their holdouts:

1. Daily 63-bar absolute time-series momentum on XAUUSD/EURUSD/GBPUSD/USDJPY
   (2005-2017): Sharpe 0.347, bootstrap CI low -0.0316%/week, max drawdown
   -20.3%; 3 of 8 gates failed.
2. Monthly 12-1 cross-sectional momentum across nine asset-class ETFs
   (2006-2017): net CAGR 7.94%, Sharpe 0.621, max drawdown -23.9%; 9 of 10 gates
   passed but the -20% drawdown gate failed.

Both momentum families are closed. An FX-carry test was attempted next, but
the FRED data host timed out/refused connections for both FX and interest-rate
series, so no carry data was evaluated. No carry result exists.

This study tests a different, risk-based mechanism: the **low-volatility
anomaly** at the US sector level. The economic rationale is that leverage
constraints and lottery-seeking demand can cause high-volatility assets to be
overpriced relative to their risk, while low-volatility/defensive sectors can
deliver better risk-adjusted returns. The hypothesis is:

> Over the untouched 2000-2017 daily history of nine US sector SPDR ETFs, a
> monthly long-only rotation into the three lowest-volatility sectors has
> positive net return after ETF costs and improves risk-adjusted return and
> drawdown versus an equal-weight buy-and-hold portfolio of the same sectors.

This is not momentum: the signal ranks trailing volatility, not past returns.
It is a single, simple defensive rotation rule.

## 2. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, 1999-01-04 to
2017-12-29, adjusted close (`adjclose`) and raw open/close, fetched with a
browser user-agent. Only coverage metadata (bar counts, date ranges, timestamp
hours) was inspected before this document was written; no sector returns,
volatility ranks or strategy results were computed.

| Ticker | Sector | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| XLB | Materials | 4,780 | 1999-01-04 | 2017-12-29 | `6a7bf77c15da263fe3321c4bc4736358fc03575fe5b003ee32aa486e3bbef476` |
| XLE | Energy | 4,780 | 1999-01-04 | 2017-12-29 | `c0da316b07226d9ad2fd67cee9e74f630a77122b5af28178d677e453ef512ba8` |
| XLF | Financials | 4,780 | 1999-01-04 | 2017-12-29 | `5130ea44d93ba0d80577b5015699c1a1a26ebf0f68f59d748affa7e43c7ec1e5` |
| XLI | Industrials | 4,780 | 1999-01-04 | 2017-12-29 | `f03dbd09bc65bf8fe0c81aefcfc28b881b02066a8a6c593e6957a283eb29a211` |
| XLK | Technology | 4,780 | 1999-01-04 | 2017-12-29 | `5a64c6058ec8123f4680b7a3ef6b30888b99064be51856669285d31c77412dd3` |
| XLP | Consumer Staples | 4,780 | 1999-01-04 | 2017-12-29 | `af44f752f4d4af312f734b3c8b1e91d138c0b1afb90db06d1acf8b4de90c2381` |
| XLU | Utilities | 4,780 | 1999-01-04 | 2017-12-29 | `d25c28b9480d0d587622a04cf6a5f5648f5c7efaef8af41082bd6602c883b325` |
| XLV | Health Care | 4,780 | 1999-01-04 | 2017-12-29 | `b775581b23049a72529bb01204efde94145f3b69901a2ba0f04fc1740759ac15` |
| XLY | Consumer Discretionary | 4,780 | 1999-01-04 | 2017-12-29 | `297acb23adcb743acd7e55cc0baba0b055eedf8bef1717d5518d7c915493b4a1` |

- Common intersection: **4,780 trading days**, 1999-01-04 to 2017-12-29.
- Panel SHA-256: `67981b02bd8c542541aa6313a4639e2d8285c238a4e5989664edb90a7028a83c`.
- Timestamps are US session dates (13:30/14:30 UTC); no timezone shift is
  applied. Weekend rows are dropped.
- `adjclose` is the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns include
  distributions and splits.
- Rows with missing/non-positive open, close or adjusted close are dropped;
  duplicate dates keep the last row.

The 1999-2017 period overlaps the prior ETF holdout (2006-2017), but the nine
sector SPDRs were not part of either prior test and the mechanism is
volatility, not momentum. Sector ETFs are US-listed proxies, not MT5-tradable
CFDs; the result is signal validation, not a broker execution record.

## 3. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common trading date** of month `t`.
2. For each sector ETF `i`, compute annualized trailing realized volatility of
   daily total returns over the previous 252 common bars:
   `V_i,t = std(adjclose_i / adjclose_i.shift(1) - 1, 252 bars) * sqrt(252)`.
   If fewer than 252 prior returns exist, sector `i` is inactive.
3. Rank sectors by `V_i,t` ascending (ties broken by ticker alphabetically).
4. Select the **3 lowest-volatility sectors**. If fewer than 3 are valid, hold
   all valid sectors. There is no cash filter: after warm-up the book is fully
   invested in the selected sectors.
5. Target weight: equal weight `1 / k` across the `k` selected sectors. No
   leverage, no shorting, no volatility scaling, no return-momentum filter.
6. Execute at the **open of the next common trading date** after `t_sig`
   (normally the first trading day of month `t+1`). Exit at the open of the
   first common trading date of month `t+2` (the next monthly rebalance).
7. Asset returns are total returns: `adjusted_open_exit /
   adjusted_open_entry - 1`.
8. Costs: **5 basis points one-way** on turnover, charged against end-of-month
   drifted weights, then the book is reset to target. Cost stress doubles this
   to 10 bps one-way. Cash earns 0%. ETF expense ratios are embedded in
   NAV/adjusted prices; no separate commission is charged.
9. The first evaluated month is the first month-end with at least 252 prior
   daily returns. The volatility warm-up is not counted as performance.

The implementation is `scripts/lab_lowvol.py` (`simulate`, mode `lowvol`,
`top_n=3`, `vol_window=252`, `cost_bps=5.0`). Tests are in
`tests/test_lab_lowvol.py`.

## 4. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, volatility window, top-N, cost,
sub-period or gate may be changed after seeing holdout results. Additive
diagnostics (cost x2, equal-weight buy-and-hold, bootstrap interval,
sub-periods, per-symbol contributions) are reported, but only the pre-specified
primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **180** monthly observations after warm-up.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12)) >= **0.50**.
4. t-stat of the mean monthly net return >= **2.0**.
5. 95% circular block-bootstrap CI for mean monthly net return has lower bound
   **> 0** (block 6 months, 5,000 resamples, seed 42).
6. Max drawdown no worse than **-30%**.
7. Positive net CAGR in at least **2 of 3** sub-periods by entry date:
   2000-2005, 2006-2011, 2012-2017.
8. Cost-stress (10 bps one-way) net CAGR > 0.
9. Sharpe exceeds the equal-weight monthly-rebalanced buy-and-hold benchmark
   over the exact same months and cost assumptions.
10. Max drawdown is no worse than the equal-weight buy-and-hold benchmark over
    the exact same months.

The equal-weight benchmark holds all nine sector ETFs at 1/9 each, rebalanced
monthly with the same 5 bps one-way cost.

## 5. Decision rule

- **All gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-22 (pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`). It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** the hypothesis is rejected for this holdout. Record the
  negative result; do not re-tune on the holdout; do not promote. The
  low-volatility sector family is then closed for this research cycle.

## 6. Multiple-testing and selection disclosure

This is the **third** pre-registered hypothesis in the 2026-12-22 research
cycle, after two failed momentum tests. The 2000-2017 sector ETF data has not
been used for selection; the universe, 252-day volatility window, top-three
selection and gates are chosen a priori for a simple defensive rotation rule.
Multiple testing still raises false-positive risk, so the Sharpe, t-stat and
bootstrap-CI gates are required in addition to drawdown and benchmark gates.

The prior FRED carry attempt did not obtain usable data (host timeouts/DNS
failures) and produced no result. No sector ETF prices, returns or volatility
ranks were inspected before this document was written.

## 7. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL.
- No change to `config.json` or funded/live permissions.
- No claim that this is a validated live edge; a forward trial is still
  required even if the holdout passes.
- No re-use of the failed momentum holdouts for parameter selection.

## 8. Reproduction

```powershell
python -m pytest tests/test_lab_lowvol.py -q
python scripts/lab_lowvol.py coverage --out state/lab_lowvol/coverage.json
python scripts/lab_lowvol.py holdout --out state/lab_lowvol/holdout_2026-12-22.json
```

The holdout command must be run only after this document and the module are
committed and pushed. The results report records the panel SHA-256, raw source
hashes, pre-registration commit, metrics and gate outcomes.
