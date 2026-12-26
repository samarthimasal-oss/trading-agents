# Volatility-scaled country-ETF trend - pre-registration (2026-12-26)

Status: **PRE-REGISTERED on `main` before the 2001-2026 developed-country ETF
holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Five prior pre-registered lab hypotheses in the December 2026 research
programme were evaluated once each and all failed at least one frozen gate:

1. daily 63-bar time-series momentum on gold and three FX majors (2005-2017);
2. 12-1 cross-sectional ETF momentum across nine asset-class ETFs (2006-2017);
3. low-volatility sector rotation across nine US sector SPDRs (2000-2017);
4. 200-day trend-filtered cross-sectional ETF momentum on nine asset-class
   ETFs (2018-2026);
5. six-currency G10-ex-majors policy-rate FX carry (2007-2026).

The first three result reports are on `main`; reports for hypotheses 4 and 5
are on the pushed `simplify/agent-filters` branch
(`docs/reports/xsmom-trend-holdout-results-2026-12-24.md`,
`docs/reports/fxcarry-holdout-results-2026-12-26.md`). In particular, the
unmanaged monthly momentum rules passed most statistical gates but breached
their pre-registered drawdown limits, while FX carry did not survive retail
costs. No strategy was promoted and no forward trial was opened.

This study tests a different, risk-managed trend-following hypothesis on a
fresh universe of **twelve developed-country equity ETFs ex-US**:

> Over the untouched 2001-2026 daily history of twelve developed-country ETFs,
> a monthly long-only rule that selects country ETFs with positive 12-1
> momentum and price above their 200-day simple moving average, equal-weights
> the eligible countries, and scales the book to a 10% annualized trailing
> volatility target (capped at 100% invested, remainder in cash) has positive
> net return after 10 bps one-way costs, adequate statistical support,
> controlled drawdown, and adds risk-adjusted value versus an equal-weight
> monthly-rebalanced basket of the same twelve ETFs.

Motivation and prior literature (metadata verified via Crossref on 2026-12-26;
full texts were not retrieved and no third-party code was copied):

- Moskowitz, Ooi & Pedersen (2012), "Time series momentum", *Journal of
  Financial Economics* 104(2), 228-250, DOI `10.1016/j.jfineco.2011.11.003`.
- Barroso & Santa-Clara (2015), "Momentum has its moments", *Journal of
  Financial Economics* 116(1), 111-120, DOI `10.1016/j.jfineco.2014.11.010`.
- Daniel & Moskowitz (2016), "Momentum crashes", *Journal of Financial
  Economics* 122(2), 221-247, DOI `10.1016/j.jfineco.2015.12.002`.

These citations motivate trend following and volatility-managed equity
momentum; they are not evidence that this specific retail-cost ETF rule is
profitable. The rule, universe, period and gates below were fixed before any
country-ETF returns, ranks, volatility scales or strategy results were
computed or inspected.

## 2. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, fetched with a browser
user-agent and stored under git-ignored `state/lab_country_trend/raw/`. The raw
JSON files were downloaded before this document was written; only coverage
metadata (bar counts, date ranges, timestamps, SHA-256) was inspected. No
returns, momentum ranks, volatility scales or strategy results were computed
before this pre-registration was committed and pushed on `main`.

| Ticker | Country/region | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| EWA | Australia | 7,744 | 1996-03-18 | 2026-12-24 | `e9c0af20a90cd540327adba132228ddbea07d7d7c0d5d89e1cdc6d6162de769d` |
| EWC | Canada | 7,744 | 1996-03-18 | 2026-12-24 | `57c8c5eab487dc464870e4a36ad4cac8474557488db5a5e511f3e7493a99c68d` |
| EWG | Germany | 7,744 | 1996-03-18 | 2026-12-24 | `263574d0771263c6d5dbebfd21bf895ce4b602b51d38786ddc4792daa3559d13` |
| EWH | Hong Kong | 7,744 | 1996-03-18 | 2026-12-24 | `1ea82b81407f615b9d341b4b359b08a1e81d8475bada8a208d334570e97f93bf` |
| EWI | Italy | 7,744 | 1996-03-18 | 2026-12-24 | `4fffbd76040903c860771ee5e2bd65665dc1f8da452b4b9e74e3d37ff1966938` |
| EWJ | Japan | 7,744 | 1996-03-18 | 2026-12-24 | `1fa2142d84f99f04ee661560f30c79c637ec856cc2da902f15116ac8480784af` |
| EWL | Switzerland | 7,744 | 1996-03-18 | 2026-12-24 | `83af9ab34f5f1cb361b793f4efa7182a60f002621cca284f72b5e0f5e605c91e` |
| EWN | Netherlands | 7,744 | 1996-03-18 | 2026-12-24 | `9271ac2ae6943133b43720e83c1e1b13d0d70fad923b4d3e63b9035d020b0e02` |
| EWQ | France | 7,744 | 1996-03-18 | 2026-12-24 | `b59578b6a5c82b8d680e21837e7c72efe4cadb4cdd4adbed9a387883ad96d2fe` |
| EWP | Spain | 7,744 | 1996-03-18 | 2026-12-24 | `7a9caff06460733376b19d2e72b17ad9fe9cf7e7f53955e20ccb36719b86d32a` |
| EWS | Singapore | 7,744 | 1996-03-18 | 2026-12-24 | `0471b86303d09395d0adf5ed917da0a37d50b0bfb02ec2ff67d14ea22b038d52` |
| EWU | United Kingdom | 7,744 | 1996-03-18 | 2026-12-24 | `bc55f4fd40bd3afdadaf0fa66a7854e9e11457a68b4b1f4412e0944095cb93e0` |

