# Six-currency G10-ex-majors FX carry - holdout results (2026-12-26)

**Verdict: FAILED pre-registered holdout. 8 of 10 gates failed. Hypothesis
rejected for this sample; no promotion, no forward trial, and no re-tuning on
this now-spent sample.** This is a negative research result, not a validated
edge. The rule was gross-positive but statistically indistinguishable from
zero before costs, and the pre-registered retail swap haircut and turnover
pushed net performance negative.

## 1. Protocol and timing

- Pre-registration:
  [`fxcarry-preregistration-2026-12-26.md`](fxcarry-preregistration-2026-12-26.md)
  (SHA-256 `99902a948319fa3799002e72b38ece1f1dfdbf89ca4c7b24e7166135f4075238`).
- Pre-registration commit (pushed to `origin/simplify/agent-filters` **before**
  the holdout was evaluated): `23560644a85bcc3fa3812ef724432fa06cdfc114`.
- Holdout evaluation completed once at `2026-12-26T11:55:57Z`.
- Rule evaluated exactly as frozen: monthly last-common-date signal using the
  latest BIS policy rate on or before that date; rank six non-USD G10-ex-majors
  currencies; long top two at +0.25 each and short bottom two at -0.25 each
  (gross 1.0, net 0.0); execute at the next common open and hold one month;
  charge per-currency one-way costs and a 1.5% annual gross swap haircut;
  otherwise cash if a required rate is stale/missing.

No universe, period, ranking, top/bottom count, cost, haircut, sub-period or
gate was changed after the holdout was opened. No frozen path was edited, and
no `trial1` data or official trial registry was read.

## 2. Holdout data

Yahoo Finance daily chart JSON, 2006-05-16 to 2026-12-24; common intersection
**5,342 trading days**. Panel SHA-256:
`33abde005a14b9b7154afea9ebc01d909bdfc8e45b383d312f39544a4fdf381c`.

| Currency | Yahoo ticker | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|
| AUD | `AUDUSD=X` | 5,361 | 2006-05-16 | 2026-12-24 | `23ca74cbb1fcfa69e37bcdcd4142e8372df208e5128e4e59d4f730d08b90f8af` |
| NZD | `NZDUSD=X` | 5,458 | 2006-01-02 | 2026-12-24 | `eef82e9d869324bd5070e940e42df5e1706837a2d31784a546ac3019b6bbf47b` |
| CAD | `USDCAD=X` | 5,457 | 2006-01-02 | 2026-12-24 | `6f1cec05cf47e05a43c002ac69988f43ccfe147d486ee108389eba9e22a9cd1d` |
| CHF | `USDCHF=X` | 5,455 | 2006-01-02 | 2026-12-24 | `b7dde2340eae6edc1ce4f6edb08a2d883664ab0b156cbdf53a0553c74c85a99f` |
| SEK | `USDSEK=X` | 5,441 | 2006-01-02 | 2026-12-24 | `82d697966417169d6ad3ab666e842c11ca82f91d9f64e2c0dbe11f7d5d244c51` |
| NOK | `USDNOK=X` | 5,441 | 2006-01-02 | 2026-12-24 | `e732d4d910c304f230c4a422272ee4d51a56e7993a7f64e11efe9cd6ceaf9ee6` |

Policy rates: BIS central-bank policy rates bulk archive
`WS_CBPOL_csv_flat.zip`, SHA-256
`396cb827a9e1053ff80005ce780bf27ad44d392096eda0e6c038bfe4e3b71873`.
All seven areas (`AU`, `NZ`, `CA`, `CH`, `SE`, `NO`, `US`) had complete
monthly signals over 2007-2026; `cash_months = 0`.

Evaluated months: **239**, first signal 2006-12-29 (first holding month
January 2007), last exit 2026-12-01. Machine-readable output:
[`fxcarry-holdout-2026-12-26.json`](fxcarry-holdout-2026-12-26.json)
(SHA-256 `d969751cd8d1dc0202879e4905797331afae4761b9ac682d9c6dda51118ea68b`).

## 3. Headline result

