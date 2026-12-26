# Six-currency G10-ex-majors FX carry - pre-registration (2026-12-26)

Status: **PRE-REGISTERED before the 2007-2026 FX/BIS carry holdout was
evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Four prior pre-registered lab hypotheses were evaluated once each and all
failed at least one frozen gate:

- daily 63-bar time-series momentum on gold and three FX majors (2005-2017);
- 12-1 cross-sectional ETF momentum (2006-2017);
- low-volatility sector rotation (2000-2017);
- 200-day trend-filtered cross-sectional ETF momentum (2018-2026).

An earlier FX-carry attempt in the 2026-12-22 cycle could not obtain rate data
because FRED timed out and DNS failed; no carry data was obtained, no carry
result exists, and no carry hypothesis is in the official trial registry.

This study tests a different, economically motivated mechanism: the **FX carry
trade** - long currencies with higher central-bank policy rates and short
currencies with lower policy rates, while accepting the risk of abrupt
unwinding/crash periods. The hypothesis is deliberately simple and falsifiable:

> Over the untouched 2007-2026 daily history of six G10-ex-majors currencies
> versus USD, a monthly dollar-neutral rule that is long the two highest
> BIS-policy-rate currencies and short the two lowest (equal weights) has
> positive net return after turnover and a conservative retail swap haircut,
> adequate statistical support, controlled drawdown, and adds risk-adjusted
> value versus an equal-weight long basket of the same currencies.

Motivation and prior literature (metadata verified via Crossref/OpenAlex and
NBER working-paper pages; full texts were not retrieved and no third-party code
was copied):

- Lustig, Roussanov & Verdelhan (2011), "Common Risk Factors in Currency
  Markets", *Review of Financial Studies* 24(11), 3731-3777,
  DOI `10.1093/rfs/hhr068`; NBER WP 14082.
- Menkhoff, Sarno, Schmeling & Schrimpf (2012), "Carry Trades and Global
  Foreign Exchange Volatility", *Journal of Finance* 67(2), 681-718,
  DOI `10.1111/j.1540-6261.2012.01728.x`.
- Burnside, Eichenbaum, Kleshchelski & Rebelo (2011), "Do Peso Problems Explain
  the Returns to the Carry Trade?", *Review of Financial Studies* 24(3),
  853-891, DOI `10.1093/rfs/hhq138`; NBER WP 14054.
- Brunnermeier, Nagel & Pedersen (2008), "Carry Trades and Currency Crashes",
  *NBER Macroeconomics Annual* 23(1), 313-348, DOI `10.1086/593088`;
  NBER WP 14473.
- Koijen, Moskowitz, Pedersen & Vrugt (2018), "Carry", *Journal of Financial
  Economics* 127(2), 197-225, DOI `10.1016/j.jfineco.2017.11.002`; NBER WP
  19325.

These citations motivate the carry mechanism and its known crash/risk
interpretation; they are not evidence that this specific retail-cost rule is
profitable. The rule, universe, period and gates below were fixed before any
returns, rate ranks or strategy results were computed.

## 2. Universe and data

### 2.1 Spot FX

Primary holdout source: Yahoo Finance daily chart JSON, fetched with a browser
user-agent and stored under git-ignored `state/lab_fxcarry/raw/`. The raw JSON
files and the BIS archive were downloaded before this document was written;
only coverage metadata (bar counts, date ranges, timestamps, SHA-256) and
non-missingness/gap diagnostics were inspected. No FX returns, rate ranks or
strategy results were computed before this pre-registration was committed and
pushed.

| Currency | Yahoo ticker | Quote convention | Bars | First | Last | Raw SHA-256 |
|---|---|---|---:|---|---|---|
| AUD | `AUDUSD=X` | USD per AUD (not inverted) | 5,361 | 2006-05-16 | 2026-12-24 | `23ca74cbb1fcfa69e37bcdcd4142e8372df208e5128e4e59d4f730d08b90f8af` |
| NZD | `NZDUSD=X` | USD per NZD (not inverted) | 5,458 | 2006-01-02 | 2026-12-24 | `eef82e9d869324bd5070e940e42df5e1706837a2d31784a546ac3019b6bbf47b` |
| CAD | `USDCAD=X` | CAD per USD (inverted) | 5,457 | 2006-01-02 | 2026-12-24 | `6f1cec05cf47e05a43c002ac69988f43ccfe147d486ee108389eba9e22a9cd1d` |
| CHF | `USDCHF=X` | CHF per USD (inverted) | 5,455 | 2006-01-02 | 2026-12-24 | `b7dde2340eae6edc1ce4f6edb08a2d883664ab0b156cbdf53a0553c74c85a99f` |
| SEK | `USDSEK=X` | SEK per USD (inverted) | 5,441 | 2006-01-02 | 2026-12-24 | `82d697966417169d6ad3ab666e842c11ca82f91d9f64e2c0dbe11f7d5d244c51` |
| NOK | `USDNOK=X` | NOK per USD (inverted) | 5,441 | 2006-01-02 | 2026-12-24 | `e732d4d910c304f230c4a422272ee4d51a56e7993a7f64e11efe9cd6ceaf9ee6` |

