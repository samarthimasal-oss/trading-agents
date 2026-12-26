# Multi-asset long-short volatility-scaled trend - pre-registration (2026-12-26)

Status: **PRE-REGISTERED on `main` before the 2009-2026 multi-asset ETF
holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Seven prior pre-registered lab hypotheses in the December 2026 research
programme were evaluated once each and all failed at least one frozen gate:

1. daily 63-bar time-series momentum on gold and three FX majors (2005-2017);
2. 12-1 cross-sectional ETF momentum across nine asset-class ETFs (2006-2017);
3. low-volatility sector rotation across nine US sector SPDRs (2000-2017);
4. 200-day trend-filtered cross-sectional ETF momentum on nine asset-class
   ETFs (2018-2026);
5. six-currency G10-ex-majors policy-rate FX carry (2007-2026);
6. volatility-scaled developed-country ETF trend (2001-2026);
7. volatility-scaled commodity breakout-retest (2012-2026).

No strategy was promoted and no forward trial was opened. The commodity
breakout-retest, country-ETF trend, low-volatility sector rotation,
cross-sectional ETF momentum, six-currency FX carry and `tsmom-d1` families are
closed for this cycle and are not re-tuned or reopened here.

This study tests **one** mechanical strategy on a fresh, diversified universe
of 25 US-listed ETFs. It is motivated by the primary trend-following and
volatility-management literature, but does not copy any third-party rule or
code:

> Over the untouched 2009-2026 daily history of 25 US-listed ETFs spanning
> credit, rates, real assets, US industries and broad equity styles, a monthly
> long-short multi-horizon time-series trend rule with inverse-volatility
> sizing and a 10% annualized ex-ante portfolio volatility target has positive
> net return after 10 bps one-way costs and 50 bps annual short-borrow costs,
> adequate risk-adjusted return, controlled drawdown, survives doubled costs,
> and adds risk-adjusted value versus an equal-weight monthly-rebalanced
> long-only basket of the same 25 instruments.

The new elements relative to the rejected labs are: (a) a genuinely fresh
25-ETF universe not used in any prior lab or official trial; (b) a **long-short**
book rather than long-only; (c) a multi-horizon trend score averaging 1-, 3-
and 12-month time-series momentum; and (d) inverse-volatility risk weights
with an explicit ex-ante portfolio volatility target and short-borrow cost.
The rule is fixed below before any holdout returns are computed.

### Research basis and references

Bibliographic metadata was verified on 2026-12-26 via Crossref, OpenAlex and
Semantic Scholar. Abstracts were verified where noted; full texts were not
retrieved (publisher, SSRN and NBER full-text requests returned access
errors), and no third-party code was copied.

- Moskowitz, Ooi & Pedersen (2012), "Time series momentum", *Journal of
  Financial Economics* 104(2), 228-250, DOI `10.1016/j.jfineco.2011.11.003`.
  Crossref metadata and abstract verified: documents time-series momentum in
  58 liquid equity-index, currency, commodity and bond futures at 1-12 month
  horizons, partial reversal at longer horizons, and a diversified portfolio
  with substantial abnormal returns, little standard-factor exposure and
  strong performance in extreme markets.
- Hurst, Ooi & Pedersen (2017), "A Century of Evidence on Trend-Following
  Investing", *The Journal of Portfolio Management* 44(1), 15-29, DOI
  `10.3905/jpm.2017.44.1.015`. Crossref metadata and abstract verified:
  reports positive average trend-following returns in each decade since 1880
  and in 8 of 10 large crisis periods.
- Harvey, Hoyle, Korgaonkar, Rattray, Sargaison & Van Hemert (2018), "The
  Impact of Volatility Targeting", *The Journal of Portfolio Management*
  45(1), 14-33, DOI `10.3905/jpm.2018.45.1.014`. Crossref metadata and
  abstract verified: volatility targeting raises Sharpe mainly for equity and
  credit risk assets and reduces extreme returns across asset classes.
