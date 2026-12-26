# Volatility-scaled commodity breakout-retest - holdout results (2026-12-26)

**Verdict: FAILED pre-registered holdout. 2 of 6 gates failed, so the
hypothesis is rejected.** The rule passed 4 gates, beat the equal-weight
benchmark on Sharpe (0.137 vs -0.020) and drawdown (-28.6% vs -67.4%), and
stayed positive under cost x2, but net Sharpe was **0.137** versus the
pre-registered **0.50** minimum and max drawdown was **-28.6%** versus the
**-20%** limit. Under the frozen decision rule, any failure rejects the rule:
no promotion, no forward trial, no re-tuning on this spent sample. The
commodity breakout-retest family is closed for this research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`breakout-preregistration-2026-12-26.md`](breakout-preregistration-2026-12-26.md)
  (SHA-256 `52b179a86e4a77061c2b0cf5990a6941743d5dae22d969e2c5998b358a2188ed`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `a821a56e02bb6f065f34b8b1c36fe645a8901644`.
- Holdout evaluation completed once at `2026-12-26T12:35:54Z`.
- Rule evaluated exactly as frozen: twelve US-listed commodity ETFs/ETNs;
  weekly signal at the last common trading day of each ISO week; breakout
  setup when adjusted close > prior 100-day high and > 200-day SMA; entry
  after a retest of the breakout level within 10 trading days (weekly low <=
  level + 0.25 ATR20, close > level and > 200-day SMA); exit on close below
  the prior 50-day low or a trailing 3-ATR20 stop from the highest close since
  entry; equal weight across active positions scaled to a 10% annualized
  trailing 63-day volatility target, cap 100%, cash 0%; next-open weekly
  rebalance; 10 bps one-way costs (20 bps in cost stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data or official registry entry was
read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted open/high/low/close, fetched
2005-01-01 to 2026-12-27; common intersection **3,840 trading days**,
2011-09-19 to 2026-12-24. Panel SHA-256:
`bd0da86d9c25eb88e95ef8409615474da961fc5477941fec1bf8ab9301a4fcdd`.

| Ticker | Commodity exposure | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| DBA | Agriculture | 5,025 | 2007-01-05 | 2026-12-24 | `1685e6dbcfae9cf94ae3c0bd43c35f9edd6b56fc21a2b59dfb9abea1dbb70d62` |
| DBB | Base metals | 5,025 | 2007-01-05 | 2026-12-24 | `21485f62262a5f108ed33172060297732ec405e8a1cad646a0c933ebd736d92d` |
| DBE | Energy | 5,025 | 2007-01-05 | 2026-12-24 | `ddfb329c8990e47263fcadfd0310a3761e1b2dd5ee477d5aa3ceb1c494280b54` |
| DBP | Precious metals | 5,025 | 2007-01-05 | 2026-12-24 | `95ef6a14f480f4da686b676e0987ad9656f76870f47d2d0462aaf2ba06a6a862` |
| DJP | Broad commodity ETN | 5,070 | 2006-10-30 | 2026-12-24 | `37970380164b5d023367f01d55560a492deef0e7c6f00160552a7ec4058627e8` |
| GSG | Broad commodity trust | 5,140 | 2006-07-21 | 2026-12-24 | `fc2f60be9652e2c6325c2a8c6f6408e074929e2453b49a558a94ee5510371a5e` |
| USO | Oil | 5,211 | 2006-04-10 | 2026-12-24 | `44c66584ea63a455d89c0f603e6e98e222db330f817b64ed2bc2233a983b288f` |
| UNG | Natural gas | 4,955 | 2007-04-18 | 2026-12-24 | `8049e51ab91d6aa987e47b2f5218bfef6175a8760a691be7f163c10a63ed9f8d` |
| CORN | Corn | 4,163 | 2010-06-09 | 2026-12-24 | `07be311956c693fb96ec70aa691c491a38f92a1acd7984fc90b3099b6f380f17` |
| WEAT | Wheat | 3,840 | 2011-09-19 | 2026-12-24 | `7da5cf2311928d6a36e17f58dad358311c39326a2086412624fe419a4736b843` |
| SOYB | Soybeans | 3,840 | 2011-09-19 | 2026-12-24 | `3a9587bd890c65c2b8a7dada2c18ed5a9cd264ed8de8d65163fdab6d5fc488b6` |
| CANE | Sugar | 3,840 | 2011-09-19 | 2026-12-24 | `dc1b99db72a565adaa6f5aca67260fd1fcfec78511ff00ed2d5a3bf2d875d772` |

Evaluated weeks after warm-up: **754**, first signal 2012-07-06, last exit
2026-12-21. Machine-readable output:
[`breakout-holdout-2026-12-26.json`](breakout-holdout-2026-12-26.json)
(SHA-256 `9844db04b44b9561eae83fee2272669067726ebf22ccf19fcdfa6e8f56b05dd4`).

## 3. Headline result

| Metric (weekly returns, 754 weeks) | Rule net | Cost x2 (20 bps) | Equal-weight benchmark | Gross |
|---|---:|---:|---:|---:|
| Total return | +11.36% | +4.33% | -17.30% | +18.86% |
| CAGR | +0.74% | +0.29% | -1.30% | +1.20% |
| Annualized volatility | 7.43% | 7.44% | 14.31% | 7.43% |
| Sharpe (mean week / SD x sqrt(52)) | **0.137** | 0.076 | -0.020 | 0.197 |
| t-stat of mean weekly net | **0.52** | 0.29 | -0.08 | 0.75 |
| Max drawdown | **-28.6%** | -29.9% | -67.4% | -27.3% |
| Winning weeks | 21.6% | 21.6% | 50.7% | 22.4% |
| Mean week (arithmetic) | +0.0196% | +0.0109% | -0.0056% | +0.0282% |
| Best / worst week | +6.72% / -4.23% | +6.72% / -4.23% | +12.64% / -8.00% | +6.72% / -4.23% |

95% circular block-bootstrap on weekly net returns (block 8, 5,000 resamples,
seed 42): mean week +0.0196%, CI **[-0.0586%, +0.1007%]** (annualized
[-3.00%, +5.37%]). Costs: average cost drag 0.0086%/week, average gross weight
0.247, average exposure scale 0.247, 428 cash weeks out of 754, average 0.87
active instruments, 74 entries and 74 exits.

The rule beat the equal-weight benchmark on Sharpe (0.137 vs -0.020) and cut
drawdown sharply (-28.6% vs -67.4%), and it stayed positive under cost x2
(CAGR +0.29%). But absolute performance was weak: net CAGR was only +0.74%,
t-stat 0.52, the bootstrap interval includes zero, and both the Sharpe and
max-drawdown gates failed. The retest filter and ATR stop kept the book in
cash for 428 of 754 weeks and averaged only 0.87 active instruments; the
2012-2016 commodity bear market produced a -5.92% CAGR and -26.0% drawdown in
the first sub-period. Later sub-periods improved but did not offset the weak
absolute risk-adjusted result.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum weeks | >= 500 | 754 | PASS |
| Positive net CAGR | > 0% | 0.74% | PASS |
| Sharpe | >= 0.50 | **0.137** | **FAIL** |
| Max drawdown | >= -20.0% | **-28.6%** | **FAIL** |
| Cost x2 net CAGR | > 0% | 0.29% | PASS |
| Sharpe beats equal-weight benchmark | > -0.020 | 0.137 | PASS |

`all_gates_passed: false` in the saved output. The four diagnostics that were
removed from the pass/fail rubric for this new test (t-stat, bootstrap CI,
positive sub-periods, benchmark drawdown) are still reported; the rule would
also have failed the t-stat >= 2 and bootstrap-CI-lower-bound > 0 diagnostics.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Weeks | Net total | Net CAGR | Vol | Sharpe | Max DD | Win weeks |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2012-2016 | 234 | -24.00% | -5.92% | 5.55% | -1.071 | -26.0% | 11.5% |
| 2017-2021 | 261 | +29.27% | +5.25% | 8.27% | 0.659 | -9.2% | 29.5% |
| 2022-2026 | 259 | +13.35% | +2.55% | 7.95% | 0.356 | -16.4% | 22.8% |

| Year | Weeks | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2012 | 26 | -3.13% | -1.872 | -3.5% |
| 2013 | 52 | -11.83% | -2.096 | -11.8% |
| 2014 | 52 | -3.54% | -0.649 | -7.4% |
| 2015 | 52 | 0.00% | 0.000 | 0.0% |
| 2016 | 52 | -7.75% | -0.923 | -9.9% |
| 2017 | 52 | +3.26% | 0.654 | -5.7% |
| 2018 | 53 | +4.82% | 0.480 | -9.2% |
| 2019 | 52 | +2.49% | 0.362 | -4.2% |
| 2020 | 52 | +7.10% | 0.916 | -5.0% |
| 2021 | 52 | +8.80% | 0.963 | -5.3% |
| 2022 | 52 | +9.19% | 1.046 | -3.3% |
| 2023 | 52 | +7.18% | 0.822 | -4.6% |
| 2024 | 53 | +1.29% | 0.195 | -8.1% |
| 2025 | 52 | -7.54% | -1.840 | -9.0% |
| 2026 | 50 | +3.43% | 0.438 | -7.6% |

Nine of fifteen calendar years were positive, one (2015) was flat and five
were negative. The strategy was in cash for much of the sample and had a
negative first sub-period; the positive 2017-2024 stretch was not enough to
meet the absolute gates.

## 6. Per-instrument gross contribution (diagnostic only)

| Ticker | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| DBA | 0.009 | +0.23% | 0.28 |
| DBB | 0.026 | +0.09% | 0.05 |
| DBE | 0.020 | -0.01% | -0.01 |
| DBP | 0.049 | -0.25% | -0.10 |
| DJP | 0.032 | +0.79% | 0.51 |
| GSG | 0.014 | +0.30% | 0.25 |
| USO | 0.030 | -0.51% | -0.25 |
| UNG | 0.010 | +0.74% | 0.26 |
| CORN | 0.003 | +0.05% | 0.07 |
| WEAT | 0.008 | -0.17% | -0.22 |
| SOYB | 0.010 | -0.13% | -0.13 |
| CANE | 0.035 | +0.33% | 0.11 |

DJP (broad commodity ETN), UNG (natural gas) and CANE (sugar) were the largest
positive gross contributors; USO, DBP, WEAT and SOYB were negative. Average
weights were small because the book was often in cash and scaled to a 10%
volatility target. These are post-hoc diagnostics and are not used to propose
a modified rule.

## 7. Selection and multiple-testing disclosure

This was the **seventh** pre-registered lab hypothesis in the December 2026
research programme, after six rejected tests:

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
6. Volatility-scaled developed-country ETF trend (2001-2026): failed 2 of 10
   gates (Sharpe and max drawdown).

The commodity universe, rule, period and six-gate rubric were fixed a priori;
no commodity returns, breakout signals, ATR stops, volatility scales or
strategy results were inspected before pre-registration was committed and
pushed. The 2012-2026 calendar period overlaps prior tests and shares macro
regimes, but the twelve tickers (DBA, DBB, DBE, DBP, DJP, GSG, USO, UNG, CORN,
WEAT, SOYB, CANE) were not used in any prior lab or official trial. The
simplified six-gate rubric was pre-registered for this new test only; no prior
lab's gates or results were changed. Seven hypotheses still raise the
cycle-level false-positive risk, and fewer gates make a pass easier; the rule
failed anyway.

## 8. Limitations

- Commodity ETFs/ETNs are US-listed proxies, not MT5-tradable CFDs. Adjusted
  prices embed fund expenses, distributions and roll/contango effects; DJP is
  an ETN with issuer credit risk. This is signal validation, not a live track
  record.
- The twelve instruments are long-lived surviving funds; the universe excludes
  other commodities and carries survivorship/selection considerations.
- The 10 bps one-way cost assumption may under- or overstate live execution
  costs; cost x2 tests sensitivity. Cash earns 0%; no taxes, financing or
  market impact are modeled.
- Weekly stops are evaluated at weekly closes, not intraweek; gap risk and
  intraweek stop slippage are not modeled.
- The retest filter and 10-day expiry kept exposure low (average gross weight
  0.247, 428 cash weeks, 74 entries over 754 weeks). This is a genuine feature
  of the frozen rule, not a data glitch; adding a different filter now would
  be post-hoc re-tuning on a spent sample.
- Seven hypotheses were tested in this cycle; the cycle-level false-positive
  risk is non-trivial. No live promotion follows from any result here.

## 9. Decision and consequences

Under the pre-registered decision rule, **any failed gate rejects the
hypothesis**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune universe, lookbacks, trend window, ATR window, retest window
   or tolerance, stop multiple, volatility window, target volatility, cost or
   gates on the 2012-2026 commodity holdout; it is now spent. The commodity
   breakout-retest family is closed for this research cycle.
3. Do not open a forward trial for this rule.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, locked until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.
6. The only additions on `main` for this study were non-frozen files:
   `scripts/lab_breakout.py`, `tests/test_lab_breakout.py`, the pre-registration
   and results reports, and the results JSON under `docs/reports/`.
7. Even with the simplified six-gate rubric, the strategy failed; removing
   further gates retroactively would not change the honest result and was not
   done.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_breakout.py -q
python scripts/lab_breakout.py coverage --out state/lab_breakout/coverage.json
python scripts/lab_breakout.py holdout --out state/lab_breakout/holdout_2026-12-26.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON files whose SHA-256 hashes are
listed above. Full test suite, secret audit and frozen digest checks are
reported with the results commit.
