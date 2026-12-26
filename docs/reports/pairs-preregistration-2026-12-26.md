# Relative-value pairs mean reversion on industry ETFs - pre-registration (2026-12-26)

Status: **PRE-REGISTERED on `main` before the 2008-2026 industry-ETF pairs
holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Eight prior pre-registered lab hypotheses in the December 2026 research
programme were evaluated once each and all failed at least one frozen gate:

1. daily 63-bar time-series momentum on gold and three FX majors (2005-2017);
2. 12-1 cross-sectional ETF momentum across nine asset-class ETFs (2006-2017);
3. low-volatility sector rotation across nine US sector SPDRs (2000-2017);
4. 200-day trend-filtered cross-sectional ETF momentum on nine asset-class
   ETFs (2018-2026);
5. six-currency G10-ex-majors policy-rate FX carry (2007-2026);
6. volatility-scaled developed-country ETF trend (2001-2026);
7. volatility-scaled commodity breakout-retest (2012-2026);
8. multi-asset long-short volatility-scaled trend on 25 US-listed ETFs
   (2009-2026).

No strategy was promoted and no forward trial was opened. The commodity
breakout-retest, country-ETF trend, low-volatility sector rotation,
cross-sectional ETF momentum, six-currency FX carry, `tsmom-d1` and
multi-asset long-short trend families are closed for this cycle and are not
re-tuned or reopened here.

This study tests **one** mechanical strategy on a fresh universe of nine
US-listed industry ETFs. It is motivated by the relative-value pairs-trading
and short-term reversal literature, but does not copy any third-party rule or
code:

> Over the untouched 2008-2026 daily history of nine US-listed industry ETFs
> (banks, homebuilders, semiconductors, biotechnology, medical devices,
> broker-dealers, insurance, telecommunications and oil & gas equipment &
> services), a weekly dollar-neutral relative-value pairs rule that selects the
> five most correlated pairs over trailing 252-day returns and trades the
> z-score of each pair's log price ratio over trailing 63 days at a +/-2.0
> threshold has positive net return after 10 bps one-way costs and 50 bps
> annual short-borrow costs, adequate risk-adjusted return, controlled
> drawdown, survives doubled costs, and adds risk-adjusted value versus an
> equal-weight weekly-rebalanced long-only basket of the same nine
> instruments.

The new elements relative to the rejected labs are: (a) a genuinely fresh
nine-ETF industry universe not used in any prior lab or official trial; (b) a
**relative-value long-short pairs** rule rather than time-series trend,
cross-sectional momentum, low-volatility rotation or carry; (c) pair formation
by trailing return correlation and trading by the z-score of the log price
ratio; and (d) explicit short-borrow cost and dollar-neutral gross exposure
capped at 100%. The rule is fixed below before any holdout returns are
computed.

### Research basis and references

Bibliographic metadata and abstracts were verified on 2026-12-26 via Crossref
and OpenAlex. Full texts were not retrieved (publisher, SSRN and NBER
full-text requests returned access errors), and no third-party code was
copied.

- Gatev, Goetzmann & Rouwenhorst (2006), "Pairs Trading: Performance of a
  Relative-Value Arbitrage Rule", *Review of Financial Studies* 19(3),
  797-827, DOI `10.1093/rfs/hhj020`. Crossref metadata and OpenAlex abstract
  verified: tests daily US equity pairs from 1962-2002 matched by minimum
  distance between normalized historical prices; a simple rule yields
  average annualized excess returns of up to 11% for self-financing portfolios
  of pairs, typically exceeding conservative transaction-cost estimates;
  bootstrap results suggest the effect differs from previously documented
  reversal profits, and profitability is linked to temporary mispricing of
  close substitutes and a common factor.
- Lehmann (1990), "Fads, Martingales, and Market Efficiency", *Quarterly
  Journal of Economics* 105(1), 1, DOI `10.2307/2937816`. Crossref metadata
  and OpenAlex abstract verified: weekly "winners" and "losers" experience
  sizeable return reversals the next week, reflecting apparent arbitrage
  profits that persist after corrections for bid-ask spreads and plausible
  transaction costs, likely reflecting liquidity provision around large price
  changes.