- Daniel & Moskowitz (2016), "Momentum crashes", *Journal of Financial
  Economics* 122(2), 221-247, DOI `10.1016/j.jfineco.2015.12.002`. Crossref
  metadata and abstract verified: momentum crashes are partly forecastable
  and a dynamic strategy roughly doubles alpha and Sharpe.
- Barroso & Santa-Clara (2015), "Momentum has its moments", *Journal of
  Financial Economics* 116(1), 111-120, DOI `10.1016/j.jfineco.2014.11.010`.
  Crossref metadata verified; abstract not retrieved.
- Kim, Tse & Wald (2016), "Time series momentum and volatility scaling",
  *Journal of Financial Markets* 30, 103-124, DOI
  `10.1016/j.finmar.2016.05.003`. Crossref metadata verified; abstract not
  retrieved.
- Lempérière, Deremble, Seager, Potters & Bouchaud (2014), "Two centuries of
  trend following", *The Journal of Investment Strategies* 3(3), 41-61, DOI
  `10.21314/jois.2014.043`. Crossref metadata verified; abstract not
  retrieved.
- Baltas & Kosowski (2011), "Momentum Strategies in Futures Markets and
  Trend-following Funds", SSRN DOI `10.2139/ssrn.1968996`. Crossref metadata
  verified; abstract not retrieved.

These references motivate diversified trend following, volatility scaling and
drawdown control; they are not evidence that this specific 25-ETF retail-cost
long-short rule is profitable. The exact rule below is self-contained and was
fixed before any holdout returns were computed.

## 2. Gate rubric disclosure

To avoid data snooping, **no prior lab's gates or results were changed**; the
seven spent tests remain rejected exactly as recorded. For this new, untouched
holdout only, the same lean **six-gate** pass/fail rubric used for the seventh
lab is pre-registered below. Four diagnostics from the earlier ten-gate rubric
(t-stat >= 2, bootstrap CI lower bound > 0, positive sub-periods >= 2 of 3, and
benchmark drawdown comparison) are **not** pass/fail gates here, but are still
computed and reported. Fewer gates increase false-positive risk; this is
disclosed and does not justify live promotion.

## 3. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, fetched with a browser
user-agent and stored under git-ignored `state/lab_multitrend/raw/`. The raw
JSON files were downloaded before this document was written; only coverage
metadata (bar counts, date ranges, timestamps, file sizes and SHA-256) was
inspected. A broader candidate list of US-listed ETFs was fetched for coverage
screening; the 25-symbol universe below was fixed ex ante based on long common
history and economic diversification before any returns, trend signals,
volatility scales or strategy results were computed.

The universe is 25 US-listed ETFs not used in any prior project lab or
official trial:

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

- Common intersection: **4,784 trading days**, 2007-12-19 to 2026-12-24.
- Panel SHA-256 (adjusted open/close frames):
  `7f7ce7076ae046ea309b429014b944b87788264b40276430c29f2640439d9af4`.
- Timestamps are US session dates; no timezone shift is applied. Weekend rows
  are dropped and duplicate dates keep the last row.
- Yahoo's `adjclose` is the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns are total returns.
- Rows with missing or non-positive open, close or adjusted close are dropped.
  Common dates are the intersection across all 25 instruments.
- Data before 2009 is used only for indicator and warm-up history; no
  performance before 2009 is counted. The raw fetch starts at 1990-01-01, well
  before the first Yahoo bar (1999-03-10 for QQQ), so the fetch window is
  deterministic.

## 4. Exact frozen rule

For each calendar month `t`:

1. Let `t_sig` be the **last common trading day** of month `t`. All signals use
   adjusted closes through `t_sig` only.
2. For each symbol `i`, compute total returns over the 21-, 63- and 252-trading-
   day lookbacks ending at `t_sig`:
   `r_L = close[t_sig] / close[t_sig - L] - 1` for `L in {21, 63, 252}`.
   If any lookback price is unavailable or non-positive, the symbol is
   ineligible for the month.
3. Trend score: `s_i = (sign(r_21) + sign(r_63) + sign(r_252)) / 3`, where
   `sign(x) = +1` if `x > 0`, `-1` if `x < 0`, and `0` if `x = 0`.