| Metric (monthly returns, 239 months) | Rule net | Cost x2 (turnover + 3% swap) | Equal-weight long benchmark | Gross |
|---|---:|---:|---:|---:|
| Total net return | -14.18% | -37.01% | -34.11% | +16.87% |
| CAGR | **-0.77%** | -2.29% | -2.07% | +0.79% |
| Annualized volatility | 3.62% | 3.62% | 9.93% | 3.61% |
| Sharpe (monthly, x sqrt(12)) | **-0.194** | -0.622 | -0.161 | 0.235 |
| t-stat of mean monthly return | **-0.87** | -2.78 | -0.72 | 1.05 |
| Max drawdown | **-21.9%** | -41.4% | -49.4% | -11.3% |
| Winning months | 50.2% | 43.9% | 47.7% | 54.4% |
| Mean month (arithmetic) | -0.0585% | -0.1878% | -0.1333% | +0.0707% |
| Best / worst month | +2.70% / -3.41% | +2.57% / -3.55% | +8.23% / -10.82% | +2.83% / -3.28% |

95% circular block-bootstrap on monthly net returns (block 6, 5,000 resamples,
seed 42): mean month -0.0585%, CI **[-0.1839%, +0.0665%]** (annualized
[-2.18%, +0.80%]). The interval includes zero and is centered below zero.

Costs: average turnover cost 0.0041%/month, average swap haircut
0.1251%/month (about 1.50%/year), average gross weight 1.00, average four
active currencies each month, no cash months. Gross return decomposition:
carry contribution +1.29%/year, spot contribution -0.45%/year. The net drag
of roughly 1.56%/year turned a small positive gross CAGR into -0.77% net CAGR.

The rule had a much smaller drawdown than the equal-weight long basket
(-21.9% vs -49.4%) and slightly better net CAGR (-0.77% vs -2.07%), but it
failed the absolute -20% drawdown gate and had a worse net Sharpe than the
benchmark (-0.194 vs -0.161). Gross Sharpe was 0.235, still below the 0.50
gate and not statistically significant (gross t = 1.05).

## 4. Pre-registered gates

| Gate | Threshold | Observed | Result |
|---|---:|---:|---|
| Minimum months | >= 180 | 239 | PASS |
| Positive net CAGR | > 0% | -0.77% | **FAIL** |
| Sharpe | >= 0.50 | -0.194 | **FAIL** |
| t-stat of mean month | >= 2.0 | -0.87 | **FAIL** |
| Bootstrap 95% CI lower bound | > 0% | -0.1839% | **FAIL** |
| Max drawdown | >= -20.0% | **-21.9%** | **FAIL** |
| Positive sub-periods | >= 2 of 3 | 0 | **FAIL** |
| Cost x2 net CAGR | > 0% | -2.29% | **FAIL** |
| Sharpe beats equal-weight long basket | > -0.161 | -0.194 | **FAIL** |
| Max drawdown no worse than benchmark | >= -49.4% | -21.9% | PASS |

`all_gates_passed: false` in the saved output.

## 5. Sub-period and yearly detail

| Sub-period (by entry date) | Months | Net total | Net CAGR | Vol | Sharpe | Max DD | Win months |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2007-2013 | 84 | -3.96% | -0.58% | 4.07% | -0.122 | -13.4% | 52.4% |
| 2014-2019 | 72 | -1.12% | -0.19% | 3.82% | -0.030 | -7.6% | 52.8% |
| 2020-2026 | 83 | -9.63% | -1.45% | 2.91% | -0.488 | -12.5% | 45.8% |

| Year | Months | Net total return | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 2007 | 12 | +2.01% | 0.459 | -3.3% |
| 2008 | 12 | -8.25% | -2.043 | -8.3% |
| 2009 | 12 | +6.21% | 1.151 | -0.9% |
| 2010 | 12 | +0.24% | 0.095 | -1.6% |
| 2011 | 12 | +0.92% | 0.371 | -1.2% |
| 2012 | 12 | +0.65% | 0.193 | -2.1% |
| 2013 | 12 | -5.12% | -1.269 | -6.3% |
| 2014 | 12 | +3.77% | 1.174 | -1.5% |
| 2015 | 12 | -3.95% | -0.621 | -6.3% |
| 2016 | 12 | +2.30% | 0.723 | -1.5% |
| 2017 | 12 | -1.48% | -0.392 | -4.2% |
| 2018 | 12 | -2.52% | -0.892 | -3.3% |
| 2019 | 12 | +0.99% | 0.324 | -2.4% |
| 2020 | 12 | -5.82% | -1.391 | -4.2% |
| 2021 | 12 | +0.86% | 0.414 | -1.8% |
| 2022 | 12 | -1.43% | -0.429 | -3.0% |
| 2023 | 12 | -3.69% | -1.384 | -4.2% |
| 2024 | 12 | -1.41% | -0.630 | -2.9% |
| 2025 | 12 | -3.20% | -1.577 | -3.4% |
| 2026 | 11 | +5.01% | 1.948 | -1.4% |