- Common intersection: **5,342 trading days**, 2006-05-16 to 2026-12-24.
- Panel SHA-256 (open and close frames): `33abde005a14b9b7154afea9ebc01d909bdfc8e45b383d312f39544a4fdf381c`.
- Timestamps use the same London trading-date normalization as the prior FX
  lab: Yahoo's 23:00 UTC summer timestamps are shifted to the next London
  date, weekends are dropped, duplicate dates keep the last row.
- Rows with missing or non-positive open/close are dropped. Common dates are
  the intersection across all six pairs.
- 2006 is used only as a buffer so the first evaluated holding month can start
  in January 2007; performance is never counted before 2007.

### 2.2 Policy rates

Primary rate source: BIS central-bank policy rates bulk archive
`https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip`
(`WS_CBPOL_csv_flat.zip`, SHA-256
`396cb827a9e1053ff80005ce780bf27ad44d392096eda0e6c038bfe4e3b71873`),
parsed from `WS_CBPOL_csv_flat.csv` using `REF_AREA:Reference area`,
`TIME_PERIOD:Time period or range` and `OBS_VALUE:Observation Value`.

| Currency | BIS reference area | Observations | First | Last |
|---|---|---:|---|---|
| AUD | `AU: Australia` | 13,070 | 1976-04-01 | 2026-12-17 |
| NZD | `NZ: New Zealand` | 12,561 | 1985-01-01 | 2026-12-18 |
| CAD | `CA: Canada` | 17,503 | 1960-07-01 | 2026-12-18 |
| CHF | `CH: Switzerland` | 21,359 | 1946-01-01 | 2026-12-21 |
| SEK | `SE: Sweden` | 20,924 | 1946-01-01 | 2026-12-21 |
| NOK | `NO: Norway` | 10,507 | 1986-03-01 | 2026-12-16 |
| USD | `US: United States` | 26,472 | 1954-07-01 | 2026-12-21 |

Policy rates are percent per year. At a month-end signal date, the signal uses
the latest finite BIS observation dated **on or before** that date. No future
observations are used. If a required rate has no observation within 45 calendar
days before the signal date, the month is treated as missing data (see rule
step 8). Within 2007-2026, the maximum observed gap between consecutive BIS
dates for each area is 9 calendar days or less.

## 3. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common FX trading date** of month `t`.
2. For each currency `c` in AUD, NZD, CAD, CHF, SEK, NOK, USD, fetch the latest
   finite BIS policy rate on or before `t_sig`; require it to be no older than
   45 calendar days.
3. Sort the six non-USD currencies by `(-policy_rate, currency_code)` using
   ascending lexical order, so higher rates rank first and exact ties are
   ordered alphabetically (AUD, CAD, CHF, NOK, NZD, SEK).
4. Target weights: long the **two highest-yielding** currencies at `+0.25`
   each; short the **two lowest-yielding** currencies at `-0.25` each; the
   middle two are flat (`0.0`). Gross FX exposure is 1.0 and net FX exposure is
   0.0. There is no volatility scaling, carry threshold, trend filter or
   discretion.
5. Execute at the **open of the next common trading date** after `t_sig`
   (normally the first trading day of month `t+1`). Exit at the open of the
   first common trading date of month `t+2` (the next monthly rebalance).
6. Convert every pair to **USD per one unit of foreign currency**:
   `S = quote` for AUDUSD and NZDUSD; `S = 1 / quote` for USDCAD, USDCHF,
   USDSEK and USDNOK. Spot return over the holding month is
   `S_exit / S_entry - 1`.
7. Carry accrual for currency `c` is
   `((r_c - r_USD) / 100) * (calendar_days / 365)`, where `r` is the latest
   BIS policy rate in percent at `t_sig` and `calendar_days` is the number of
   calendar days from entry open date to exit open date. Currency asset return
   is `spot return + carry accrual`. Portfolio gross return is
   `sum(weight_c * asset_return_c)`.
8. If any of the seven required rates is missing or older than 45 calendar
   days at `t_sig`, all target weights are `0.0` for that month (cash, 0%
   return), closing any previous book at entry and paying the resulting
   turnover cost. No synthetic or interpolated rate is invented.
