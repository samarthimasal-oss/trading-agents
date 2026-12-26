# Relative-value pairs mean reversion on industry ETFs - holdout results (2026-12-26)

**Verdict: FAILED pre-registered holdout. 5 of 6 gates failed, so the
hypothesis is rejected.** The rule passed only the minimum-observation gate
(989 weeks vs 500). Net CAGR was **-4.58%** (total return -59.02%), net Sharpe
was **-0.622**, max drawdown was **-62.2%**, cost-stress net CAGR was
**-7.38%**, and Sharpe was far below the equal-weight benchmark's **0.505**.
Even before costs the rule lost money (gross CAGR -1.70%, gross Sharpe -0.205).
The 95% block-bootstrap interval for the mean weekly net return was entirely
negative: **[-0.1572%, -0.0228%]**. Under the frozen decision rule, any failure
rejects the rule: no promotion, no forward trial, no re-tuning on this spent
sample. The industry-ETF pairs mean-reversion family is closed for this
research cycle.

## 1. Protocol and timing

- Pre-registration:
  [`pairs-preregistration-2026-12-26.md`](pairs-preregistration-2026-12-26.md)
  (SHA-256 `2455ee0195a596656331741963d06fc47ec98b3e98ae92fced85a6d003164339`).
- Pre-registration commit (pushed to `origin/main` **before** evaluation):
  `f8524b952d545e7de92face6a1a1ebe62bfcca72`.
- Holdout evaluation completed once at `2026-12-26T13:18:31Z`.
- Rule evaluated exactly as frozen in the pre-registered module: nine
  US-listed industry ETFs; weekly signal at the last common trading day of
  each ISO week; pair formation by Pearson correlation of 252 trailing daily
  returns, keep correlation >= 0.50, select the top five pairs; for each
  selected pair compute the z-score of the log price ratio over trailing 63
  closes and trade at |z| >= 2.0 (short the higher-ratio leg, long the lower);
  active pairs share gross exposure equally with dollar-neutral legs; execute
  at the next common open and hold one week; 10 bps one-way turnover cost and
  50 bps annual short-borrow cost (doubled to 20 bps and 100 bps in cost
  stress).

No universe, parameter, cost or gate was changed after the holdout was opened.
No frozen path was edited, and no `trial1` data or official registry entry was
read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted open/close, fetched 1990-01-01 to
2026-12-27; common intersection **5,160 trading days**, 2006-06-22 to
2026-12-24. Panel SHA-256:
`7ceca1b8d33dbfba0b352784c1cd32d4db6c241ec175ca2d6649f0dea1e1cdca`.

| Ticker | Exposure | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| KBE | SPDR S&P Bank ETF | 5,310 | 2005-11-15 | 2026-12-24 | `e2891bbd9e57da2cc9e41cf256e05896a8b4e1a278642730f05c29ca8bdccb41` |
| XHB | SPDR S&P Homebuilders ETF | 5,255 | 2006-02-06 | 2026-12-24 | `aabcd07338ae9841ee29d47d66cae81fbdc14452860f18c4f9023e0f58c5c528` |
| XSD | SPDR S&P Semiconductor ETF | 5,255 | 2006-02-06 | 2026-12-24 | `da4c7a4a6289661a59263a68ee89b352fe062be1528f099c20ba21f5f527e6ee` |
| IBB | iShares Biotechnology ETF | 6,506 | 2001-02-12 | 2026-12-24 | `8fa50bed05515a3be02c4ee517ff13c52c5384d3f855aae6772b5719056a0139` |
| IHI | iShares U.S. Medical Devices ETF | 5,193 | 2006-05-05 | 2026-12-24 | `d6b7d4fc00227e8c1cce2f47a77756e0912b7bcc7544b885e906484fdd607fc3` |
| IAI | iShares U.S. Broker-Dealers & Securities Exchanges ETF | 5,193 | 2006-05-05 | 2026-12-24 | `27092160285b09d701ea492984f82fda284a1b24c27529b019aa07da064abd8e` |
| IAK | iShares U.S. Insurance ETF | 5,193 | 2006-05-05 | 2026-12-24 | `13a97a85f6a4f5c6a8abd079e6ce07e0df44ba67374f152592ce428ddf1d7d9e` |
| IYZ | iShares U.S. Telecommunications ETF | 6,685 | 2000-05-26 | 2026-12-24 | `eae13a9651d815b0582b07d82c1c7a2fba50588e12102a1b2151854585d662f9` |
| XES | SPDR S&P Oil & Gas Equipment & Services ETF | 5,160 | 2006-06-22 | 2026-12-24 | `48113774a0bc5f07d4da968577767d43609481cfcf71933ecf8a08cc706266e3` |