- Jegadeesh (1990), "Evidence of Predictable Behavior of Security Returns",
  *Journal of Finance* 45(3), 881-898, DOI
  `10.1111/j.1540-6261.1990.tb05110.x`. Crossref metadata and OpenAlex
  abstract verified: negative first-order serial correlation in monthly stock
  returns is highly significant, with positive serial correlation at longer
  lags; extreme decile portfolios formed from one-step-ahead forecasts differ
  by 2.49% per month over 1934-1987.
- Nagel (2012), "Evaporating Liquidity", *Review of Financial Studies* 25(7),
  2005-2039, DOI `10.1093/rfs/hhs066`. Crossref metadata and OpenAlex abstract
  verified: short-term reversal returns can be interpreted as returns from
  liquidity provision, are predictable with the VIX, and expected returns and
  conditional Sharpe ratios spike during financial-market turmoil.
- Avellaneda & Lee (2010), "Statistical arbitrage in the US equities market",
  *Quantitative Finance* 10(7), 761-782, DOI
  `10.1080/14697680903124632`. Crossref metadata and OpenAlex abstract
  verified: PCA- and ETF-residual mean-reversion strategies on US equities
  1997-2007; PCA strategies averaged Sharpe 1.44 over 1997-2007 but only 0.9
  in 2003-2007; ETF-based strategies averaged 1.1 with degradation since 2002,
  and volume-aware ETF signals reached 1.51 in 2003-2007.
- Krauss (2017), "Statistical Arbitrage Pairs Trading Strategies: Review and
  Outlook", *Journal of Economic Surveys* 31(2), 513-545, DOI
  `10.1111/joes.12153`. Crossref metadata and OpenAlex abstract verified:
  surveys pairs-trading frameworks (distance, cointegration, time-series,
  stochastic control and other approaches) and reviews profitability in light
  of market frictions across more than 100 references.
- Do & Faff (2010), "Does Simple Pairs Trading Still Work?", *Financial
  Analysts Journal* 66(4), 83-95, DOI `10.2469/faj.v66.n4.1`. Crossref
  metadata and OpenAlex abstract verified: confirms a continuing downward
  trend in pairs-trading profitability, but finds strong performance during
  periods of prolonged turbulence including the global financial crisis, and
  reports that alternative algorithms enhance profits (22 bps a month for
  bank stocks).

These references motivate relative-value mean reversion and caution that
simple pairs profits may decay and are sensitive to market frictions. They are
not evidence that this specific nine-ETF retail-cost rule is profitable. The
exact rule below is self-contained and was fixed before any holdout returns
were computed.

## 2. Gate rubric disclosure

To avoid data snooping, **no prior lab's gates or results were changed**; the
eight spent tests remain rejected exactly as recorded. For this new, untouched
holdout only, the same lean **six-gate** pass/fail rubric used for the seventh
and eighth labs is pre-registered below. Four diagnostics from the earlier
ten-gate rubric (t-stat >= 2, bootstrap CI lower bound > 0, positive
sub-periods >= 2 of 3, and benchmark drawdown comparison) are **not** pass/fail
gates here, but are still computed and reported. Fewer gates increase
false-positive risk; this is disclosed and does not justify live promotion.

## 3. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, fetched with a browser
user-agent and stored under git-ignored `state/lab_pairs/raw/`. The raw JSON
files were downloaded before this document was written; only coverage
metadata (bar counts, date ranges, timestamps, file sizes and SHA-256) was
inspected. A broader candidate list of 12 US-listed industry ETFs was fetched
for coverage screening (KBE, XHB, XSD, IBB, IHI, IAI, IAK, IYZ, XTL, XES, XAR,
XTN); the nine-symbol universe below was fixed ex ante based on long common
history and industry diversity before any returns, correlations, z-scores or
strategy results were computed. The unused candidate files (XTL, XAR, XTN)
remain only in the git-ignored raw directory and are not loaded by the lab.

