# Daily time-series momentum — holdout results (2026-12-22)

**Verdict: FAILED pre-registered holdout. 3 of 8 gates failed. Hypothesis
rejected for this sample; no promotion, no forward trial for this rule, and no
re-tuning.** This is a negative research result, not a validated edge.

## 1. Protocol and timing

- Pre-registration:
  [`tsmom-d1-preregistration-2026-12-22.md`](tsmom-d1-preregistration-2026-12-22.md)
  (SHA-256 `afd1e9f0a1ae6f10250bafecf81e963363fce4b7e2133a3a82e4f912ede31eae`).
- Pre-registration commit (pushed to `origin/main` **before** the holdout was
  evaluated): `1a034d5c31bce4ef298e37da118f625022c2463c`.
- Holdout evaluation completed once at `2026-12-22T13:30:29Z`.
- Rule evaluated exactly as frozen: daily close 63-bar momentum, long-only,
  equal weight across positive-momentum assets, otherwise cash, weekly
  rebalance at the last common date of each ISO week, execute next common open,
  exit one week later, full spread/slippage/commission/swap costs, 7 swap
  charges per week.

No lookback, asset, filter, weighting, cost or gate was changed after the
holdout was opened. No frozen path was edited, and no `trial1` data was read.

## 2. Holdout data (Yahoo Finance daily chart JSON, 2005-2017)

| Logical | Yahoo ticker | Bars parsed | First | Last | Source SHA-256 |
|---|---|---:|---|---|---|
| XAUUSD | `GC=F` (COMEX gold futures proxy) | 3,266 | 2005-01-03 | 2017-12-29 | `5045b123059b835250f0b3895f04ffcb52f672bd8259c3bf09fc7c659c420602` |
| EURUSD | `EURUSD=X` | 3,364 | 2005-01-03 | 2018-01-01 | `bf2e45af4f1fb15e9558d530a291b01ece47e0dd2c647645fc59b6682c353b5d` |
| GBPUSD | `GBPUSD=X` | 3,376 | 2005-01-03 | 2018-01-01 | `598b6c8dff4c51af9a94454870f602f47d0a6fc40cb27817eed7a8e4f81dd87b` |
| USDJPY | `USDJPY=X` | 3,364 | 2005-01-03 | 2018-01-01 | `3a320d3e96121f440e70430d447e2e2b64534b79861284dba03c74fa9422544a` |

- Timestamps normalized to exchange-local trading dates (FX: 23:00 UTC summer /
  00:00 UTC winter shifted to London date; COMEX: 04:00/05:00 UTC shifted to
  New York date); weekend rows dropped.
- Common intersection: **3,235 trading days**, 2005-01-03 to 2017-12-29
  (FX rows dated 2018-01-01 are outside the common intersection with `GC=F`).
- Panel SHA-256: `95efa1cb1859b1e766d078f5bf84a2eb1dd3686c5ca8095593c8e72db1399bb5`.
- Evaluated weeks after the 63-bar warm-up: **661**, signals 2005-04-08 to
  2017-12-26.
- Machine-readable output (identical copy of
  `state/lab_results/holdout_2026-12-22.json`):
  [`tsmom-d1-holdout-2026-12-22.json`](tsmom-d1-holdout-2026-12-22.json).

## 3. Headline result

| Metric (weekly observations, 661 weeks) | Pre-registered rule | Cost x2 stress | Equal-weight buy & hold, same weeks | Gross (before costs) |
|---|---:|---:|---:|---:|
| Total net return | +47.38% | +44.04% | +5.48% | +78.06% |
| CAGR | +3.10% | +2.91% | +0.42% | +4.64% |
| Annualized volatility | 10.33% | 10.32% | 7.62% | 10.34% |
| Sharpe (weekly mean / SD x sqrt(52)) | **0.347** | 0.330 | 0.093 | 0.491 |
| t-stat of mean weekly return | 1.24 | 1.18 | 0.33 | 1.75 |
| Max drawdown | **-20.3%** | -20.8% | -20.6% | -18.4% |
| Winning weeks | 51.0% | 51.0% | 53.0% | 52.5% |
| Mean week (arithmetic) | +0.0689% | +0.0655% | +0.0137% | +0.0976% |
| Best / worst week | +8.06% / -9.32% | +8.04% / -9.32% | +4.75% / -7.50% | +8.18% / -9.27% |

Circular block-bootstrap (block 10, 5,000 resamples, seed 42) on weekly net
returns:

- 95% CI for mean weekly net return: **[-0.0316%, +0.1707%]** (includes zero).
- Annualized equivalent: **[-1.63%, +9.27%]**.
- Point estimate mean week: +0.0689% (annualized +3.65% arithmetic).