Evaluated weeks after warm-up: **989**, first signal 2008-01-04, last exit
2026-12-21. Machine-readable output:
[`pairs-holdout-2026-12-26.json`](pairs-holdout-2026-12-26.json)
(SHA-256 `215fd8fae4e9573236f2a7738664cf792c2e556ae180581e4e5601773d1a2a71`).

## 3. Headline result

| Metric (weekly returns, 989 weeks) | Rule net | Cost x2 (20 bps + 100 bps borrow) | Equal-weight benchmark | Gross |
|---|---:|---:|---:|---:|
| Total return | -59.02% | -76.75% | +453.92% | -27.83% |
| CAGR | -4.58% | -7.38% | +9.42% | -1.70% |
| Annualized volatility | 7.12% | 7.15% | 23.17% | 7.11% |
| Sharpe (mean week / SD x sqrt(52)) | **-0.622** | -1.035 | **0.505** | -0.205 |
| t-stat of mean weekly net | **-2.71** | -4.51 | 2.20 | -0.89 |
| Max drawdown | **-62.2%** | -78.1% | -57.5% | -35.2% |
| Winning weeks | 21.0% | 19.1% | 54.7% | 22.9% |
| Mean week (arithmetic) | -0.0852% | -0.1424% | +0.2252% | -0.0280% |
| Best / worst week | +4.61% / -8.53% | +4.60% / -8.63% | +20.84% / -16.55% | +4.62% / -8.43% |

95% circular block-bootstrap on weekly net returns (block 8, 5,000 resamples,
seed 42): mean week -0.0852%, CI **[-0.1572%, -0.0228%]** (annualized
[-7.86%, -1.18%]). Costs: average cost drag 0.0572%/week (turnover 0.0550%,
borrow 0.0022%), average gross weight 0.449, average long weight 0.225,
average short weight 0.225, average net weight 0.000, 537 cash weeks out of
989, average 1.19 active assets, average 4.94 selected pairs, average 0.70
active pairs, average holding period 4.82 trading days.

The rule lost money both before and after costs: gross CAGR -1.70% and gross
Sharpe -0.205 mean the pre-registered mean-reversion signal did not add
positive value even before frictions, at least in the fixed direction tested.
Trading costs and short borrow turned -1.70% gross CAGR into -4.58% net CAGR
and doubled-cost stress into -7.38%. The book was in cash in 537 of 989 weeks
(54.3%) because the |z| >= 2.0 trigger after the correlation filter was
infrequent; average gross exposure was only 0.449. The equal-weight long-only
basket returned +9.42% CAGR with Sharpe 0.505 over the same weeks, despite a
-57.5% drawdown.

**Implementation note disclosed after evaluation.** The pre-registration prose
stated that gross exposure is `sum_i |w_i| = 1.0` whenever at least one pair
is active. The committed implementation allocates each active pair an equal
gross slice and accumulates signed leg weights per symbol, so when a symbol is
long in one active pair and short in another, the legs net and symbol-level
gross exposure can fall below 1.0. The realized average gross weight was 0.449.
The committed module was not modified and no re-run was performed; the failure
is not marginal (negative gross return, five of six gates failed by wide
margins), and the hypothesis is rejected as pre-registered.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum weeks | >= 500 | 989 | PASS |
| Positive net CAGR | > 0% | -4.58% | FAIL |
| Sharpe | >= 0.50 | **-0.622** | FAIL |
| Max drawdown | >= -20.0% | **-62.2%** | FAIL |
| Cost x2 net CAGR | > 0% | **-7.38%** | FAIL |
| Sharpe beats equal-weight benchmark | > 0.505 | **-0.622** | FAIL |

`all_gates_passed: false` in the saved output. The diagnostics removed from
the pass/fail rubric for this new test (t-stat, bootstrap CI, positive
sub-periods, benchmark drawdown) are still reported; the rule would also have
failed the t-stat >= 2 and bootstrap-CI-lower-bound > 0 diagnostics, and all
three sub-periods were negative. Its max drawdown (-62.2%) was worse than the
benchmark's (-57.5%), but that was not a gate.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Weeks | Net total | Net CAGR | Vol | Sharpe | Max DD | Win weeks |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2008-2012 | 261 | -27.50% | -6.21% | 8.61% | -0.700 | -34.2% | 23.8% |
| 2013-2018 | 313 | -5.80% | -0.99% | 4.28% | -0.211 | -9.5% | 19.2% |
| 2019-2026 | 415 | -40.00% | -6.20% | 7.78% | -0.783 | -42.2% | 20.7% |

