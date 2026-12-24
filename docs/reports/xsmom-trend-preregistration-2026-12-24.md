# Trend-filtered cross-sectional ETF momentum — pre-registration (2026-12-24)

Status: **PRE-REGISTERED before the 2018–2026 ETF holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

The prior 2026-12-22 cycle closed three pre-registered hypotheses, all
rejected without promotion:

- daily 63-day time-series momentum on gold and FX failed 3 of 8 gates;
- monthly 12-1 cross-sectional ETF momentum passed 9 of 10 gates (net CAGR
  7.94%, Sharpe 0.621, t = 2.04) but failed the max-drawdown gate (-23.9%
  versus -20%);
- low-volatility sector rotation passed 9 of 10 gates but failed its max
  drawdown gate (-33.9% versus -30%).

The unfiltered rules remain closed; none is re-tuned on its spent sample. This
is a **new, fourth pre-registered hypothesis** in a new cycle, tested on a
fresh 2018–2026 holdout that has never been used for any strategy evaluation.

The economic addition is a canonical **200-day simple moving-average trend
filter** on each asset, a standard risk-management overlay in trend-following
and tactical asset allocation. The hypothesis is deliberately simple and
falsifiable:

> Over the untouched 2018–2026 daily history of nine liquid asset-class ETFs,
> a monthly long-only top-three 12-1 momentum rule that holds only ETFs whose
> adjusted close is above their 200-day simple moving average has positive net
> return after ETF costs, adequate statistical support, controlled drawdown,
> and adds risk-adjusted value versus an equal-weight buy-and-hold portfolio.

The 200-day window, 12-1 momentum parameters, top-three book, universe and cost
assumption are fixed a priori from standard practice; no parameter scan was
run on the prior spent samples or the new holdout. The hypothesis was motivated
in part by the prior drawdown failures, which is disclosed selection context;
the new period is the out-of-sample test.

## 2. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, 2018-01-01 to
2026-12-24 (last bar 2026-12-23), adjusted close (`adjclose`) and raw
open/close, fetched with a browser user-agent. The raw JSON files were
downloaded to git-ignored `state/lab_xsmom_trend/raw/` before this document was
written; only coverage metadata (bar counts, date range, timestamps, SHA-256)
was inspected. No ETF returns, ranks, signals or strategy results were
computed before this pre-registration was committed and pushed.

| Ticker | Asset class | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| SPY | US large-cap equity | 2,257 | 2018-01-02 | 2026-12-23 | `03679cb814365ee1caa7e39674bb2195d3dd1493054df4d0944769590bc86146` |
| IWM | US small-cap equity | 2,257 | 2018-01-02 | 2026-12-23 | `da6efa1f4f38905e7eb4f1fee240241f57b0bc7469033c95291d779640c451af` |
| EFA | Developed ex-US equity | 2,257 | 2018-01-02 | 2026-12-23 | `60cac2ad950ede3715bc8137bd9e449e4168adc7611447cc1befc411e61ecb28` |
| EEM | Emerging-market equity | 2,257 | 2018-01-02 | 2026-12-23 | `1e1c23e26aa02c71584c549ac9d700fc509430965eac4dfc3c870563fb9d31a1` |
| TLT | US long Treasuries | 2,257 | 2018-01-02 | 2026-12-23 | `be31e54113c83b8e946eba2999054298abca32cb5603569d099d2bcf68959a06` |
| IEF | US 7-10y Treasuries | 2,257 | 2018-01-02 | 2026-12-23 | `99178faf0c1f02d502a0bc74c7c5df0c86a82d1680350376b1de4fa35dbed650` |
| GLD | Gold | 2,257 | 2018-01-02 | 2026-12-23 | `9fde8d92847ddf156de030a057931ff737833a0022b78959268c6c8d1a181d76` |
| DBC | Broad commodities | 2,257 | 2018-01-02 | 2026-12-23 | `c82b78ece7706905a2674780c426f840bf1d7c5d7dba00cda9afe4b72647900c` |
| VNQ | US REITs | 2,257 | 2018-01-02 | 2026-12-23 | `0c9319cbde84b99a8778cfa22f4d3154edcc6b84ad8a0537c2fb5b803d90607d` |

- Common intersection: **2,257 trading days**, 2018-01-02 to 2026-12-23.
- Panel SHA-256: `372933d15173c3273671c736b6c5b86b1dfbc742096dd29851c34950130c9b4e`.
- Timestamps are US session dates; weekend rows are dropped.
- `adjclose` is used as the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns include
  distributions and splits.
- Rows with missing/non-positive open, close or adjusted close are dropped;
  duplicate dates keep the last row.

## 3. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common trading date** of month `t` (normally the
   last business day).
2. For each ETF `i`, compute 12-1 momentum:
   `M_i,t = adjclose_i(t_sig - 21) / adjclose_i(t_sig - 252) - 1`.
