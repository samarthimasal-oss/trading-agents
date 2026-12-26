# Volatility-scaled country-ETF trend - holdout results (2026-12-26)

**Verdict: FAILED pre-registered holdout. 2 of 10 gates failed, so the
hypothesis is rejected.** The rule passed 8 gates, beat the equal-weight
benchmark on Sharpe (0.457 vs 0.437) and cut drawdown sharply (-21.7% vs
-57.9%), and had positive returns in all three sub-periods. However, net
Sharpe was **0.457** versus the pre-registered **0.50** minimum and max
drawdown was **-21.7%** versus the **-20%** limit. Under the frozen decision
rule, any failure rejects the rule: no promotion, no forward trial, no
re-tuning on this spent sample. The country-ETF trend family is closed for
this research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`country-trend-preregistration-2026-12-26.md`](country-trend-preregistration-2026-12-26.md)
  (SHA-256 `00044c74f204883714e52d5c28fc5da535e093560240dca1d048d7a9cacc3a9c`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `2a08565db303df4baf7ba586480fe5f255a0012d`.
- Holdout evaluation completed once at `2026-12-26T12:15:01Z`.
- Rule evaluated exactly as frozen: twelve developed-country ETFs ex-US;
  monthly signal at the last common date of each month; 12-1 momentum > 0
  (252-bar lookback, 21-bar skip) **and** adjusted close above its 200-day
  SMA; eligible ETFs equal-weighted, with the whole book scaled by
  `min(1.0, 0.10 / trailing 63-day equal-weight portfolio volatility)`;
  no leverage above 100%; remainder in cash at 0%; next-open monthly rebalance;
  10 bps one-way costs (20 bps in cost stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data or official registry entry was
read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted close plus raw open/close, fetched
1995-01-01 to 2026-12-27; common intersection **7,744 trading days**,
1996-03-18 to 2026-12-24. Panel SHA-256:
`49c7ba336a5ab1ae1c5f05eda84f8b60cda63d837a08c3552c5ada720639241f`.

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

Evaluated months after warm-up: **311**, first signal 2000-12-29, last exit
2026-12-01. Machine-readable output:
[`country-trend-holdout-2026-12-26.json`](country-trend-holdout-2026-12-26.json)
(SHA-256 `8101d4727e4d883bc9bad72b69d49b348205919b4a97a1f0684572e3ca52a677`).

## 3. Headline result

| Metric (monthly returns, 311 months) | Rule net | Cost x2 (20 bps) | Equal-weight benchmark | Gross |
|---|---:|---:|---:|---:|
| Total return | +149.93% | +130.22% | +409.85% | +171.30% |
| CAGR | +3.60% | +3.27% | +6.49% | +3.93% |
| Annualized volatility | 8.55% | 8.56% | 18.29% | 8.55% |
| Sharpe (mean month / SD x sqrt(12)) | **0.457** | 0.419 | 0.437 | 0.494 |
| t-stat of mean monthly net | **2.32** | 2.13 | 2.23 | 2.51 |
| Max drawdown | **-21.7%** | -22.7% | -57.9% | -20.6% |
| Winning months | 46.6% | 46.3% | 59.5% | 46.9% |
| Mean month (arithmetic) | +0.3254% | +0.2990% | +0.6665% | +0.3518% |
| Best / worst month | +8.97% / -8.04% | +8.88% / -8.13% | +17.48% / -21.67% | +9.06% / -7.95% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month +0.3254%, CI **[+0.0191%, +0.6380%]** (annualized
[+0.23%, +7.93%]). Costs: average cost drag 0.0264%/month (about 26% one-way
turnover at 10 bps), average gross weight 0.547, average exposure scale 0.547,
74 cash months, average 6.39 active ETFs.

The rule modestly beat the equal-weight monthly-rebalanced basket on Sharpe
(0.457 vs 0.437) and greatly reduced drawdown (21.7% vs 57.9%) and volatility
(8.55% vs 18.29%), but earned much less raw return (CAGR 3.60% vs 6.49%) and
missed both absolute thresholds. Gross Sharpe was 0.494; costs and the cash
drag left net Sharpe just below 0.50. Under cost x2 the rule's Sharpe (0.419)
and max drawdown (-22.7%) also fail the absolute floors. The bootstrap interval
lower bound is only +0.0191%/month, barely above zero.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 180 | 311 | PASS |
| Positive net CAGR | > 0% | 3.60% | PASS |
| Sharpe | >= 0.50 | **0.457** | **FAIL** |
| t-stat of mean month | >= 2.0 | 2.32 | PASS |
| Bootstrap 95% CI lower bound | > 0% | +0.0191% | PASS |
| Max drawdown | >= -20.0% | **-21.7%** | **FAIL** |
| Positive sub-periods | >= 2 of 3 | 3 | PASS |
| Cost x2 net CAGR | > 0% | 3.27% | PASS |
| Sharpe beats equal-weight benchmark | > 0.437 | 0.457 | PASS |
| Max drawdown no worse than benchmark | >= -57.9% | -21.7% | PASS |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2001-2008 | 96 | +58.46% | +5.92% | 8.55% | 0.717 | -14.6% | 49.0% |
| 2009-2017 | 108 | +35.57% | +3.44% | 7.32% | 0.499 | -15.0% | 43.5% |
| 2018-2026 | 107 | +16.34% | +1.71% | 9.69% | 0.223 | -21.7% | 47.7% |

| Year | Months | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2001 | 12 | -7.65% | -1.292 | -8.5% |
| 2002 | 12 | -6.48% | -0.828 | -9.4% |
| 2003 | 12 | +19.89% | 2.489 | -0.1% |
| 2004 | 12 | +17.86% | 1.958 | -3.6% |
| 2005 | 12 | +11.48% | 1.195 | -4.1% |
| 2006 | 12 | +23.66% | 2.207 | -5.4% |
| 2007 | 12 | +8.36% | 1.031 | -3.5% |
| 2008 | 12 | -13.08% | -2.379 | -9.8% |
| 2009 | 12 | +5.51% | 1.526 | -0.3% |
| 2010 | 12 | +3.08% | 0.323 | -9.2% |
| 2011 | 12 | -5.36% | -0.705 | -9.7% |
| 2012 | 12 | +7.73% | 2.171 | -0.1% |
| 2013 | 12 | +9.39% | 1.073 | -3.8% |
| 2014 | 12 | -6.42% | -0.713 | -10.1% |
| 2015 | 12 | -3.39% | -0.379 | -8.2% |
| 2016 | 12 | -2.08% | -0.989 | -2.9% |
| 2017 | 12 | +26.26% | 4.626 | -0.2% |
| 2018 | 12 | -13.04% | -1.067 | -17.0% |
| 2019 | 12 | +6.19% | 0.637 | -5.8% |
| 2020 | 12 | +1.04% | 0.138 | -8.0% |
| 2021 | 12 | +6.91% | 0.778 | -4.9% |
| 2022 | 12 | -7.58% | -1.331 | -5.7% |
| 2023 | 12 | -3.21% | -0.358 | -7.4% |
| 2024 | 12 | +5.05% | 0.586 | -5.5% |
| 2025 | 12 | +26.53% | 3.541 | -0.4% |
| 2026 | 11 | -1.92% | -0.223 | -8.0% |

Fifteen of 26 calendar years were positive, but returns were concentrated
(2003-2007, 2017 and 2025) and the last sub-period had only 1.71% CAGR and a
-21.7% drawdown, showing no durable edge. The strategy also had negative years
in 2001-2002, 2008, 2011, 2014-2016, 2018, 2022, 2023 and 2026-to-date.

## 6. Per-ETF gross contribution (diagnostic only)

| ETF | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| EWA | 0.059 | +0.36% | 0.25 |
| EWC | 0.056 | +0.31% | 0.22 |
| EWG | 0.037 | +0.39% | 0.41 |
| EWH | 0.050 | +0.12% | 0.09 |
| EWI | 0.037 | +0.31% | 0.32 |
| EWJ | 0.046 | +0.39% | 0.32 |
| EWL | 0.051 | +0.20% | 0.17 |
| EWN | 0.046 | +0.75% | 0.51 |
| EWQ | 0.038 | +0.23% | 0.23 |
| EWP | 0.038 | +0.48% | 0.53 |
| EWS | 0.044 | +0.30% | 0.24 |
| EWU | 0.044 | +0.38% | 0.50 |

All twelve ETFs contributed positive gross return with roughly balanced
average weights, so the result was not driven by one country. These are
post-hoc diagnostics and are not used to propose a modified rule.

## 7. Selection and multiple-testing disclosure

This was the **sixth** pre-registered lab hypothesis in the December 2026
research programme, after five rejected tests:

1. Daily 63-bar time-series momentum on XAUUSD/EURUSD/GBPUSD/USDJPY
   (2005-2017): failed 3 of 8 gates.
2. Monthly 12-1 cross-sectional ETF momentum on nine asset-class ETFs
   (2006-2017): failed 1 of 10 gates (max drawdown).
3. Monthly low-volatility sector rotation on nine US sector SPDRs
   (2000-2017): failed 1 of 10 gates (max drawdown).
4. 200-day trend-filtered cross-sectional ETF momentum on nine asset-class
   ETFs (2018-2026): failed on the branch-side test cycle.
5. G10-ex-majors policy-rate FX carry on six currencies (2007-2026): failed
   8 of 10 gates after costs on the branch-side test cycle.

The country-ETF universe, rule, period and gates were fixed a priori; no
country-ETF prices, returns, ranks, volatility scales or strategy results were
inspected before pre-registration was committed and pushed. The 2001-2026
calendar period overlaps prior tests and shares equity-market crises, but the
twelve tickers (EWA, EWC, EWG, EWH, EWI, EWJ, EWL, EWN, EWQ, EWP, EWS, EWU)
were not used in any prior lab or official trial. Six hypotheses still raise
the cycle-level false-positive risk; that is why the strict Sharpe, t-stat,
bootstrap, drawdown, cost-stress and benchmark gates were required.

## 8. Limitations

- Country ETFs are US-listed total-return proxies, not MT5-tradable CFDs.
  Adjusted prices embed fund expenses and distributions; 10 bps one-way costs
  are an assumption, not a broker execution record. This is signal validation,
  not a live track record.
- The twelve ETFs are long-lived surviving funds selected ex-ante; the
  universe excludes the US, emerging and frontier markets and carries
  survivorship/selection considerations.
- The volatility estimate uses trailing 63-day realized volatility and
  responds with a lag; it cannot prevent gap crashes. Cash earns 0%; average
  exposure was 55% with 74 cash months.
- The 200-day SMA plus 12-1 momentum trend filter still carries long equity
  beta when invested; the rule reduced drawdown versus buy-and-hold but did
  not eliminate equity-market risk.
- The sample has 311 monthly observations; the bootstrap CI lower bound is
  only +0.0191%/month and the t-stat is 2.32, while net Sharpe and drawdown
  miss the frozen thresholds.
- Six hypotheses were tested in this cycle; the cycle-level false-positive
  risk is non-trivial. No live promotion follows from any result here.

## 9. Decision and consequences

Under the pre-registered decision rule, **any failed gate rejects the
hypothesis**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune universe, lookback, skip, trend window, volatility window,
   target volatility, cost or gates on the 2001-2026 country-ETF holdout; it is
   now spent. The country-ETF trend family is closed for this research cycle.
3. Do not open a forward trial for this rule.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, locked until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.
6. The only additions on `main` for this study were non-frozen files:
   `scripts/lab_country_trend.py`, `tests/test_lab_country_trend.py`, the
   pre-registration and results reports, and the results JSON under
   `docs/reports/`.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_country_trend.py -q
python scripts/lab_country_trend.py coverage --out state/lab_country_trend/coverage.json
python scripts/lab_country_trend.py holdout --out state/lab_country_trend/holdout_2026-12-26.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON files whose SHA-256 hashes are
listed above. Full test suite, secret audit and frozen digest checks are
reported with the results commit.
