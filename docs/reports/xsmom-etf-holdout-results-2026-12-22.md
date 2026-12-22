# Cross-sectional ETF momentum - holdout results (2026-12-22)

**Verdict: FAILED pre-registered holdout. 1 of 10 gates failed, so the
hypothesis is rejected.** The rule passed 9 gates and beat the equal-weight
benchmark on Sharpe and drawdown, but max drawdown was **-23.9%** versus the
pre-registered **-20%** limit. Under the frozen decision rule, any failure
rejects the rule: no promotion, no forward trial, no re-tuning on this spent
sample. The cross-sectional momentum family is closed for this research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`xsmom-etf-preregistration-2026-12-22.md`](xsmom-etf-preregistration-2026-12-22.md)
  (SHA-256 `8ecb250bde1eb40a60a9d3627beef9c2ef9117e79f37a185089ea87156727550`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `943dec134f4d79e63a61a10d18cc6534ec8a2729`.
- Holdout evaluation completed once at `2026-12-22T14:52:04Z`.
- Rule evaluated exactly as frozen: nine asset-class ETFs; monthly 12-1
  cross-sectional momentum (252-bar lookback, 21-bar skip); long-only top three
  positive-momentum ETFs, equal weight; otherwise cash; next-open monthly
  rebalance; 5 bps one-way costs (10 bps in cost stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data was read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted close plus raw open/close, 2005-01-03
to 2017-12-29; common intersection **2,997 trading days**, 2006-02-06 to
2017-12-29. Panel SHA-256:
`6271446baf358c8ac8c3c3e968d3c47a63456aeb746e808e102a47d64dd42d1f`.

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

Evaluated months after warm-up: **129**, first signal 2007-02-28, last exit
2017-12-01. Machine-readable output:
[`xsmom-etf-holdout-2026-12-22.json`](xsmom-etf-holdout-2026-12-22.json).

## 3. Headline result

| Metric (monthly returns, 129 months) | Rule net | Cost x2 (10 bps) | Equal-weight buy & hold | SPY buy & hold | Gross |
|---|---:|---:|---:|---:|---:|
| Total net return | +127.44% | +121.64% | +82.52% | +137.30% | +133.39% |
| CAGR | +7.94% | +7.68% | +5.76% | +8.37% | +8.20% |
| Annualized volatility | 13.91% | 13.91% | 12.16% | 15.39% | 13.92% |
| Sharpe (mean month / SD x sqrt(12)) | **0.621** | 0.604 | 0.523 | 0.602 | 0.639 |
| t-stat of mean monthly net | **2.04** | 1.98 | 1.72 | 1.97 | 2.09 |
| Max drawdown | **-23.9%** | -24.0% | -36.4% | -51.3% | -23.8% |
| Winning months | 64.3% | 64.3% | 61.2% | 69.0% | 64.3% |
| Mean month (arithmetic) | +0.7204% | +0.7002% | +0.5301% | +0.7723% | +0.7407% |
| Best / worst month | +8.89% / -14.15% | +8.86% / -14.15% | +9.61% / -17.54% | +11.35% / -16.04% | +8.92% / -14.14% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month +0.7204%, CI **[+0.0916%, +1.3082%]** (annualized
[+1.10%, +16.88%]). Costs: average cost drag 0.0202%/month (about 40% one-way
turnover at 5 bps), gross weight 1.00, no cash months, average 2.94 active
assets.

The rule genuinely beat the equal-weight buy-and-hold portfolio on
risk-adjusted return (Sharpe 0.621 vs 0.523) and cut max drawdown sharply
(-23.9% vs -36.4%). It also beat SPY on Sharpe (0.621 vs 0.602) and drawdown,
though SPY had higher CAGR (8.37% vs 7.94%). The absolute drawdown gate was
still breached, and the t-statistic was only 2.04 (1.98 under cost x2).

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 100 | 129 | PASS |
| Positive net CAGR | > 0% | 7.94% | PASS |
| Sharpe | >= 0.50 | 0.621 | PASS |
| t-stat of mean month | >= 2.0 | 2.04 | PASS |
| Bootstrap 95% CI lower bound | > 0% | +0.0916% | PASS |
| Max drawdown | >= -20.0% | **-23.9%** | **FAIL** |
| Positive sub-periods | >= 2 of 3 | 3 | PASS |
| Cost x2 net CAGR | > 0% | 7.68% | PASS |
| Sharpe beats equal-weight buy & hold | > 0.523 | 0.621 | PASS |
| Max drawdown no worse than equal-weight buy & hold | >= -36.4% | -23.9% | PASS |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2007-2009 | 34 | +18.46% | +6.16% | 17.54% | 0.429 | -23.9% | 67.6% |
| 2010-2013 | 48 | +70.40% | +14.25% | 13.80% | 1.039 | -15.0% | 68.8% |
| 2014-2017 | 47 | +12.68% | +3.09% | 10.87% | 0.334 | -13.7% | 57.4% |

| Year | Months | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2007 (from Feb) | 10 | +14.20% | 1.309 | -6.1% |
| 2008 | 12 | -3.22% | -0.032 | -23.8% |
| 2009 | 12 | +7.19% | 0.519 | -5.5% |
| 2010 | 12 | +19.61% | 1.050 | -13.6% |
| 2011 | 12 | +3.75% | 0.292 | -15.0% |
| 2012 | 12 | +9.92% | 1.292 | -3.9% |
| 2013 | 12 | +24.92% | 2.694 | -2.2% |
| 2014 | 12 | +9.57% | 0.831 | -6.0% |
| 2015 | 12 | -5.36% | -0.395 | -10.8% |
| 2016 | 12 | -3.90% | -0.249 | -13.7% |
| 2017 | 11 | +13.06% | 3.027 | -0.6% |

All three sub-periods were positive. The maximum drawdown occurred during the
2008 crisis, and the strategy also had negative years in 2015 and 2016. The
2014-2017 Sharpe of 0.334 shows the edge was not stable across all regimes.

## 6. Per-symbol gross contribution (diagnostic only)

| ETF | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| SPY | 0.127 | +1.31% | 0.63 |
| IWM | 0.119 | +0.66% | 0.20 |
| EFA | 0.101 | +1.23% | 0.61 |
| EEM | 0.098 | +1.65% | 0.45 |
| TLT | 0.124 | +0.82% | 0.19 |
| IEF | 0.090 | +0.53% | 0.34 |
| GLD | 0.124 | +1.48% | 0.30 |
| DBC | 0.059 | -1.18% | -0.26 |
| VNQ | 0.158 | +2.38% | 0.57 |

DBC (commodities) was a net negative contributor; VNQ and EEM were the largest
positive contributors. These are post-hoc diagnostics and are not used to
propose a modified rule.

## 7. Development and selection disclosure

This was the **second** pre-registered hypothesis of the 2026-12-22 research
cycle. The first - daily 63-bar absolute time-series momentum on XAUUSD, EURUSD,
GBPUSD and USDJPY - failed its 2005-2017 holdout (Sharpe 0.347, bootstrap CI
low -0.0316%/week, max DD -20.3%; 3 of 8 gates failed). That hypothesis was
closed.

For this test, the universe and parameters were chosen a priori for asset-class
diversification and canonical 12-1 cross-sectional momentum; no ETF-level
holdout returns or ranks were inspected before the pre-registration commit. The
2006-2017 period overlaps the prior TSMOM holdout, but the assets and mechanism
differ. GLD is correlated with the prior gold proxy; this overlap is
disclosed. Only coverage metadata was inspected before pre-registration.

## 8. Limitations

- The ETFs are US-listed proxies, not MT5-tradable CFDs. Adjusted prices embed
  fund expenses and distributions; 5 bps one-way costs are an assumption, not
  a broker execution record. The result is signal validation, not a live track
  record.
- The nine-ETF universe is a hand-picked set of surviving liquid funds. Asset
  classes and funds with shorter/delisted histories are excluded, which may
  flatter results.
- Monthly close-to-next-open execution at month boundaries is idealized; no
  taxes, financing, or market-impact model is included. The 2008 drawdown
  shows the rule can be long through a crisis if some assets still have
  positive trailing momentum.
- Only 129 monthly observations are available; the t-stat is 2.04 and cost-x2
  t-stat is 1.98. The bootstrap interval is wide and the result is fragile to
  sampling noise.
- Two hypotheses were tested in this cycle. Even with pre-registration, this is
  not a clean single-test p-value.
- The 2008 max drawdown failure is a genuine regime risk, not a data glitch.
  No volatility overlay, stop-loss, faster rebalance, universe change or filter
  is tested here because that would be post-hoc re-tuning on a spent sample.

## 9. Decision and consequences

Under the pre-registered decision rule, **any failed gate rejects the
hypothesis**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune lookback, skip, top-N, universe, costs or filters on the
   2006-2017 ETF holdout; it is now spent.
3. Do not open a forward trial for this rule. The cross-sectional momentum
   family is closed for this research cycle.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, frozen until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_xsmom.py -q
python scripts/lab_xsmom.py coverage --out state/lab_xsmom/coverage.json
python scripts/lab_xsmom.py holdout --out state/lab_xsmom/holdout_2026-12-22.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON files whose SHA-256 hashes are
listed above. Full test suite, secret audit and frozen digest checks are
reported with the results commit.
