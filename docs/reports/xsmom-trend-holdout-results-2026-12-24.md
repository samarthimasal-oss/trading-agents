# Trend-filtered cross-sectional ETF momentum — holdout results (2026-12-24)

**Verdict: FAILED pre-registered holdout. 2 of 10 gates failed. Hypothesis
rejected for this sample; no promotion, no forward trial for this rule, and no
re-tuning on this now-spent sample.** This is a negative research result, not a
validated edge.

## 1. Protocol and timing

- Pre-registration:
  [`xsmom-trend-preregistration-2026-12-24.md`](xsmom-trend-preregistration-2026-12-24.md)
  (SHA-256 `af1b17782a21a57bff4ff179700c774d8d2736d2c2eb07f5aef260d9f7e09a1b`).
- Pre-registration commit (pushed to `origin/simplify/agent-filters` before the
  holdout was evaluated): `332f607f2537364cabdc669d4cb564e27d6582b0`.
- Holdout evaluation completed once at `2026-12-24T13:12:08Z`.
- Rule evaluated exactly as frozen: nine asset-class ETFs; monthly 12-1
  momentum (252-bar lookback, 21-bar skip) plus adjusted close above its
  200-day simple moving average at the signal date; long-only top three
  eligible ETFs, equal weight; otherwise cash; next-open monthly rebalance;
  5 bps one-way costs (10 bps in cost stress).

No universe, lookback, skip, trend window, top-N, cost or gate was changed
after the holdout was opened. No frozen path was edited, and no `trial1` data
was read.

## 2. Holdout data

Yahoo Finance daily chart JSON, adjusted close plus adjusted raw open, 2018-01-02
to 2026-12-23 (last complete bar at fetch), common intersection **2,257 trading
days**. Panel SHA-256:
`372933d15173c3273671c736b6c5b86b1dfbc742096dd29851c34950130c9b4e`.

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

Evaluated months after warm-up: **94**, first signal 2019-01-31, last exit
2026-12-01. Machine-readable output:
[`xsmom-trend-holdout-2026-12-24.json`](xsmom-trend-holdout-2026-12-24.json).

## 3. Headline result

| Metric (monthly returns, 94 months) | Rule net | Cost x2 (10 bps) | Equal-weight buy & hold | Gross |
|---|---:|---:|---:|---:|
| Total net return | +99.79% | +95.32% | +88.07% | +104.37% |
| CAGR | +9.24% | +8.92% | +8.40% | +9.55% |
| Annualized volatility | 12.00% | 11.99% | 11.27% | 12.00% |
| Sharpe (monthly, ×√12) | **0.799** | 0.775 | 0.774 | 0.822 |
| t-stat of mean monthly net | **2.24** | 2.17 | 2.17 | 2.30 |
| Max drawdown | **-20.1%** | -20.2% | **-18.6%** | -20.0% |
| Winning months | 60.6% | 59.6% | 64.9% | 60.6% |
| Mean month (arithmetic) | +0.7983% | +0.7740% | +0.7271% | +0.8226% |
| Best / worst month | +7.90% / -8.00% | +7.86% / -8.01% | +7.77% / -12.13% | +7.93% / -8.00% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month +0.7983%, CI **[+0.1046%, +1.4566%]** (annualized
[+1.26%, +18.95%]).

Costs: average cost drag 0.0243%/month at 5 bps one-way, average gross weight
0.947, 5 cash months, average 2.63 active assets, average 5.86 ETFs with
positive 12-1 momentum and 1.09 blocked by the 200-day SMA filter per month.

The rule beat the equal-weight buy-and-hold portfolio on net CAGR (9.24% vs
8.40%) and Sharpe (0.799 vs 0.774) and had a smaller worst month (-8.00% vs
-12.13%), but its max drawdown was slightly deeper (-20.1% vs -18.6%) and
slightly breached the pre-registered -20% limit.

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 80 | 94 | PASS |
| Positive net CAGR | > 0% | 9.24% | PASS |
| Sharpe | >= 0.50 | 0.799 | PASS |
| t-stat of mean month | >= 2.0 | 2.24 | PASS |
| Bootstrap 95% CI lower bound | > 0% | +0.1046% | PASS |
| Max drawdown | >= -20.0% | **-20.1%** | **FAIL** |
| Positive sub-periods | >= 2 of 3 | 3 | PASS |
| Cost x2 net CAGR | > 0% | 8.92% | PASS |
| Sharpe beats equal-weight buy & hold | > 0.774 | 0.799 | PASS |
| Max drawdown no worse than equal-weight buy & hold | >= -18.6% | **-20.1%** | **FAIL** |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2019-2021 | 35 | +40.78% | +12.44% | 10.46% | 1.177 | -7.9% | 65.7% |
| 2022-2024 | 36 | +9.41% | +3.04% | 12.16% | 0.306 | -20.1% | 50.0% |
| 2025-2026 | 23 | +29.71% | +14.54% | 14.00% | 1.042 | -10.1% | 69.6% |

All three sub-periods were positive, but the 2022-2024 slice contained the
drawdown breach and a weak Sharpe (0.306). Yearly net returns were positive in
seven of eight calendar years (2019 +11.38%, 2020 +8.01%, 2021 +17.02%, 2022
-12.66%, 2023 +1.62%, 2024 +23.27%, 2025 +28.51%, 2026 partial +0.94%). The
2022 loss and early-2024 drawdown drove the failure.

## 6. Per-symbol gross contribution (diagnostic only)

| ETF | Average weight | Gross contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|
| GLD | 0.222 | +4.08% | 0.74 |
| SPY | 0.149 | +1.84% | 0.57 |
| EEM | 0.087 | +1.58% | 0.51 |
| EFA | 0.080 | +0.87% | 0.48 |
| TLT | 0.066 | +0.81% | 0.37 |
| IWM | 0.092 | +0.52% | 0.18 |
| IEF | 0.051 | +0.28% | 0.42 |
| DBC | 0.122 | +0.14% | 0.03 |
| VNQ | 0.078 | -0.25% | -0.11 |

Gold (`GLD`) again contributed the largest share; these are post-hoc
diagnostics and are not used to propose a modified rule.

## 7. Limitations

- Yahoo Finance ETF adjusted prices are a single free data source, not an
  executable broker feed; decisions use next-open prices and 5 bps one-way
  costs (10 bps stress), with cash earning 0% and ETF expenses embedded in NAV.
- The 2018-2026 calendar period partially overlaps the earlier TSMOM
  development sample (MT5 D1 gold/FX 2018-2025), although that study contained
  no ETFs and no ETF results were computed there.
- This was the fourth pre-registered test after three rejected hypotheses; the
  rule was motivated in part by prior drawdown failures, and selection bias is
  possible even on a fresh period.
- One historical sample of 94 monthly observations; macro regimes are
  overlapping and the bootstrap interval is wide.
- Not a broker-executable track record and not live evidence.

## 8. Decision and consequences

Per the pre-registered decision rule, **any failed gate rejects the
hypothesis**. The trend-filtered cross-sectional ETF momentum family is closed
for this cycle: no promotion, no forward trial, no re-tuning on the now-spent
2018-2026 sample. Frozen source, `config.json`, funded size `0.00`, live
trading and pending `trial1` remain unchanged.

Paper only. No validated edge. No live switch.