3. Trend filter: `T_i,t = adjclose_i(t_sig) > mean(adjclose_i over the last 200
   common bars ending at t_sig)`.
4. An ETF is eligible only if **both** `M_i,t > 0` and `T_i,t` is true.
5. Rank eligible ETFs by `M_i,t` descending (ties broken by ticker
   alphabetically).
6. Select the top **3** eligible ETFs. If fewer than 3 are eligible, hold all
   eligible ETFs. If none are eligible, hold cash.
7. Target weight: equal weight `1 / k` across the `k` selected ETFs; otherwise
   all weights `0` (cash, 0% return). No leverage, no shorting, no volatility
   scaling, no additional filters.
8. Execute at the **open of the next common trading date** after `t_sig`
   (normally the first trading day of month `t+1`). Exit at the open of the
   first common trading date of month `t+2` (the next monthly rebalance).
9. Asset returns are total returns: `adjusted_open_exit /
   adjusted_open_entry - 1`.
10. Costs: **5 basis points one-way** on turnover, charged against
    end-of-month drifted weights, then the book is reset to target. Cost stress
    doubles this to 10 bps one-way. Cash earns 0%. ETF expense ratios are
    embedded in NAV/adjusted prices; no separate commission is charged.
11. The first evaluated month is the first month-end with at least 252 prior
    common bars (which also satisfies the 199-prior-bar 200-day SMA warm-up).
    Warm-up is not counted as performance.

The implementation is `scripts/lab_xsmom_trend.py` (`simulate`, mode
`xsmom_trend`, `top_n=3`, `lookback=252`, `skip=21`, `trend_window=200`,
`cost_bps=5.0`). Tests are in `tests/test_lab_xsmom_trend.py`.

## 4. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, lookback, skip, trend window,
top-N, cost, sub-period or gate may be changed after seeing holdout results.
Additive diagnostics (cost x2, equal-weight buy-and-hold on the same window,
bootstrap interval, sub-periods, yearly metrics, per-symbol contributions,
months in cash and average trend-blocked count) are reported, but only the
pre-specified primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **80** monthly observations after warm-up.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12)) >= **0.50**.
4. t-stat of the mean monthly net return >= **2.0**.
5. 95% circular block-bootstrap CI for mean monthly net return has lower bound
   **> 0** (block 6 months, 5,000 resamples, seed 42).
6. Max drawdown no worse than **-20%**.
7. Positive net CAGR in at least **2 of 3** sub-periods by entry date:
   2019–2021, 2022–2024, 2025–2026.
8. Cost-stress (10 bps one-way) net CAGR > 0.
9. Sharpe exceeds the equal-weight monthly-rebalanced buy-and-hold benchmark
   over the exact same months and same 5 bps cost assumption.
10. Max drawdown is no worse than the equal-weight buy-and-hold benchmark over
    the exact same months.

The equal-weight benchmark holds all nine ETFs at 1/9 each, rebalanced monthly
with the same 5 bps one-way cost. It is diagnostic and gate 9/10 reference only.

## 5. Decision rule

- **All gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-24, pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`. It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the later forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** hypothesis fails for this holdout. Record the negative
  result; do not re-tune on the holdout; do not promote. The family is closed
  for this cycle.

## 6. Multiple-testing and overlap disclosure

This is the fourth pre-registered lab hypothesis in the December 2026 research
programme, after three rejected tests. The 2018–2026 calendar period partially
overlaps the rejected TSMOM development sample (MT5 broker D1 gold/FX bars,
2018–2025), but that study contained no ETFs and no ETF results were computed
there. The prior cross-sectional ETF study used the same nine tickers only for
2005–2017; this 2018–2026 panel is strictly later and has never been evaluated.

Using a fresh sample for a modified rule after observing a prior drawdown
failure can still be affected by selection bias; the disclosed four-test
programme, t-stat gate, bootstrap CI gate, cost stress and fresh holdout are
the safeguards. The result is signal validation, not a broker-executable track
record, and never a claim of live edge.

## 7. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL.
- No change to `config.json`, funded size, or live permissions.
- No claim that this is a validated live edge; a forward trial is still
  required even if the holdout passes.
- No re-use of any spent 2005–2017 holdout for parameter selection or
  re-tuning.

## 8. Reproduction

```powershell
python -m pytest tests/test_lab_xsmom_trend.py -q
python scripts/lab_xsmom_trend.py coverage --out state/lab_xsmom_trend/coverage.json
python scripts/lab_xsmom_trend.py holdout --out state/lab_xsmom_trend/holdout_2026-12-24.json
```

`state/` is git-ignored. The holdout command must be run only after this
document and the module are committed and pushed. The results report records
the panel SHA-256, raw source hashes, pre-registration commit, metrics and gate
outcomes.
