# Multi-asset long-short volatility-scaled trend - holdout results (2026-12-26)

**Verdict: FAILED pre-registered holdout. 4 of 6 gates failed, so the
hypothesis is rejected.** The rule passed the minimum-observation gate (215
months vs 180) and had positive net CAGR (+0.97%), but net Sharpe was
**0.199** versus the pre-registered **0.50** minimum, max drawdown was
**-22.5%** versus the **-20%** limit, cost-stress net CAGR was **-0.05%**
(negative), and Sharpe was far below the equal-weight benchmark's **0.782**.
Under the frozen decision rule, any failure rejects the rule: no promotion, no
forward trial, no re-tuning on this spent sample. The multi-asset long-short
trend family is closed for this research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`multitrend-preregistration-2026-12-26.md`](multitrend-preregistration-2026-12-26.md)
  (SHA-256 `52d07d5f0124ba2d598c7c49b5008aae1ae9467d4b18456396fbbedff790310a`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `f6507f201b8f00d8c3911944b88142c8d97f80b2`.
- Holdout evaluation completed once at `2026-12-26T12:56:30Z`.
- Rule evaluated exactly as frozen: 25 US-listed ETFs; monthly signal at the
  last common trading day of each calendar month; trend score is the average
  of the signs of the 21-, 63- and 252-trading-day total returns; eligible
  assets are weighted by `trend_score / trailing 63-day annualized volatility`,
  normalized to one unit of gross risk, then scaled by
  `min(1.0, 10% / ex-ante portfolio volatility)`; long positive scores, short
  negative scores, zero scores get zero weight; gross exposure capped at 100%;
  next-open monthly rebalance; 10 bps one-way turnover cost and 50 bps annual
  short-borrow cost (doubled to 20 bps and 100 bps in cost stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data or official registry entry was
read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted open/close, fetched 1990-01-01 to
2026-12-27; common intersection **4,784 trading days**, 2007-12-19 to
2026-12-24. Panel SHA-256:
`7f7ce7076ae046ea309b429014b944b87788264b40276430c29f2640439d9af4`.

| Ticker | Exposure | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| LQD | US investment-grade corporate bonds | 6,142 | 2002-07-30 | 2026-12-24 | `d35f9338f139fcaa504f730901ebb71e229b39a04b86ac5e94b73223a192b096` |
| HYG | US high-yield corporate bonds | 4,960 | 2007-04-11 | 2026-12-24 | `bcba11ab34421d1f88a0d6389eef675a6c1d96827742b00efbb39738c3177956` |
| EMB | USD emerging-market sovereign bonds | 4,784 | 2007-12-19 | 2026-12-24 | `d56eaf3190a1b0da68b53b20a8d1776377695c57de6f547c9089b88b067affc1` |
| TIP | US TIPS | 5,800 | 2003-12-05 | 2026-12-24 | `d1fc326d6a9801e498a6290da8329bfbdedefb7d757cfb581f118347bb9a1372` |
| MUB | US municipal bonds | 4,855 | 2007-09-10 | 2026-12-24 | `bb87aee458c8392bb40a5515d9a8637db32ac30ecad4fc05a863349bb2a1364c` |
| MBB | US agency mortgage-backed securities | 4,977 | 2007-03-16 | 2026-12-24 | `83b24acfe71e255244cb25682bc6bb600273ab4fef8cdcfab4a5478a8e6a5aaa` |
| RWX | International real estate | 5,035 | 2006-12-19 | 2026-12-24 | `4e7667457c8c784da2c32090235f85aa29ca5bf076575920e5b732682ab0ead8` |
| IGF | Global infrastructure | 4,789 | 2007-12-12 | 2026-12-24 | `e314b2f77b41b702caee273f413f31ca026d686fc86c512af7f1109d1d0bf562` |
| GII | Global infrastructure | 5,008 | 2007-01-31 | 2026-12-24 | `731e75e0d7a54fefd8b523c829233d9526c611b27b74d9edd5ef6347f4792a87` |
| XBI | Biotech | 5,255 | 2006-02-06 | 2026-12-24 | `8b4f4bc49ad766f5df62a69ddc8b3ab13b0d67f6ac0ee672e71d7826f030985b` |
| XOP | Oil & gas exploration/production | 5,160 | 2006-06-22 | 2026-12-24 | `b5d37c70bdbd4a8ef0df6da9bc4a675c9a1a219f26f87bdaaf8715e14b38314b` |
| KRE | Regional banks | 5,160 | 2006-06-22 | 2026-12-24 | `88fc77892af63567828349b8cc3914bc0db5d7ac0014a9981e6a30c09b08f1b6` |
| ITB | Homebuilders | 5,193 | 2006-05-05 | 2026-12-24 | `8b86af919a13ec8ecbbe646e0661a7b35190498e83c6ff83ae9850d1172e4753` |
| SMH | Semiconductors | 6,680 | 2000-06-05 | 2026-12-24 | `872a95e523a86b8df0c98c461adc48c54b1e6068bb29e140812437a8d242c4b2` |
| XME | Metals & mining | 5,160 | 2006-06-22 | 2026-12-24 | `dae527cec015d702fb3839b7d7da5820112e81b5f654abd476df74a6e78341ff` |
| XRT | Retail | 5,160 | 2006-06-22 | 2026-12-24 | `1a28befbe095f7997ad0b4bf185be85f07cf177139c58294b20446c45f63d71b` |
| IYT | Transportation | 5,782 | 2004-01-02 | 2026-12-24 | `adf53d29ecbc94d3c444dbba7cf64cfd6af7ad3d6a406c93371b94685e92a637` |
| ITA | Aerospace & defense | 5,193 | 2006-05-05 | 2026-12-24 | `93bdd670b87c18cc167bf0f16e755c1078d46b03d19591b0995be926077bd131` |
| XPH | Pharmaceuticals | 5,160 | 2006-06-22 | 2026-12-24 | `4e64530001d1de314286b2767ba653107df6b368467354ccdee8bcceaa83b157` |
| QQQ | Nasdaq-100 | 6,993 | 1999-03-10 | 2026-12-24 | `dc8ddf33e8a03a1bc479efed79cae03e29addfcefaadc371e5f1b89c0c3d6f1d` |
| IWF | US large-cap growth | 6,685 | 2000-05-26 | 2026-12-24 | `def59aa6752e37a064408f6b28ef23b6b097020a10708eca6531dab0403bba14` |
| IWD | US large-cap value | 6,685 | 2000-05-26 | 2026-12-24 | `c4d51e837360600e1db08e4d5bf082b7abce5c8813af5178026b0b9c8aad731c` |
| IJR | US small-cap | 6,685 | 2000-05-26 | 2026-12-24 | `e9658aab5dbe5d7ff1751b15b22dc436668a519bd568b649fef49629e2e95e99` |
| VEA | Developed ex-US large-cap | 4,886 | 2007-07-26 | 2026-12-24 | `bb3cd637a9176653b7120fefff3f7f3df9759fa2999dffccea5eb6a2913976f8` |
| VWO | Emerging markets | 5,484 | 2005-03-10 | 2026-12-24 | `c85a87191e771c22c391b97b0d1a2c1fee630f765f4e60b0784e3076e327100f` |

Evaluated months after warm-up: **215**, first signal 2008-12-31, last exit
2026-12-01. Machine-readable output:
[`multitrend-holdout-2026-12-26.json`](multitrend-holdout-2026-12-26.json)
(SHA-256 `b26737329a36a16d8340d08e3b6a6ed77988d1511457a1df02d3049cf404aa52`).

## 3. Headline result

| Metric (monthly returns, 215 months) | Rule net | Cost x2 (20 bps + 100 bps borrow) | Equal-weight benchmark | Gross |
|---|---:|---:|---:|---:|
| Total return | +18.92% | -0.85% | +518.87% | +42.60% |
| CAGR | +0.97% | -0.05% | +10.71% | +2.00% |
| Annualized volatility | 5.66% | 5.68% | 14.40% | 5.65% |
| Sharpe (mean month / SD x sqrt(12)) | **0.199** | 0.020 | **0.782** | 0.379 |
| t-stat of mean monthly net | **0.84** | 0.09 | 3.31 | 1.60 |
| Max drawdown | **-22.5%** | -27.6% | -26.8% | -20.3% |
| Winning months | 60.5% | 57.7% | 65.6% | 61.9% |
| Mean month (arithmetic) | +0.0940% | +0.0095% | +0.9385% | +0.1785% |
| Best / worst month | +4.08% / -6.96% | +3.95% / -7.04% | +14.38% / -20.14% | +4.20% / -6.88% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month +0.0940%, CI **[-0.1211%, +0.2955%]** (annualized
[-1.44%, +3.60%]). Costs: average cost drag 0.0845%/month (turnover 0.0752%,
borrow 0.0093%), average gross weight 0.978, average long weight 0.754,
average short weight 0.224, average net weight 0.530, 0 cash months, average
24.99 active instruments, average 17.30 longs and 7.69 shorts, average scale
0.978, average holding period 20.95 trading days.

The rule was positive after base costs (+0.97% CAGR) but weak in absolute
terms: t-stat 0.84, bootstrap interval includes zero, and gross Sharpe (0.379)
was already below the 0.50 gate before costs. Costs and short borrow reduced
Sharpe from 0.379 to 0.199 and pushed cost-stress CAGR slightly negative
(-0.05%). The equal-weight long-only benchmark returned +10.71% CAGR with
Sharpe 0.782 over the same months; the long-short book's average net weight
was only 0.530 and it did not keep pace with the equity/credit recovery. The
2009-2014 sub-period was strong (Sharpe 0.916, max drawdown -3.8%), but
2015-2020 was flat and 2021-2026 was negative.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 180 | 215 | PASS |
| Positive net CAGR | > 0% | 0.97% | PASS |
| Sharpe | >= 0.50 | **0.199** | **FAIL** |
| Max drawdown | >= -20.0% | **-22.5%** | **FAIL** |
| Cost x2 net CAGR | > 0% | **-0.05%** | **FAIL** |
| Sharpe beats equal-weight benchmark | > 0.782 | **0.199** | **FAIL** |

`all_gates_passed: false` in the saved output. The four diagnostics that were
removed from the pass/fail rubric for this new test (t-stat, bootstrap CI,
positive sub-periods, benchmark drawdown) are still reported; the rule would
also have failed the t-stat >= 2 and bootstrap-CI-lower-bound > 0 diagnostics,
and only one of three sub-periods was positive. Its max drawdown (-22.5%) was
slightly better than the benchmark's (-26.8%), but that was not a gate.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2009-2014 | 72 | +30.45% | +4.53% | 4.98% | 0.916 | -3.8% | 68.1% |
| 2015-2020 | 72 | -0.25% | -0.04% | 4.81% | 0.015 | -11.3% | 58.3% |
| 2021-2026 | 71 | -8.61% | -1.51% | 6.92% | -0.186 | -21.6% | 54.9% |

| Year | Months | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2009 | 12 | +5.02% | 1.018 | -3.5% |
| 2010 | 12 | +4.55% | 0.695 | -3.3% |
| 2011 | 12 | +8.00% | 1.590 | -2.9% |
| 2012 | 12 | +3.92% | 0.922 | -3.4% |
| 2013 | 12 | +5.81% | 1.154 | -2.8% |
| 2014 | 12 | +0.04% | 0.030 | -3.8% |
| 2015 | 12 | -0.83% | -0.292 | -1.9% |
| 2016 | 12 | -1.12% | -0.453 | -2.3% |
| 2017 | 12 | +9.73% | 3.424 | -0.5% |
| 2018 | 12 | -4.84% | -1.266 | -6.4% |
| 2019 | 12 | -2.28% | -0.295 | -2.5% |
| 2020 | 12 | -0.31% | -0.010 | -4.5% |
| 2021 | 12 | +2.34% | 0.627 | -2.9% |
| 2022 | 12 | -4.29% | -0.421 | -9.0% |
| 2023 | 12 | -10.79% | -1.139 | -10.6% |
| 2024 | 12 | +0.29% | 0.074 | -4.2% |
| 2025 | 12 | +9.21% | 2.436 | -0.1% |
| 2026 | 11 | -4.51% | -0.818 | -7.3% |

Ten of eighteen calendar years were positive (2014 was essentially flat at
+0.04%) and eight were negative. The strong 2009-2014 stretch did not persist:
the book was flat in 2015-2020 and lost money in 2021-2026, including a
-10.79% year in 2023 and a -4.51% partial year in 2026.

## 6. Per-instrument gross contribution (diagnostic only)

| Ticker | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| LQD | 0.034 | +0.20% | 0.37 |
| HYG | 0.050 | +0.13% | 0.26 |
| EMB | 0.030 | +0.03% | 0.05 |
| TIP | 0.038 | +0.14% | 0.32 |
| MUB | 0.074 | +0.23% | 0.31 |
| MBB | 0.096 | +0.26% | 0.51 |
| RWX | 0.007 | -0.07% | -0.13 |
| IGF | 0.014 | -0.09% | -0.21 |
| GII | 0.014 | -0.07% | -0.15 |
| XBI | 0.006 | +0.06% | 0.14 |
| XOP | 0.003 | -0.01% | -0.02 |
| KRE | 0.007 | +0.08% | 0.16 |
| ITB | 0.006 | -0.06% | -0.14 |
| SMH | 0.011 | +0.19% | 0.46 |
| XME | 0.002 | +0.10% | 0.20 |
| XRT | 0.008 | 0.00% | 0.00 |
| IYT | 0.010 | +0.06% | 0.13 |
| ITA | 0.016 | +0.21% | 0.42 |
| XPH | 0.009 | +0.09% | 0.20 |
| QQQ | 0.020 | +0.29% | 0.64 |
| IWF | 0.022 | +0.31% | 0.66 |
| IWD | 0.021 | +0.03% | 0.07 |
| IJR | 0.012 | -0.07% | -0.16 |
| VEA | 0.012 | +0.03% | 0.08 |
| VWO | 0.007 | +0.07% | 0.19 |

IWF, QQQ, MBB, MUB, ITA, LQD and SMH were the largest positive gross
contributors; IGF, RWX, GII, IJR, ITB and XOP were negative. Average weights
were largest in the lower-volatility bond funds (MBB 0.096, MUB 0.074, HYG
0.050, TIP 0.038, LQD 0.034, EMB 0.030) because inverse-volatility sizing
allocated more risk to them. These are post-hoc diagnostics and are not used
to propose a modified rule.

## 7. Interpretation and decision

The pre-registered hypothesis is rejected. The rule passed only the
minimum-observation and positive-CAGR gates; it failed Sharpe, max drawdown,
cost-stress positivity and benchmark-Sharpe gates. The result is consistent
with the earlier labs: a plausible, literature-motivated trend rule on a fresh
ETF universe did not deliver adequate risk-adjusted returns after realistic
costs and borrow assumptions, and its early-sample strength did not persist.

Under the frozen decision rule:

- No promotion.
- No forward trial.
- No re-tuning on this spent 2009-2026 sample.
- The multi-asset long-short trend family is closed for this research cycle.

The standing programme verdict is unchanged: **no validated positive edge**;
0 official passed trials, 5 failed after costs, 1 sealed pending (`trial1`,
locked until `2027-01-27 23:59:00` UTC); signal-information verdict **NO
INFORMATION**; funded account remains **No**; live trading remains disabled.

## 8. Verification

- Targeted lab tests: `python -m pytest tests/test_lab_multitrend.py -o addopts="" -q` -> 10 passed.
- Full test suite: `python -m pytest -o addopts="" -q` -> 783 passed.
- Secret audit: `python scripts/audit_secrets.py` -> 0 credential-pattern hits in git history and logs, 0 tracked sensitive files.
- Pending-trial guard: `python -c "from scripts.legacy_london_tp4 import check_source_digest; check_source_digest()"` -> passed.
- Frozen/config/trial diff since `c4876b3` for `agents/`, `core/`, `execution/`, `market/`, `research/`, `strategies/`, `main.py`, `runner.py`, `config.json`, `research/trials/trials.jsonl` -> empty.
- `git diff --check` -> clean.

## 9. Reproduction

```powershell
python -m pytest tests/test_lab_multitrend.py -q
python scripts/lab_multitrend.py coverage --out state/lab_multitrend/coverage.json
python scripts/lab_multitrend.py holdout --out state/lab_multitrend/holdout_2026-12-26.json
```

The holdout command was run once after the pre-registration commit
`f6507f201b8f00d8c3911944b88142c8d97f80b2` was pushed to `origin/main`. The
saved output in `docs/reports/multitrend-holdout-2026-12-26.json` is a byte
copy of `state/lab_multitrend/holdout_2026-12-26.json`.