- Common intersection: **7,744 trading days**, 1996-03-18 to 2026-12-24.
- Panel SHA-256 (open and close frames): `49c7ba336a5ab1ae1c5f05eda84f8b60cda63d837a08c3552c5ada720639241f`.
- Timestamps are US session dates; no timezone shift is applied. Weekend rows
  are dropped and duplicate dates keep the last row.
- Yahoo's `adjclose` is the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns include
  distributions and splits.
- Rows with missing or non-positive open, close or adjusted close are dropped.
  Common dates are the intersection across all twelve ETFs.
- Data before 2001 is used only for indicator and warm-up history; no
  performance before 2001 is counted. The raw fetch starts at 1995-01-01, well
  before the first Yahoo bar (1996-03-18), so the fetch window is deterministic.

## 3. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common trading date** of month `t`.
2. For each ETF `i`, compute 12-1 momentum using adjusted closes:
   `M_i = P_i[t_sig - 21 bars] / P_i[t_sig - 252 bars] - 1`.
   If the required history or prices are unavailable, the ETF is ineligible.
3. Compute the 200-day simple moving average of adjusted closes ending at
   `t_sig` (200 observations including `t_sig`). The ETF passes the trend
   filter only when `P_i[t_sig] > SMA_200(P_i)[t_sig]` (strict).
4. Eligible set `E` = ETFs with `M_i > 0` **and** passing the 200-day trend
   filter. If `E` is empty, target weights are 0 for all ETFs (cash, 0%).
5. Let `k = |E|`. Base weights are equal: `1 / k` for each `i in E`.
6. Estimate portfolio volatility at `t_sig` from the trailing **63 common
   daily simple returns** of the equal-weight eligible book: compute each
   eligible ETF's daily adjusted-close returns, average them equally each
   day, take the sample standard deviation (`ddof=1`) over the last 63 return
   observations ending at `t_sig`, and annualize with `sqrt(252)`.
   Require at least 63 valid returns and a positive finite volatility. If
   volatility is unavailable, target weights are 0 (cash, fail-closed).
7. Exposure scale: `s = min(1.0, 0.10 / sigma)`. No leverage above 1.0 and no
   shorting. Target weight for each eligible ETF is `s / k`; the remaining
   `1 - s` is cash earning 0%.
8. Execute at the **open of the next common trading date** after `t_sig`
   (normally the first trading day of month `t+1`). Exit at the open of the
   first common trading date of month `t+2` (the next monthly rebalance).
9. Asset return: `adjusted_open_exit / adjusted_open_entry - 1`. Portfolio
   gross return is `sum(weight_i * asset_return_i)`.
10. Costs: **10 basis points one-way** on turnover, charged against
    end-of-month drifted weights
    `w_i * (1 + asset_return_i) / (1 + gross_return)` (or zero before the first
    evaluated month), then the book is reset to target. Cost stress doubles
    this to 20 bps one-way. Cash earns 0%; no taxes or separate commissions.
11. Warm-up: signal months before index `max(252, 199, 63) = 252` common bars
    are not evaluated. The first evaluated holding month is the first month
    whose entry date is on or after **2001-01-01** (signal at the last common
    date of December 2000, entry at the first common open of January 2001).
    The last evaluated month is the last complete holding period available
    in the data; an unfinished final month is not counted.

The implementation is `scripts/lab_country_trend.py` (`simulate` with
`mode="primary"`; `evaluate` fixes the gates and stress assumptions). Tests
are in `tests/test_lab_country_trend.py`.

