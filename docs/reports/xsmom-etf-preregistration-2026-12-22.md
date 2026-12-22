# Cross-sectional ETF momentum - pre-registration (2026-12-22)

Status: **PRE-REGISTERED before the 2006-2017 ETF holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

The first pre-registered lab hypothesis - daily 63-bar time-series momentum on
XAUUSD/EURUSD/GBPUSD/USDJPY - failed its 2005-2017 holdout (Sharpe 0.347,
bootstrap CI low -0.0316%/week, max drawdown -20.3%; 3 of 8 gates failed) and
is closed. Re-tuning that rule is not allowed on its spent samples.

This study tests a different economic mechanism: **cross-sectional momentum**
(relative strength) across major asset classes. The hypothesis is that assets
with strong intermediate-term relative returns continue to outperform over the
next month, while an absolute-momentum filter moves the book to cash when no
asset has positive momentum. This is not the same as the rejected absolute
trend rule: it ranks assets against each other, uses a monthly 12-1 signal, and
holds a concentrated top-three book rather than equal-weighting every positive
asset.

The hypothesis is falsifiable and deliberately small:

> Over the untouched 2006-2017 daily history of nine liquid asset-class ETFs, a
> monthly long-only top-three 12-1 cross-sectional momentum rule has positive
> net return after ETF costs and adds risk-adjusted value versus an equal-weight
> buy-and-hold portfolio of the same assets.

## 2. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, 2005-01-03 to
2017-12-29, adjusted close (`adjclose`) and raw open/close, fetched with a
browser user-agent. The common intersection begins when the youngest fund
(`DBC`) starts.

| Ticker | Asset class | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| SPY | US large-cap equity | 3,272 | 2005-01-03 | 2017-12-29 | `9050a5238c8c053d714c9413a452649c0f25fce35e8c112e74f687845573da4a` |
| IWM | US small-cap equity | 3,272 | 2005-01-03 | 2017-12-29 | `0cf941417133a6019b37bb994cf65d491605ceacbafb6396735bbf3035ef0951` |
| EFA | Developed ex-US equity | 3,272 | 2005-01-03 | 2017-12-29 | `2c73032d3d9814c386cde78d3f3346a5f945721fc68a49dd472b15cad2d8888e` |
| EEM | Emerging-market equity | 3,272 | 2005-01-03 | 2017-12-29 | `52ecf1cf151bc88aef1c5c18b769b7927e923ca753f6854e399d286174e4d0f1` |
| TLT | US long Treasuries | 3,272 | 2005-01-03 | 2017-12-29 | `512adf1267809e90da19b5954d13864a74a8ce94f10459dbd656aeee7f76f875` |
| IEF | US 7-10y Treasuries | 3,272 | 2005-01-03 | 2017-12-29 | `fe70c7a61bb9a01150a8a26b2181394f94e5a80241e0e6dc8e6b0dbedb6cfdbd` |
| GLD | Gold | 3,272 | 2005-01-03 | 2017-12-29 | `20e6eabddd0a3a177538e01b93eceb21d719620a1aa24546d956e9159cbbfb3c` |
| DBC | Broad commodities | 2,997 | 2006-02-06 | 2017-12-29 | `7729e0ab863c573d9265c704b5d0a2fb874a0f016226165ff62409ee90317ea0` |
| VNQ | US REITs | 3,272 | 2005-01-03 | 2017-12-29 | `66a98a71d7623696e31c51eed88d0bf9588bb67780fec698c990eff2d53408e1` |

- Common intersection: **2,997 trading days**, 2006-02-06 to 2017-12-29.
- Panel SHA-256: `6271446baf358c8ac8c3c3e968d3c47a63456aeb746e808e102a47d64dd42d1f`.
- Timestamps are US session dates (13:30/14:30 UTC); no timezone shift is
  applied. Weekend rows are dropped.
- `adjclose` is used as the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns include
  distributions and splits.
- Rows with missing/non-positive open, close or adjusted close are dropped;
  duplicate dates keep the last row.

Only coverage metadata (bar counts, date ranges, timestamp hours) was inspected
before this document was written. No ETF returns, momentum ranks or strategy
results were computed. `GLD` had been downloaded earlier as an optional
diagnostic for the rejected TSMOM study but was never evaluated; it is now one
of the nine pre-registered assets.

## 3. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common trading date** of month `t` (normally the
   last business day).
2. For each ETF `i`, compute 12-1 momentum:
   `M_i,t = adjclose_i(t_sig - 21) / adjclose_i(t_sig - 252) - 1`.
   This is approximately the 12-month return skipping the most recent month.
   If fewer than 252 prior common bars exist, ETF `i` is inactive.