9. Costs and swap haircut:
   - one-way turnover cost per currency in basis points of notional:
     AUD `2.5`, NZD `3.0`, CAD `2.5`, CHF `2.5`, SEK `10.0`, NOK `10.0`;
   - turnover is measured against end-of-previous-month drifted weights
     `w_c * (1 + asset_return_c) / (1 + gross_return)` (or `0` before the
     first evaluated month), then the book is reset to target;
   - a separate conservative retail swap haircut of **1.5% per year on gross
     exposure** is charged as `0.015 * gross_weight * calendar_days / 365` to
     account for broker swap spreads/financing frictions not captured by the
     policy-rate differential;
   - net monthly return = gross return - turnover cost - swap haircut;
   - cash earns 0% and there are no taxes or market-impact terms.
10. The first evaluated holding month is the first month whose entry date is
    on or after **2007-01-01** (signal at the last common date of December 2006,
    entry at the first common open of January 2007). The last evaluated month
    is the last complete holding period available in the data (a final
    unfinished month is not counted).

The implementation is `scripts/lab_fxcarry.py` (`simulate` with
`mode="carry"`, `side_n=2`; `evaluate` fixes the gates and stress assumptions).
Tests are in `tests/test_lab_fxcarry.py`.

## 4. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, period, ranking, top/bottom
count, cost, haircut, sub-period or gate may be changed after seeing holdout
results. Additive diagnostics (gross metrics, cost x2 stress, equal-weight
benchmark, bootstrap interval, sub-periods, yearly metrics, per-currency
contributions, cash months) are reported, but only the pre-specified primary
rule can satisfy the gates.

Required gates (all must pass):

1. At least **180** monthly observations after the 2007 start.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12))
   >= **0.50**.
4. t-stat of the mean monthly net return >= **2.0**.
5. 95% circular block-bootstrap CI for mean monthly net return has lower bound
   **> 0** (block 6 months, 5,000 resamples, seed 42).
6. Max drawdown no worse than **-20%**.
7. Positive net CAGR in at least **2 of 3** sub-periods by entry date:
   2007-2013, 2014-2019, 2020-2026.
8. Cost-stress net CAGR > 0, where stress doubles all one-way costs (turnover
   and swap haircut x2, i.e. 3.0% per year swap haircut).
9. Sharpe exceeds the equal-weight monthly-rebalanced long basket of all six
   currencies versus USD over the exact same months and same base cost
   assumptions.
10. Max drawdown is no worse than the same equal-weight long basket over the
    exact same months.

The equal-weight benchmark holds all six foreign currencies at `1/6` each
(fully long foreign currencies versus USD), rebalanced monthly with the same
one-way costs and 1.5% annual swap haircut. It is diagnostic and gate 9/10
reference only.

## 5. Decision rule

- **All gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-26, pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`. It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the later forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** the hypothesis is rejected for this holdout. Record the
  negative result; do not re-tune on the holdout; do not promote; do not open
  a forward trial. The six-currency FX carry family is then closed for this
  research cycle.

## 6. Multiple-testing, overlap and limitations disclosure

This is the **fifth** pre-registered lab hypothesis in the December 2026
research programme, after four rejected tests. The 2007-2026 calendar period
partially overlaps the earlier TSMOM holdout (2005-2017) and ETF holdouts
(2006-2017, 2018-2026), but those studies used EURUSD, GBPUSD, USDJPY, gold and
US ETFs. The six currencies here (AUD, NZD, CAD, CHF, SEK, NOK) were not used
in any prior lab or official trial, and no FX carry rule was evaluated before.
The prior FRED carry attempt did not obtain usable data and produced no result,
so this is the first carry holdout. No prices, returns, rate ranks or strategy
results were inspected before this document was committed and pushed.

Limitations fixed in advance:

- Yahoo FX spot bars are indicative daily proxy data, not MT5 bid/ask ticks;
  this is signal validation, not a broker-executable track record.
- Policy-rate differential accrual is an approximation to actual broker swap
  credits/charges; the uniform 1.5% annual gross haircut is a conservative
  assumption, not a broker execution record.
- One-way costs are assumptions (higher for SEK/NOK) and may under- or
  overstate live execution costs; cost x2 stress and gate 8 test sensitivity.
- The six-currency universe excludes EUR, GBP and JPY to avoid reusing the
  instruments from the prior TSMOM holdout; it is not the full G10 carry factor.
- Carry returns can suffer sharp crashes and regime shifts; the drawdown,
  sub-period, bootstrap, t-stat and benchmark gates are required because
  multiple hypotheses have been tested.
- If any policy rate is stale or missing, the rule moves to cash by design;
  no interpolation or forward-fill beyond 45 days is allowed.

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
python -m pytest tests/test_lab_fxcarry.py -q
python scripts/lab_fxcarry.py coverage --out state/lab_fxcarry/coverage.json
python scripts/lab_fxcarry.py holdout --out state/lab_fxcarry/holdout_2026-12-26.json
```

The holdout command must be run only after this document and the module are
committed and pushed. The results report records the panel SHA-256, raw source
hashes, pre-registration commit, metrics and gate outcomes.