4. Trailing annualized volatility `sigma_i`: sample standard deviation
   (`ddof=1`) of daily simple returns over the 63 trading days ending at
   `t_sig`, multiplied by `sqrt(252)`. If unavailable or non-positive, the
   symbol is ineligible.
5. Raw risk weight: `u_i = s_i / sigma_i` for eligible symbols. If
   `sum_i |u_i| <= 0`, target weights are 0 (cash). Otherwise normalize
   `v_i = u_i / sum_j |u_j|`, so `sum_i |v_i| = 1`.
6. Ex-ante portfolio volatility `sigma_p`: sample standard deviation
   (`ddof=1`) of the daily returns of the normalized book
   `sum_i v_i * r_{i,t}` over the same 63 trading days ending at `t_sig`,
   multiplied by `sqrt(252)`. If unavailable or non-positive, target weights
   are 0 and positions are cleared fail-closed.
7. Scale `k = min(1.0, 0.10 / sigma_p)` and target weight `w_i = k * v_i`.
   Gross exposure `sum_i |w_i| = k <= 1.0`; no leverage above 100%. Assets
   with positive `s_i` are long, assets with negative `s_i` are short, and
   assets with `s_i = 0` receive zero weight. The remaining `1 - sum_i |w_i|`
   is cash earning 0%.
8. **Execution and costs.** Execute at the open of the next common trading
   date after `t_sig` and hold for one month, exiting at the open after the
   next month-end signal. Rebalance monthly. Charge **10 bps one-way** on
   turnover against end-of-month drifted weights
   `w_i^{drift} = w_i^{prev} * (1 + r_i^{hold}) / (1 + gross_return)` (or zero
   before the first evaluated month), where `r_i^{hold}` is the open-to-open
   return over the holding period. Charge **50 bps per year** on short
   notional, accrued over the holding period:
   `sum_{w_i < 0} (-w_i) * 0.005 * holding_days / 252`. Cost stress doubles
   both to **20 bps one-way** and **100 bps annual short borrow**. Cash earns
   0%; no taxes or separate commissions.
9. **Warm-up and start.** Warm-up is `max(21, 63, 252) = 252` common bars. The
   first evaluated month is the first month-end signal with signal index
   `>= 252` and entry date on or after **2009-01-01**; the last evaluated month
   is the last complete holding period available in the data. An unfinished
   final month is not counted.

The implementation is `scripts/lab_multitrend.py` (`simulate` with
`mode="primary"`; `evaluate` fixes the gates and stress assumptions). Tests
are in `tests/test_lab_multitrend.py`.

The equal-weight benchmark holds all 25 instruments at `1/25` each, rebalanced
monthly at the same next-open dates with the same 10 bps one-way turnover cost
and no borrow cost. It is diagnostic and gate 6 reference only.

## 5. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, period, lookback, volatility
window, target volatility, leverage cap, cost, borrow assumption, sub-period or
gate may be changed after seeing holdout results. Additive diagnostics (gross
metrics, cost x2 stress, equal-weight benchmark, t-stat, bootstrap interval,
sub-periods, yearly metrics, per-instrument contributions, average weights,
cash months, active assets, long/short counts, average scale, holding days) are
reported, but only the pre-specified primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **180** monthly observations after the 2009 start.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean monthly net return / monthly SD x sqrt(12)) >= **0.50**.
4. Max drawdown no worse than **-20%**.
5. Cost-stress net CAGR > 0, where stress doubles the one-way cost to
   **20 bps** and the annual short borrow to **100 bps**.
6. Sharpe exceeds the equal-weight monthly-rebalanced long-only basket of all
   25 instruments over the exact same months and same base 10 bps costs.

Diagnostics reported but not pass/fail gates: t-stat of mean monthly net
return, 95% circular block-bootstrap CI (block 6 months, 5,000 resamples, seed
42), positive sub-periods (2009-2014, 2015-2020, 2021-2026), benchmark max
drawdown, gross metrics, cost x2 metrics, yearly returns and per-instrument
gross contributions.