| Year | Weeks | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2008 | 52 | -3.51% | -0.199 | -14.4% |
| 2009 | 52 | -22.58% | -2.219 | -23.6% |
| 2010 | 52 | -1.02% | -0.177 | -3.4% |
| 2011 | 52 | +1.60% | 0.396 | -1.8% |
| 2012 | 53 | -3.49% | -0.782 | -6.1% |
| 2013 | 52 | -5.96% | -2.241 | -5.8% |
| 2014 | 52 | -0.82% | -0.205 | -3.6% |
| 2015 | 52 | +7.59% | 1.145 | -3.6% |
| 2016 | 52 | -7.04% | -1.696 | -7.0% |
| 2017 | 52 | +4.15% | 1.109 | -2.0% |
| 2018 | 53 | -3.05% | -0.857 | -4.5% |
| 2019 | 52 | +1.19% | 0.215 | -5.2% |
| 2020 | 52 | +0.98% | 0.184 | -3.9% |
| 2021 | 52 | -7.34% | -1.016 | -10.1% |
| 2022 | 52 | -14.17% | -2.567 | -13.1% |
| 2023 | 52 | -4.58% | -0.705 | -5.8% |
| 2024 | 53 | -0.45% | -0.037 | -4.9% |
| 2025 | 52 | +1.50% | 0.231 | -6.5% |
| 2026 | 50 | -23.41% | -2.035 | -24.2% |

Six of nineteen calendar years were positive and thirteen negative. The
positive years were small except 2015 (+7.59%); losses included 2009
(-22.58%), 2021 (-7.34%), 2022 (-14.17%) and the partial 2026 (-23.41%). All
three pre-registered sub-periods were negative.

## 6. Per-instrument gross contribution (diagnostic only)

| Ticker | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| KBE | 0.014 | -0.09% | -0.01 |
| XHB | -0.003 | +0.02% | 0.01 |
| XSD | -0.004 | -0.64% | -0.18 |
| IBB | 0.005 | +0.15% | 0.05 |
| IHI | -0.006 | +1.24% | 0.35 |
| IAI | -0.011 | +0.06% | 0.01 |
| IAK | -0.007 | -2.51% | -0.40 |
| IYZ | 0.008 | -0.38% | -0.16 |
| XES | 0.005 | +0.68% | 0.30 |

IAK (-2.51% annualized gross) was the largest negative gross contributor,
followed by XSD (-0.64%) and IYZ (-0.38%). IHI (+1.24%), XES (+0.68%) and IBB
(+0.15%) were positive. Average absolute weights were small (all <= 0.014)
because 537 weeks were in cash and active weeks held few net positions. These
are post-hoc diagnostics and are not used to propose a modified rule.

## 7. Interpretation and decision

The pre-registered hypothesis is rejected. The rule passed only the
minimum-observation gate; it failed positive CAGR, Sharpe, max drawdown,
cost-stress positivity and benchmark-Sharpe gates. The result is consistent
with the earlier labs: a plausible, literature-motivated relative-value rule
on a fresh ETF universe did not deliver positive returns even before costs,
and costs/borrow deepened the loss.

Under the frozen decision rule:

- No promotion.
- No forward trial.
- No re-tuning on this spent 2008-2026 sample.
- The industry-ETF pairs mean-reversion family is closed for this research
  cycle.

The standing programme verdict is unchanged: **no validated positive edge**;
nine pre-registered lab hypotheses have now failed (0 passed / 9 rejected);
official evidence remains 0 passed, 5 failed after costs, 1 sealed pending
(`trial1`, locked until `2027-01-27 23:59:00` UTC); signal-information verdict
**NO INFORMATION**; funded account remains **No**; live trading remains
disabled.

## 8. Verification

- Targeted lab tests: `python -m pytest tests/test_lab_pairs.py -o addopts="" -q` -> 14 passed.
- Full test suite: `python -m pytest -o addopts="" -q` -> 797 passed.
- Secret audit: `python scripts/audit_secrets.py` -> 0 credential-pattern hits in git history and logs, 0 tracked sensitive files (123 commits, 446 tracked files, 42 local logs scanned).
- Pending-trial guard: `python -c "from scripts.legacy_london_tp4 import check_source_digest; check_source_digest()"` -> passed.
- Frozen/config/trial diff since `c4876b3`, `73922a3` and `f8524b9` for `agents/`, `core/`, `execution/`, `market/`, `research/`, `strategies/`, `main.py`, `runner.py`, `config.json`, `research/trials/trials.jsonl` -> empty.
- `git diff --check` -> clean.

## 9. Reproduction

```powershell
python -m pytest tests/test_lab_pairs.py -q
python scripts/lab_pairs.py coverage --out state/lab_pairs/coverage.json
python scripts/lab_pairs.py holdout --out state/lab_pairs/holdout_2026-12-26.json
```

The holdout command was run once after the pre-registration commit
`f8524b952d545e7de92face6a1a1ebe62bfcca72` was pushed to `origin/main`. The
saved output in `docs/reports/pairs-holdout-2026-12-26.json` is a byte copy of
`state/lab_pairs/holdout_2026-12-26.json`.