The equal-weight benchmark holds all twelve country ETFs at `1/12` each,
fully invested and rebalanced monthly with the same 10 bps one-way cost over
the exact same months. It is diagnostic and gate 9/10 reference only.

## 4. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, period, signal, lookback,
skip, trend window, volatility window, target volatility, leverage cap, cost,
sub-period or gate may be changed after seeing holdout results. Additive
diagnostics (gross metrics, cost x2 stress, equal-weight benchmark, bootstrap
interval, sub-periods, yearly metrics, per-currency ETF contributions, cash
months) are reported, but only the pre-specified primary rule can satisfy the
gates.

Required gates (all must pass):

1. At least **180** monthly observations after the 2001 start.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12))
   >= **0.50**.
4. t-stat of the mean monthly net return >= **2.0**.
5. 95% circular block-bootstrap CI for mean monthly net return has lower bound
   **> 0** (block 6 months, 5,000 resamples, seed 42).
6. Max drawdown no worse than **-20%**.
7. Positive net CAGR in at least **2 of 3** sub-periods by entry date:
   2001-2008, 2009-2017, 2018-2026.
8. Cost-stress net CAGR > 0, where stress doubles the one-way cost to
   **20 bps**.
9. Sharpe exceeds the equal-weight monthly-rebalanced long basket of all
   twelve ETFs over the exact same months and same base 10 bps costs.
10. Max drawdown is no worse than the same equal-weight long basket over the
    exact same months.

## 5. Decision rule

- **All gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-26, pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`. It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the later forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** the hypothesis is rejected for this holdout. Record the
  negative result; do not re-tune on the holdout; do not promote; do not open
  a forward trial. The volatility-scaled country-ETF trend family is then
  closed for this research cycle.

## 6. Multiple-testing, overlap and limitations disclosure

This is the **sixth** pre-registered lab hypothesis in the December 2026
research programme, after five rejected tests. The 2001-2026 calendar period
partially overlaps earlier TSMOM and ETF holdouts in calendar time, and the
GFC/COVID/2022 regimes are shared market history. However, none of the twelve
country ETFs (EWA, EWC, EWG, EWH, EWI, EWJ, EWL, EWN, EWQ, EWP, EWS, EWU) was
used in any prior lab or official trial; prior ETF universes were US
asset-class ETFs, US sector SPDRs and gold/FX majors. The design is informed
by the risk-management literature and by the fact that earlier unmanaged
momentum rules breached drawdown gates; it was not selected by inspecting
these country-ETF returns. No country-ETF prices, returns, ranks, volatility
scales or strategy results were inspected before this document was committed
and pushed on `main`. Multiple testing still raises false-positive risk, so
the Sharpe, t-stat, bootstrap-CI, drawdown, cost-stress and benchmark gates
are required.

Limitations fixed in advance:

- Yahoo country-ETF adjusted closes/opens are indicative US-listed proxy data,
  not MT5 CFD bid/ask ticks; this is signal validation, not a broker-executable
  track record.
- The universe is twelve large developed-market single-country ETFs that
  survived since 1996; it excludes US, emerging and frontier markets and has
  inherent selection/survivorship considerations.
- The 10 bps one-way cost assumption may under- or overstate live execution
  costs (especially for smaller country ETFs); cost x2 and gate 8 test
  sensitivity. ETF expense ratios are embedded in NAV/adjusted prices.
- Volatility scaling uses trailing 63-day realized portfolio volatility; it
  responds with a lag and cannot prevent gap crashes. Cash earns 0%.
- A fixed 200-day SMA and 12-1 momentum are simple rules; no stop-loss,
  leverage above 1.0 or shorting is allowed.
- Six pre-registered hypotheses have now been tested; the probability that at
  least one passes by chance is non-trivial, so no live promotion follows from
  a holdout pass.

## 7. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL or the
  official trial registry.
- No change to `config.json`, funded size, or live permissions.
- No claim that this is a validated live edge; a forward trial is still
  required even if the holdout passes.
- No re-use of any spent holdout for parameter selection or re-tuning.
- No copying of third-party code; only standard public data and the existing
  project's non-frozen lab helpers are used.

## 8. Reproduction

```powershell
python -m pytest tests/test_lab_country_trend.py -q
python scripts/lab_country_trend.py coverage --out state/lab_country_trend/coverage.json
python scripts/lab_country_trend.py holdout --out state/lab_country_trend/holdout_2026-12-26.json
```

The holdout command must be run only after this document, the module and the
tests are committed and pushed to `main`. The results report records the panel
SHA-256, raw source hashes, pre-registration commit, metrics and gate outcomes.