3. Keep only ETFs with `M_i,t > 0`.
4. Rank those ETFs by `M_i,t` descending (ties broken by ticker alphabetically).
5. Select the top **3**. If fewer than 3 have positive momentum, hold all
   positive-momentum ETFs. If none are positive, hold cash.
6. Target weight: equal weight `1 / k` across the `k` selected ETFs; otherwise
   all weights `0` (cash, 0% return). No leverage, no shorting, no volatility
   scaling, no additional filters.
7. Execute at the **open of the next common trading date** after `t_sig`
   (normally the first trading day of month `t+1`). Exit at the open of the
   first common trading date of month `t+2` (the next monthly rebalance).
8. Asset returns are total returns: `adjusted_open_exit /
   adjusted_open_entry - 1`.
9. Costs: **5 basis points one-way** on turnover, charged against
   end-of-month drifted weights, then the book is reset to target. Cost stress
   doubles this to 10 bps one-way. Cash earns 0%. ETF expense ratios are
   already embedded in NAV/adjusted prices; no separate commission is charged.
10. The first evaluated month is the first month-end with at least 252 prior
    common bars. The lookback warm-up is not counted as performance.

The implementation is `scripts/lab_xsmom.py` (`simulate`, mode `xsmom`,
`top_n=3`, `lookback=252`, `skip=21`, `cost_bps=5.0`). Tests are in
`tests/test_lab_xsmom.py`.

## 4. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, lookback, skip, top-N, cost,
sub-period or gate may be changed after seeing holdout results. Additive
diagnostics (cost x2, equal-weight buy-and-hold, SPY buy-and-hold, bootstrap
interval, sub-periods, per-symbol contributions) are reported, but only the
pre-specified primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **100** monthly observations after warm-up.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12)) >= **0.50**.
4. t-stat of the mean monthly net return >= **2.0**.
5. 95% circular block-bootstrap CI for mean monthly net return has lower bound
   **> 0** (block 6 months, 5,000 resamples, seed 42).
6. Max drawdown no worse than **-20%**.
7. Positive net CAGR in at least **2 of 3** sub-periods by entry date:
   2007-2009, 2010-2013, 2014-2017.
8. Cost-stress (10 bps one-way) net CAGR > 0.
9. Sharpe exceeds the equal-weight monthly-rebalanced buy-and-hold benchmark
   over the exact same months and cost assumptions.
10. Max drawdown is no worse than the equal-weight buy-and-hold benchmark over
    the exact same months.

The equal-weight benchmark holds all nine ETFs at 1/9 each, rebalanced monthly
with the same 5 bps one-way cost. SPY buy-and-hold is reported as a diagnostic,
not a gate.

## 5. Decision rule

- **All gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-22 (pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`). It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** the hypothesis is rejected for this holdout. Record the
  negative result; do not re-tune on the holdout; do not promote. This
  cross-sectional momentum family is then closed for this research cycle.

## 6. Multiple-testing and selection disclosure

This is the second pre-registered hypothesis in the 2026-12-22 research cycle,
after the rejected daily TSMOM test. Two tests increase the chance of a
false-positive result. The t-stat >= 2.0 and bootstrap-CI gates are therefore
required in addition to the Sharpe gate. The universe and parameters were
chosen a priori for economic diversification and canonical 12-1 momentum, not
by scanning the 2006-2017 ETF returns. No ETF-level holdout result has been
computed yet.

The 2006-2017 calendar period overlaps the rejected TSMOM holdout, but the
assets and mechanism are different. The prior study used `GC=F` and three FX
pairs with absolute 63-day trend; this study uses nine equity/bond/commodity/
REIT ETFs with relative 12-1 momentum. GLD is correlated with the prior gold
proxy; this overlap is disclosed and is one reason the result will be treated
as signal validation, not a broker-executable track record.

## 7. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL.
- No change to `config.json` or funded/live permissions.
- No claim that this is a validated live edge; a forward trial is still
  required even if the holdout passes.
- No re-use of the failed TSMOM holdout for parameter selection.

## 8. Reproduction

```powershell
python -m pytest tests/test_lab_xsmom.py -q
python scripts/lab_xsmom.py coverage --out state/lab_xsmom/coverage.json
python scripts/lab_xsmom.py holdout --out state/lab_xsmom/holdout_2026-12-22.json
```

The holdout command must be run only after this document and the module are
committed and pushed. The results report records the panel SHA-256, raw source
hashes, pre-registration commit, metrics and gate outcomes.