The strategy made money over the full holdout, but not enough to reject zero
after accounting for sampling uncertainty, and it missed the pre-registered
Sharpe and drawdown bars. Costs consumed roughly 1.5 percentage points of CAGR
(gross +4.64% -> net +3.10%) and widened drawdown from -18.4% gross to -20.3%
net. Average cost drag was 0.0035%/week turnover and 0.0252%/week swap.
Average gross weight was 0.943 (2.17 active assets on average); 38 of 661 weeks
were fully in cash.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum weeks | >= 500 | 661 | PASS |
| Positive net CAGR | > 0% | 3.10% | PASS |
| Sharpe | >= 0.40 | 0.347 | **FAIL** |
| Bootstrap 95% CI lower bound of mean week | > 0% | -0.0316% | **FAIL** |
| Max drawdown | >= -20.0% | -20.3% | **FAIL** |
| Positive in >= 2 of 3 sub-periods | >= 2 | 2 | PASS |
| Cost x2 net CAGR > 0 | > 0% | 2.91% | PASS |
| Sharpe beats equal-weight buy & hold | > 0.093 | 0.347 | PASS |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Weeks | Net total | Net CAGR | Vol | Sharpe | Max DD | Win weeks |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2005-2009 | 245 | +31.84% | +6.04% | 10.63% | 0.605 | -17.6% | 56.3% |
| 2010-2014 | 261 | +18.97% | +3.52% | 11.06% | 0.368 | -14.6% | 49.4% |
| 2015-2017 | 155 | -6.04% | -2.07% | 8.39% | -0.208 | -15.0% | 45.2% |

| Year | Weeks | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2005 (from Apr) | 38 | +2.66% | 0.516 | -4.0% |
| 2006 | 52 | +12.57% | 1.223 | -9.0% |
| 2007 | 53 | +11.55% | 1.257 | -5.2% |
| 2008 | 50 | -4.43% | -0.334 | -16.0% |
| 2009 | 52 | +7.02% | 0.574 | -6.9% |
| 2010 | 52 | +0.88% | 0.132 | -9.4% |
| 2011 | 52 | +5.29% | 0.387 | -14.3% |
| 2012 | 53 | +7.08% | 1.071 | -3.9% |
| 2013 | 52 | -2.94% | -0.272 | -14.2% |
| 2014 | 52 | +7.78% | 0.992 | -4.9% |
| 2015 | 52 | -13.91% | -2.002 | -12.4% |
| 2016 | 52 | +8.92% | 0.838 | -7.0% |
| 2017 | 51 | +0.19% | 0.062 | -4.0% |

Ten of thirteen calendar years were positive, but the risk-adjusted result
deteriorated over time and the final three-year block was negative.

## 6. Per-symbol gross contribution (diagnostic only)

| Symbol | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| XAUUSD (`GC=F`) | 0.273 | +3.15% | 0.41 |
| EURUSD | 0.210 | +0.34% | 0.12 |
| GBPUSD | 0.180 | +0.29% | 0.13 |
| USDJPY | 0.279 | +1.29% | 0.28 |

The result was driven mostly by the gold proxy and, to a lesser extent, USDJPY.
No symbol reached a standalone gross Sharpe of 0.5. These are post-hoc
diagnostics and are not used to propose a modified rule.

## 7. Development-sample disclosure (spent, not validation)

The rule was selected from a small in-sample scan of MT5 broker D1 bars
(2018-04-06 to 2025-12-01, 399 weeks) covering lookbacks 21/63/126/252,
long-only vs long-short, and equal-weight vs inverse-volatility sizing. The
63-day long-only equal-weight variant was selected in-sample: net CAGR 8.25%,
Sharpe 0.992, max DD -8.5%, bootstrap CI low +0.0677%/week. That sample is
spent and subject to selection bias; the 2005-2017 Yahoo holdout was the only
untouched check and it did not confirm the result. Machine-readable dev
output: [`tsmom-d1-dev-2026-12-22.json`](tsmom-d1-dev-2026-12-22.json).

## 8. Limitations

- `GC=F` is a COMEX gold futures continuous series, not broker XAUUSD spot; it
  includes contract-roll gaps. Applying MT5 XAUUSD spot costs is conservative
  but not a broker-executable track record.
- Yahoo FX bars are snapshot daily bars with London-midnight timestamps; weekend
  rows were dropped and timestamps normalized, but they are not identical to
  MT5 broker D1 bars (different feed, liquidity, holiday calendar).
- Costs are static symbol-spec estimates (spread, slippage, commission, swaps);
  real spreads widen around news and rollovers, and gold futures carry differs
  from XAUUSD spot swap.
- Cash earns 0%; no interest, financing, taxes or slippage on cash transitions.
- The holdout is one historical sample with overlapping macro regimes; 661
  weekly observations still give wide uncertainty on the mean (CI includes
  negative annualized returns).
- The in-sample scan had multiple candidates, so even the 2018-2025 result was
  optimistic. The holdout was evaluated once and is now spent as well.

## 9. Decision and consequences

Per the pre-registered decision rule, **any failed gate rejects the hypothesis
for this holdout**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune lookback, universe, weighting, costs or filters on the
   2005-2017 holdout; it is now a spent sample.
3. Do not open a forward trial for this rule. Any future work needs a new,
   independently motivated hypothesis and a new pre-registration on untouched
   data.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, frozen until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_tsmom.py -q
python scripts/lab_tsmom.py dev --out state/lab_results/dev_2026-12-22.json
python scripts/lab_tsmom.py holdout --out state/lab_results/holdout_2026-12-22.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON files whose SHA-256 hashes are
listed above. The full test suite passed before and after this study; secret
audit and frozen digest checks are reported alongside the results commit.