Ten of twenty calendar years were positive, but all three multi-year
sub-periods had negative net CAGR and none met the pre-registered gate.
The worst calendar year was 2008 (-8.25%), consistent with a carry-unwind
episode, but losses were not confined to that year.

## 6. Per-currency gross contribution (diagnostic only)

| Currency | Average weight | Gross contribution (annualized) | Carry contribution (annualized) | Gross contribution Sharpe |
|---|---:|---:|---:|---:|
| AUD | +0.183 | +0.67% | +0.38% | 0.24 |
| NZD | +0.207 | +0.13% | +0.38% | 0.04 |
| CAD | +0.017 | +0.03% | -0.05% | 0.02 |
| CHF | -0.238 | -0.23% | +0.37% | -0.09 |
| SEK | -0.206 | +0.34% | +0.19% | 0.14 |
| NOK | +0.038 | -0.10% | +0.01% | -0.07 |

These are post-hoc diagnostics and are not used to propose a modified rule.
AUD and NZD were the most frequently long; CHF and SEK were the most
frequently short. The ranking earned positive average carry contribution,
but spot losses and the gross-to-net cost drag dominated the net result.

## 7. Selection, overlap and multiple-testing disclosure

This was the **fifth** pre-registered lab hypothesis in the December 2026
research programme, after four rejected tests. The 2007-2026 calendar period
overlaps earlier TSMOM and ETF labs in calendar time, but those studies used
EURUSD, GBPUSD, USDJPY, gold and US ETFs. The six currencies here (AUD, NZD,
CAD, CHF, SEK, NOK) were not used in any prior lab or official trial, and no
FX carry result had been produced after the earlier FRED data failure.

The rule, universe, period and gates were fixed in the pre-registration before
any returns or rate ranks were inspected. The holdout is now spent: no
re-tuning of the carry ranking, top/bottom count, universe, swap haircut or
cost assumptions on this sample is permitted. The result remains a
signal-validation test on Yahoo FX proxies and BIS policy rates, not a broker
execution record.

## 8. Limitations

- Yahoo FX daily spot bars are indicative proxies, not MT5 bid/ask ticks; the
  result is not a live or broker-executable track record.
- Carry accrual uses policy-rate differentials with a uniform 1.5% annual
  gross swap haircut; actual retail swap charges vary by broker, pair, side
  and rollover calendar.
- One-way costs are assumptions (2.5-10 bps depending on currency); no direct
  retail execution data exists for these six pairs in the project.
- The six-currency universe excludes EUR, GBP and JPY and is not the full G10
  carry factor.
- The sample overlaps crisis and negative-rate regimes; a longer history or
  different universe might behave differently, but changing those now would be
  post-hoc re-tuning.
- This was the fifth pre-registered lab test; multiple-testing risk remains
  even though the hypothesis failed decisively and no promotion is possible.

## 9. Decision and consequences

Under the pre-registered decision rule, **any failed gate rejects the
hypothesis**. Therefore:

1. Do not promote this rule to paper/live or add it to the official registry.
2. Do not re-tune the universe, ranking, costs, haircut or gates on the
   2007-2026 FX/BIS holdout; it is now spent.
3. Do not open a forward trial for this rule. The six-currency FX carry family
   is closed for this research cycle.
4. `config.json` is unchanged; funded size remains `0.00`; live remains
   disabled; official status remains 0 passed / 5 failed / 1 pending
   (`trial1`, frozen until its 2027-01-27 23:59 UTC evaluation opening).
5. No frozen source file was changed; the frozen digest remains
   `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.

## 10. Reproduction and verification

```powershell
python -m pytest tests/test_lab_fxcarry.py -q
python scripts/lab_fxcarry.py coverage --out state/lab_fxcarry/coverage.json
python scripts/lab_fxcarry.py holdout --out state/lab_fxcarry/holdout_2026-12-26.json
```

The holdout command was run once after the pre-registration commit was pushed.
Results are deterministic given the raw JSON and BIS files whose SHA-256
hashes are listed above. Targeted lab tests: **12 passed**. Full suite:
**873 passed**. Secret audit, frozen path/config/trial diff checks, the
pending-`trial1` refusal check and `git diff --check` are reported with the
results commit.