## 6. Decision rule

- **All six gates pass:** the rule earns a fresh forward shadow trial on data
  strictly after 2026-12-26, pre-registered separately in non-frozen lab docs
  while the official registry is frozen by pending `trial1`. It still does not
  change `config.json`, funded size, or live trading. Final promotion requires
  the later forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** the hypothesis is rejected for this holdout. Record the
  negative result; do not re-tune on the holdout; do not promote; do not open
  a forward trial. The multi-asset long-short trend family is then closed for
  this research cycle.

## 7. Multiple-testing, overlap and limitations disclosure

This is the **eighth** pre-registered lab hypothesis in the December 2026
research programme, after seven rejected tests. The 2009-2026 calendar period
overlaps earlier holdouts in calendar time and shares macro regimes (global
financial crisis, 2011 euro crisis, 2015-2016 commodity/EM slowdown, 2020
COVID shock, 2022 inflation shock). However, none of the 25 ETFs (LQD, HYG,
EMB, TIP, MUB, MBB, RWX, IGF, GII, XBI, XOP, KRE, ITB, SMH, XME, XRT, IYT,
ITA, XPH, QQQ, IWF, IWD, IJR, VEA, VWO) was used in any prior lab or official
trial; prior ETF universes were nine US asset-class ETFs, nine US sector
SPDRs, twelve developed-country ETFs and twelve commodity ETFs/ETNs. The
design is informed by trend-following and volatility-management literature and
by the fact that earlier unmanaged momentum rules breached drawdown gates; it
was not selected by inspecting these 25 ETFs' returns. No returns, trend
signals, volatility scales or strategy results for these 25 ETFs were
inspected before this document was committed and pushed on `main`. Multiple
testing still raises false-positive risk, and this lab uses fewer gates than
the earliest labs; the Sharpe, drawdown, cost-stress and benchmark gates are
required for that reason.

Limitations fixed in advance:

- ETFs are US-listed proxies, not MT5 CFD bid/ask ticks or futures; this is
  signal validation, not a broker-executable track record.
- The long-short book shorts ETFs; live implementation may face borrow
  availability, locate fees, dividend/borrow nuances and short-sale
  restrictions. The 50 bps annual borrow assumption is a fixed proxy, not a
  security-specific borrow quote; cost x2 tests sensitivity.
- ETF adjusted prices include distributions and splits but not separate
  financing, taxes or market impact. The 10 bps one-way cost assumption may
  under- or overstate live execution costs, especially for smaller industry
  ETFs; cost x2 tests sensitivity.
- The universe is 25 long-lived surviving funds; it excludes other ETFs and has
  inherent selection/survivorship considerations.
- Monthly rebalancing and next-open execution are modeled; intraday gaps and
  market impact are not. Cash earns 0%.
- The strategy is long-short with gross exposure capped at 100%, so net
  exposure can be negative and the book can have negative market beta; the
  equal-weight benchmark is long-only, so gate 6 compares risk-adjusted
  returns of different market exposures.
- Eight pre-registered hypotheses have now been tested; the probability that at
  least one passes by chance is non-trivial, so no live promotion follows from
  a holdout pass.

## 8. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL or the
  official trial registry.
- No change to `config.json`, funded size, or live permissions.
- No claim that this is a validated live edge; a forward trial is still
  required even if the holdout passes.
- No re-use of any spent holdout for parameter selection or re-tuning.
- No retroactive removal of gates from any prior lab; the simplified six-gate
  rubric applies only to this new pre-registered test.
- No copying of third-party code; only standard public data and the existing
  project's non-frozen lab helpers are used.

## 9. Reproduction

```powershell
python -m pytest tests/test_lab_multitrend.py -q
python scripts/lab_multitrend.py coverage --out state/lab_multitrend/coverage.json
python scripts/lab_multitrend.py holdout --out state/lab_multitrend/holdout_2026-12-26.json
```

The holdout command must be run only after this document, the module and the
tests are committed and pushed to `main`. The results report records the panel
SHA-256, raw source hashes, pre-registration commit, metrics and gate outcomes.