The universe is nine US-listed industry ETFs not used in any prior project lab
or official trial:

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

- Common intersection: **5,160 trading days**, 2006-06-22 to 2026-12-24.
- Panel SHA-256 (adjusted open/close frames):
  `7ceca1b8d33dbfba0b352784c1cd32d4db6c241ec175ca2d6649f0dea1e1cdca`.
- Timestamps are US session dates; no timezone shift is applied. Weekend rows
  are dropped and duplicate dates keep the last row.
- Yahoo's `adjclose` is the total-return close. Adjusted open is
  `raw_open * adjclose / raw_close`, so open-to-open returns are total returns.
- Rows with missing or non-positive open, close or adjusted close are dropped.
  Common dates are the intersection across all nine instruments.
- Data before 2008 is used only for indicator and warm-up history; no
  performance before 2008 is counted. The raw fetch starts at 1990-01-01, well
  before the first Yahoo bar (2000-05-26 for IYZ), so the fetch window is
  deterministic.

## 4. Exact frozen rule

For each ISO calendar week `t`:

1. Let `t_sig` be the **last common trading day** of week `t`. All signals use
   adjusted closes through `t_sig` only.
2. **Pair formation.** For each symbol `i`, compute daily simple returns
   `close[d] / close[d-1] - 1` over the trailing **252** trading days ending at
   `t_sig` (253 closes from `t_sig - 252` through `t_sig`). If any price in the
   window is unavailable or non-positive, the symbol is ineligible for the
   week. For every unordered pair `(a, b)` of eligible symbols, compute the
   Pearson correlation of their 252 daily returns. Keep pairs with correlation
   **>= 0.50**, sort by correlation descending with ties broken alphabetically
   by first ticker then second ticker, and select the **top five** pairs.
3. **Pair signal.** For each selected pair `(a, b)`, compute the log price
   ratio `x[d] = ln(close_a[d]) - ln(close_b[d])` over the trailing **63**
   trading-day closes ending at `t_sig` (63 observations). Let `mu` and `sigma`
   be the sample mean and sample standard deviation (`ddof=1`) of `x`. If
   `sigma <= 1e-12` or is unavailable, the pair is inactive. Otherwise
   `z = (x[t_sig] - mu) / sigma`.
   - If `z >= +2.0`: short `a` and long `b`.
   - If `z <= -2.0`: long `a` and short `b`.
   - Otherwise: the pair is flat.
4. **Weights.** Active pairs share **100% gross exposure equally**: each active
   pair receives gross `1 / N_active`, split equally between its two legs, so
   each leg receives `1 / (2 * N_active)` (positive for long, negative for
   short). The book is dollar-neutral (`sum_i w_i = 0`) and gross exposure is
   `sum_i |w_i| = 1.0` whenever at least one pair is active; if no pair is
   active, all weights are zero (cash). No leverage above 100%.
5. **Execution and costs.** Execute at the open of the next common trading
   date after `t_sig` and hold for one week, exiting at the open after the next
   week-end signal. Rebalance weekly. Charge **10 bps one-way** on turnover
   against end-of-week drifted weights
   `w_i^{drift} = w_i^{prev} * (1 + r_i^{hold}) / (1 + gross_return)` (or zero
   before the first evaluated week), where `r_i^{hold}` is the open-to-open
   return over the holding period. Charge **50 bps per year** on short
   notional, accrued over the holding period:
   `sum_{w_i < 0} (-w_i) * 0.005 * holding_days / 252`. Cost stress doubles
   both to **20 bps one-way** and **100 bps annual short borrow**. Cash earns
   0%; no taxes or separate commissions.
6. **Warm-up and start.** Warm-up is `max(252, 63) = 252` common bars. The
   first evaluated week is the first week whose signal index is `>= 252` and
   whose entry open is on or after **2008-01-01**; the last evaluated week is
   the last complete holding period available in the data. An unfinished final
   week is not counted.

