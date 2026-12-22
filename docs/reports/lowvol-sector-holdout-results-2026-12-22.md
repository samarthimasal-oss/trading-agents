# Low-volatility sector rotation - holdout results (2026-12-22)

**Verdict: FAILED pre-registered holdout. 1 of 10 gates failed, so the
hypothesis is rejected.** The rule passed 9 gates, beat the equal-weight
benchmark on Sharpe and drawdown, and had positive returns in all three
sub-periods, but max drawdown was **-33.9%** versus the pre-registered
**-30%** limit. Under the frozen decision rule, any failure rejects the rule:
no promotion, no forward trial, no re-tuning on this spent sample. The
low-volatility sector family is closed for this research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`lowvol-sector-preregistration-2026-12-22.md`](lowvol-sector-preregistration-2026-12-22.md)
  (SHA-256 `03cc9cbde25181cdd8c4495e38487ea46e1e489f3760fb1cdbb70b98b5a95389`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `e07a549c180c2d4e07adc5ff21e9216eee6f1f03`.
- Holdout evaluation completed once at `2026-12-22T16:24:14Z`.
- Rule evaluated exactly as frozen: nine US sector SPDR ETFs; monthly signal
  ranking trailing 252-day realized volatility; long-only lowest-volatility
  three sectors, equal weight; no cash filter; next-open monthly rebalance;
  5 bps one-way costs (10 bps in cost stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data was read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted close plus raw open/close, 1999-01-04
to 2017-12-29; common intersection **4,780 trading days**, 1999-01-04 to
2017-12-29. Panel SHA-256:
`67981b02bd8c542541aa6313a4639e2d8285c238a4e5989664edb90a7028a83c`.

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

Evaluated months after volatility warm-up: **214**, first signal 2000-01-31,
last exit 2017-12-01. Machine-readable output:
[`lowvol-sector-holdout-2026-12-22.json`](lowvol-sector-holdout-2026-12-22.json).

## 3. Headline result

| Metric (monthly returns, 214 months) | Rule net | Cost x2 (10 bps) | Equal-weight buy & hold | Gross |
|---|---:|---:|---:|---:|
| Total net return | +269.94% | +264.36% | +264.13% | +275.60% |
| CAGR | +7.61% | +7.52% | +7.52% | +7.70% |
| Annualized volatility | 11.41% | 11.41% | 14.47% | 11.42% |
| Sharpe (mean month / SD x sqrt(12)) | **0.702** | 0.695 | 0.575 | 0.709 |
| t-stat of mean monthly net | **2.97** | 2.93 | 2.43 | 3.00 |
| Max drawdown | **-33.9%** | -34.0% | -49.3% | -33.7% |
| Winning months | 64.5% | 64.5% | 64.0% | 64.5% |
| Mean month (arithmetic) | +0.6677% | +0.6605% | +0.6938% | +0.6749% |
| Best / worst month | +10.09% / -11.24% | +10.05% / -11.24% | +12.43% / -16.62% | +10.12% / -11.24% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month +0.6677%, CI **[+0.1796%, +1.1071%]** (annualized
[+2.18%, +14.12%]). Costs: average cost drag 0.0072%/month (about 14% one-way
turnover at 5 bps), gross weight 1.00, no cash months, exactly 3 active sectors
each month.

The rule had almost the same raw CAGR as equal-weight buy-and-hold (7.61% vs
7.52%) but lower volatility (11.41% vs 14.47%), higher Sharpe (0.702 vs 0.575),
and a much smaller drawdown (-33.9% vs -49.3%). It still failed the absolute
drawdown gate. The drawdown occurred in the 2000-2002 equity bear market and
again around 2008; defensive sectors did not avoid those losses.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 180 | 214 | PASS |
| Positive net CAGR | > 0% | 7.61% | PASS |
| Sharpe | >= 0.50 | 0.702 | PASS |
| t-stat of mean month | >= 2.0 | 2.97 | PASS |
| Bootstrap 95% CI lower bound | > 0% | +0.1796% | PASS |
| Max drawdown | >= -30.0% | **-33.9%** | **FAIL** |
| Positive sub-periods | >= 2 of 3 | 3 | PASS |
| Cost x2 net CAGR | > 0% | 7.52% | PASS |
| Sharpe beats equal-weight buy & hold | > 0.575 | 0.702 | PASS |
| Max drawdown no worse than equal-weight buy & hold | >= -49.3% | -33.9% | PASS |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2000-2005 | 71 | +19.63% | +3.08% | 12.19% | 0.309 | -33.9% | 59.2% |
| 2006-2011 | 72 | +41.67% | +5.98% | 12.08% | 0.543 | -33.2% | 62.5% |
| 2012-2017 | 71 | +118.27% | +14.10% | 9.76% | 1.408 | -8.4% | 71.8% |

| Year | Months | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2000 (from Jan) | 11 | +13.15% | 0.903 | -2.8% |
| 2001 | 12 | -14.47% | -1.338 | -12.4% |
| 2002 | 12 | -18.37% | -1.206 | -24.4% |
| 2003 | 12 | +22.26% | 1.910 | -2.2% |
| 2004 | 12 | +14.35% | 1.739 | -3.2% |
| 2005 | 12 | +8.31% | 1.685 | -2.3% |
| 2006 | 12 | +11.48% | 2.656 | -1.7% |
| 2007 | 12 | +10.72% | 1.148 | -5.5% |
| 2008 | 12 | -20.12% | -1.273 | -21.5% |
| 2009 | 12 | +15.62% | 0.989 | -9.9% |
| 2010 | 12 | +7.30% | 0.630 | -8.4% |
| 2011 | 12 | +15.81% | 1.754 | -6.0% |
| 2012 | 12 | +10.52% | 1.344 | -2.3% |
| 2013 | 12 | +25.39% | 2.134 | -4.2% |
| 2014 | 12 | +15.38% | 1.914 | -3.2% |
| 2015 | 12 | +2.88% | 0.256 | -8.4% |
| 2016 | 12 | +13.78% | 1.523 | -2.7% |
| 2017 | 11 | +16.62% | 2.583 | -2.1% |

Fifteen of eighteen calendar years were positive, but the strategy was fully
invested in 2001-2002 and 2008 and took large losses in those periods. The
low-volatility ranking did not act as a crisis filter.

## 6. Per-symbol gross contribution (diagnostic only)

| ETF | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| XLB | 0.008 | -0.24% | -0.25 |
| XLE | 0.019 | +0.70% | 0.43 |
| XLF | 0.037 | +0.23% | 0.17 |
| XLI | 0.101 | +1.40% | 0.47 |
| XLK | 0.040 | +0.72% | 0.48 |
| XLP | 0.321 | +2.10% | 0.55 |
| XLU | 0.217 | +1.13% | 0.28 |
| XLV | 0.220 | +1.63% | 0.43 |
| XLY | 0.037 | +0.42% | 0.30 |

The book concentrated in the defensive sectors XLP (Consumer Staples), XLV
(Health Care) and XLU (Utilities), which averaged about 76% combined weight.
XLB (Materials) was the only negative gross contributor. These are post-hoc
diagnostics and are not used to propose a modified rule.

## 7. Selection and multiple-testing disclosure

This was the **third** pre-registered hypothesis of the 2026-12-22 research
cycle. The first two were momentum tests:

1. Daily 63-bar time-series momentum on XAUUSD/EURUSD/GBPUSD/USDJPY: failed
   3 of 8 gates on the 2005-2017 holdout (Sharpe 0.347, bootstrap CI low
   -0.0316%/week, max DD -20.3%).
2. Monthly 12-1 cross-sectional ETF momentum: failed 1 of 10 gates on the
   2006-2017 holdout (max DD -23.9% vs -20% limit, despite 9 gates passing).

An FX-carry hypothesis was attempted next, but FRED data requests timed out
and DNS failed repeatedly for both FX and interest-rate series. No carry data
was obtained or evaluated, and no carry result exists.

The low-volatility universe and parameters were chosen a priori; no sector ETF
prices, returns or volatility ranks were inspected before pre-registration.
The 1999-2017 period overlaps the prior ETF holdout (2006-2017), but the sector
SPDRs were not used earlier. Three tests still increase the risk of a
false-positive; the t-stat, Sharpe and bootstrap gates were required for that
reason.

## 8. Limitations

- The sector ETFs are US-listed proxies, not MT5-tradable CFDs. Adjusted prices
  embed fund expenses and distributions; 5 bps one-way costs are an assumption,
  not a broker execution record. This is signal validation, not a live track
  record.
- The nine sector SPDRs are long-lived surviving funds. Sector classification
  and fund selection are not exhaustive and could introduce survivorship or
  selection bias.
- The strategy is always fully invested after warm-up; it has no cash or trend
  filter. The 2000-2002 and 2008 drawdowns are genuine equity-market risk, not
  a data glitch. Adding a filter now would be post-hoc re-tuning on a spent
  sample.
- The sample has 214 monthly observations; the t-stat is 2.97 and the
  bootstrap interval is positive but still wide.
- Three hypotheses were tested in this cycle; even with pre-registration, the
  cycle-level false-positive risk is higher than a single test.
- Monthly close-to-next-open execution at month boundaries is idealized; no
  taxes, financing, market impact or shorting costs are modeled.

## 9. Decision and consequences

Under the pre-registered decision rule, **any failed gate rejects the
hypothesis**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune volatility window, top-N, universe, costs or filters on the
   1999-2017 sector holdout; it is now spent.
3. Do not open a forward trial for this rule. The low-volatility sector family
   is closed for this research cycle.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, frozen until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_lowvol.py -q
python scripts/lab_lowvol.py coverage --out state/lab_lowvol/coverage.json
python scripts/lab_lowvol.py holdout --out state/lab_lowvol/holdout_2026-12-22.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON files whose SHA-256 hashes are
listed above. Full test suite, secret audit and frozen digest checks are
reported with the results commit.