The implementation is `scripts/lab_pairs.py` (`simulate` with
`mode="primary"`; `evaluate` fixes the gates and stress assumptions). Tests
are in `tests/test_lab_pairs.py`.

The equal-weight benchmark holds all nine instruments at `1/9` each, rebalanced
weekly at the same next-open dates with the same 10 bps one-way turnover cost
and no borrow cost. It is diagnostic and gate 6 reference only.

## 5. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, period, formation window,
correlation threshold, number of pairs, z-score window, entry threshold, cost,
borrow assumption, sub-period or gate may be changed after seeing holdout
results. Additive diagnostics (gross metrics, cost x2 stress, equal-weight
benchmark, t-stat, bootstrap interval, sub-periods, yearly metrics,
per-instrument contributions, average weights, cash weeks, active assets,
selected/active pairs, holding days) are reported, but only the pre-specified
primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **500** weekly observations after the 2008 start.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean weekly net return / weekly SD x sqrt(52)) >= **0.50**.
4. Max drawdown no worse than **-20%**.
5. Cost-stress net CAGR > 0, where stress doubles the one-way cost to
   **20 bps** and the annual short borrow to **100 bps**.
6. Sharpe exceeds the equal-weight weekly-rebalanced long-only basket of all
   nine instruments over the exact same weeks and same base 10 bps costs.

Diagnostics reported but not pass/fail gates: t-stat of mean weekly net
return, 95% circular block-bootstrap CI (block 8 weeks, 5,000 resamples, seed
42), positive sub-periods (2008-2012, 2013-2018, 2019-2026), benchmark max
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
  a forward trial. The industry-ETF pairs mean-reversion family is then closed
  for this research cycle.

## 7. Multiple-testing, overlap and limitations disclosure

This is the **ninth** pre-registered lab hypothesis in the December 2026
research programme, after eight rejected tests. The 2008-2026 calendar period
overlaps earlier holdouts in calendar time and shares macro regimes (global
financial crisis, 2011 euro crisis, 2015-2016 commodity/EM slowdown, 2020
COVID shock, 2022 inflation shock). However, none of the nine ETFs (KBE, XHB,
XSD, IBB, IHI, IAI, IAK, IYZ, XES) was used in any prior lab or official
trial; prior ETF universes were nine US asset-class ETFs, nine US sector
SPDRs, twelve developed-country ETFs, twelve commodity ETFs/ETNs and 25
multi-asset ETFs. The design is informed by the pairs-trading and reversal
literature and by the fact that earlier unmanaged momentum/trend rules failed
gates; it was not selected by inspecting these nine ETFs' returns. No returns,
correlations, z-scores or strategy results for these nine ETFs were inspected
before this document was committed and pushed on `main`. Multiple testing
still raises false-positive risk, and this lab uses fewer gates than the
earliest labs; the Sharpe, drawdown, cost-stress and benchmark gates are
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
- The universe is nine long-lived surviving funds; it excludes other ETFs and
  has inherent selection/survivorship considerations.
- Weekly rebalancing and next-open execution are modeled; intraday gaps and
  market impact are not. Cash earns 0%.
- Pair selection by trailing correlation can pick unstable or spurious pairs,
  and z-score mean reversion can fail during structural breaks; the 252-day
  formation and 63-day z-score windows are fixed in advance.
- The strategy is dollar-neutral long-short with gross exposure capped at
  100%, so net exposure is zero and the book can have negative market beta; the
  equal-weight benchmark is long-only, so gate 6 compares risk-adjusted
  returns of different market exposures.
- Nine pre-registered hypotheses have now been tested; the probability that at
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
python -m pytest tests/test_lab_pairs.py -q
python scripts/lab_pairs.py coverage --out state/lab_pairs/coverage.json
python scripts/lab_pairs.py holdout --out state/lab_pairs/holdout_2026-12-26.json
```

The holdout command must be run only after this document, the module and the
tests are committed and pushed to `main`. The results report records the panel
SHA-256, raw source hashes, pre-registration commit, metrics and gate outcomes.
