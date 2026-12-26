# Volatility-scaled commodity breakout-retest - pre-registration (2026-12-26)

Status: **PRE-REGISTERED on `main` before the 2012-2026 commodity ETF holdout
was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

Six prior pre-registered lab hypotheses in the December 2026 research
programme were evaluated once each and all failed at least one frozen gate:

1. daily 63-bar time-series momentum on gold and three FX majors (2005-2017);
2. 12-1 cross-sectional ETF momentum across nine asset-class ETFs (2006-2017);
3. low-volatility sector rotation across nine US sector SPDRs (2000-2017);
4. 200-day trend-filtered cross-sectional ETF momentum on nine asset-class
   ETFs (2018-2026);
5. six-currency G10-ex-majors policy-rate FX carry (2007-2026);
6. volatility-scaled developed-country ETF trend (2001-2026).

The first three and the sixth result reports are on `main`; reports for
hypotheses 4 and 5 are on the pushed `simplify/agent-filters` branch. No
strategy was promoted and no forward trial was opened.

This study tests **one** mechanical strategy inspired by breakout, Turtle and
order-block references, but does not copy any third-party rule or code:

> Over the untouched 2012-2026 daily history of twelve US-listed commodity
> ETFs/ETNs, a weekly long-only breakout-retest rule with a 200-day trend
> filter, a 3-ATR trailing stop and a 10% annualized volatility target has
> positive net return after 10 bps one-way costs, adequate risk-adjusted
> return, controlled drawdown, and adds risk-adjusted value versus an
> equal-weight weekly-rebalanced basket of the same twelve instruments.

### Research basis and references

Bibliographic metadata was verified on 2026-12-26 via Crossref and Open
Library; full texts were not retrieved and no third-party code was copied.

- Moskowitz, Ooi & Pedersen (2012), "Time series momentum", *Journal of
  Financial Economics* 104(2), 228-250, DOI `10.1016/j.jfineco.2011.11.003`.
- Hurst, Ooi & Pedersen (2017), "A Century of Evidence on Trend-Following
  Investing", *The Journal of Portfolio Management* 44(1), 15-29, DOI
  `10.3905/jpm.2017.44.1.015`.
- Barroso & Santa-Clara (2015), "Momentum has its moments", *Journal of
  Financial Economics* 116(1), 111-120, DOI `10.1016/j.jfineco.2014.11.010`.
- Daniel & Moskowitz (2016), "Momentum crashes", *Journal of Financial
  Economics* 122(2), 221-247, DOI `10.1016/j.jfineco.2015.12.002`.
- Brock, Lakonishok & LeBaron (1992), "Simple Technical Trading Rules and the
  Stochastic Properties of Stock Returns", *Journal of Finance* 47(5),
  1731-1764, DOI `10.1111/j.1540-6261.1992.tb04681.x`.
- Lo, Mamaysky & Wang (2000), "Foundations of Technical Analysis: Computational
  Algorithms, Statistical Inference, and Empirical Implementation", *Journal
  of Finance* 55(4), 1705-1765, DOI `10.1111/0022-1082.00265`.
- Cont, Kukanov & Stoikov (2014), "The Price Impact of Order Book Events",
  *Journal of Financial Econometrics* 12(1), 47-88, DOI
  `10.1093/jjfinec/nbt003`.
- Faith, Curtis (2007), *Way of the Turtle* (McGraw-Hill); Covel, Michael
  (2007), *The Complete TurtleTrader* (HarperBusiness). Open Library metadata
  verified; full texts not retrieved.

These references motivate trend/breakout following, volatility management and
the study of technical-analysis rules; they are not evidence that this
specific retail-cost ETF rule is profitable. "Order block" is a discretionary
trading concept without a single canonical academic definition; it is not used
directly here. Instead, the rule uses a causal **breakout-retest** proxy:
broken resistance becomes a support level that must be retested and hold
before entry. The ATR trailing stop and volatility scaling are inspired by
Turtle-style risk management, but the exact rule below is self-contained and
was fixed before any holdout returns were computed.

## 2. Gate rubric disclosure (simplified for this new test only)

The 2026-12-26 request asked to remove more gates and test one strategy. To
avoid data snooping, **no prior lab's gates or results were changed**; the six
spent tests remain rejected exactly as recorded. For this new, untouched
holdout only, a lean **six-gate** pass/fail rubric is pre-registered below.
Four gates from the prior ten-gate lab rubric (t-stat >= 2, bootstrap CI lower
bound > 0, positive sub-periods >= 2 of 3, and benchmark drawdown comparison)
are **not** pass/fail gates here, but are still computed and reported as
diagnostics. Fewer gates increase false-positive risk; this is disclosed and
does not justify live promotion.

## 3. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, fetched with a browser
user-agent and stored under git-ignored `state/lab_breakout/raw/`. The raw JSON
files were downloaded before this document was written; only coverage metadata
(bar counts, date ranges, timestamps, SHA-256) was inspected. No returns,
breakout signals, ATR stops, volatility scales or strategy results were
computed before this pre-registration was committed and pushed on `main`.

The universe was fixed ex ante as twelve US-listed commodity ETFs/ETNs. DGL
returned HTTP 404 from Yahoo and was replaced by DBP (precious metals) before
any returns were inspected.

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

- Common intersection: **3,840 trading days**, 2011-09-19 to 2026-12-24.
- Panel SHA-256 (adjusted open/high/low/close frames):
  `bd0da86d9c25eb88e95ef8409615474da961fc5477941fec1bf8ab9301a4fcdd`.
- Timestamps are US session dates; no timezone shift is applied. Weekend rows
  are dropped and duplicate dates keep the last row.
- Yahoo's `adjclose` is the total-return close. Adjusted open, high and low are
  `raw_open/high/low * adjclose / raw_close`, so all four price columns are
  total-return adjusted.
- Rows with missing or non-positive open, high, low, close or adjusted close
  are dropped; rows with high < low are dropped. Common dates are the
  intersection across all twelve instruments.
- Data before 2012 is used only for indicator and warm-up history; no
  performance before 2012 is counted. The raw fetch starts at 2005-01-01, well
  before the first Yahoo bar (2006-04-10 for USO), so the fetch window is
  deterministic.

## 4. Exact frozen rule

For each ISO week `t`:

1. Let `t_sig` be the **last common trading day** of week `t` (normally
   Friday). All signals use adjusted OHLC through `t_sig` only.
2. Indicators at `t_sig`:
   - `SMA200`: mean adjusted close over the 200 observations ending at
     `t_sig` (inclusive).
   - `ATR20`: 20-day simple moving average of true range, where true range on
     day `j` is `max(high_j - low_j, |high_j - close_{j-1}|,
     |low_j - close_{j-1}|)`.
   - `H100`: highest adjusted high over the prior **100 trading days**
     excluding `t_sig` (`high[t_sig-100 : t_sig]`).
   - `L50`: lowest adjusted low over the prior **50 trading days** excluding
     `t_sig` (`low[t_sig-50 : t_sig]`).
   - `Vol63`: sample standard deviation (`ddof=1`) of the equal-weight active
     book's trailing **63 daily simple returns** ending at `t_sig`, annualized
     by `sqrt(252)`.
3. **Breakout setup.** For a flat instrument with no pending setup, if
   `close[t_sig] > H100` and `close[t_sig] > SMA200`, create a pending setup
   with breakout level `L = H100` and expiry `t_sig + 10 trading days`. A
   symbol that exits at the same weekly signal is not eligible for a new setup
   at that signal.
4. **Retest entry.** At a later weekly signal while a pending setup exists and
   `t_sig <= expiry`, let `week_low` be the minimum adjusted low from the day
   after the previous weekly signal through `t_sig` inclusive. Enter at the
   next common open if:
   - `week_low <= L + 0.25 * ATR20`, and
   - `close[t_sig] > L`, and
   - `close[t_sig] > SMA200`.
   If `close[t_sig] < L` or `t_sig >= expiry`, cancel the pending setup. If
   there is no retest and the setup has not expired, keep it pending.
5. **Exit.** For each held instrument at each weekly signal:
   - update `highest_close = max(highest_close, close[t_sig])`;
   - update `stop = max(previous_stop, highest_close - 3 * ATR20)`;
   - exit at the next common open if `close[t_sig] < stop` or
     `close[t_sig] < L50`.
   The initial stop at entry is `entry_price - 3 * ATR20` using the ATR20 at
   the trigger signal and the next-open entry price. If an indicator is
   unavailable, the position exits fail-closed.
6. **Sizing.** After entries and exits, let `A` be the active set. If `A` is
   empty, target weights are 0 (cash, 0%). Otherwise:
   - estimate `Vol63` from the equal-weight daily returns of `A`;
   - if `Vol63` is unavailable or non-positive, target weights are 0 and
     positions are cleared fail-closed;
   - otherwise `scale = min(1.0, 0.10 / Vol63)` and each active instrument
     receives target weight `scale / |A|`; the remaining `1 - scale` is cash
     earning 0%.
   No leverage above 1.0 and no shorting.
7. **Execution and costs.** Execute at the open of the next common trading
   date after `t_sig` and hold for one week, exiting at the open after the
   next weekly signal. Rebalance weekly. Charge **10 bps one-way** on turnover
   against end-of-week drifted weights
   `w_i * (1 + asset_return_i) / (1 + gross_return)` (or zero before the first
   evaluated week). Cost stress doubles this to **20 bps one-way**. Cash earns
   0%; no taxes or separate commissions.
8. **Warm-up and start.** Warm-up is `max(200, 100, 50, 63, 20) = 200` common
   bars. The first evaluated week is the first weekly signal with signal index
   `>= 200` and entry date on or after **2012-01-01**; the last evaluated week
   is the last complete holding period available in the data. An unfinished
   final week is not counted.

The implementation is `scripts/lab_breakout.py` (`simulate` with
`mode="primary"`; `evaluate` fixes the gates and stress assumptions). Tests
are in `tests/test_lab_breakout.py`.

The equal-weight benchmark holds all twelve instruments at `1/12` each,
rebalanced weekly with the same 10 bps one-way cost over the exact same weeks.
It is diagnostic and gate 6 reference only.

## 5. Holdout evaluation and gates

The holdout is evaluated **once**. No universe, period, signal, lookback,
trend window, ATR window, retest window, retest tolerance, stop multiple,
volatility window, target volatility, leverage cap, cost, sub-period or gate
may be changed after seeing holdout results. Additive diagnostics (gross
metrics, cost x2 stress, equal-weight benchmark, t-stat, bootstrap interval,
sub-periods, yearly metrics, per-instrument contributions, entries/exits, cash
weeks) are reported, but only the pre-specified primary rule can satisfy the
gates.

Required gates (all must pass):

1. At least **500** weekly observations after the 2012 start.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean weekly net return / weekly SD x sqrt(52)) >= **0.50**.
4. Max drawdown no worse than **-20%**.
5. Cost-stress net CAGR > 0, where stress doubles the one-way cost to
   **20 bps**.
6. Sharpe exceeds the equal-weight weekly-rebalanced basket of all twelve
   instruments over the exact same weeks and same base 10 bps costs.

Diagnostics reported but not pass/fail gates: t-stat of mean weekly net
return, 95% circular block-bootstrap CI (block 8 weeks, 5,000 resamples, seed
42), positive sub-periods (2012-2016, 2017-2021, 2022-2026), benchmark max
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
  a forward trial. The commodity breakout-retest family is then closed for
  this research cycle.

## 7. Multiple-testing, overlap and limitations disclosure

This is the **seventh** pre-registered lab hypothesis in the December 2026
research programme, after six rejected tests. The 2012-2026 calendar period
overlaps earlier holdouts in calendar time and shares macro regimes (commodity
bear market 2011-2015, COVID 2020, 2022 energy shock). However, none of the
twelve commodity ETFs/ETNs (DBA, DBB, DBE, DBP, DJP, GSG, USO, UNG, CORN,
WEAT, SOYB, CANE) was used in any prior lab or official trial; prior ETF
universes were US asset-class ETFs, US sector SPDRs and developed-country
ETFs. The design is informed by trend/breakout literature and by the fact
that earlier unmanaged momentum rules breached drawdown gates; it was not
selected by inspecting these commodity returns. No commodity returns,
breakout signals, ATR stops, volatility scales or strategy results were
inspected before this document was committed and pushed on `main`. Multiple
testing still raises false-positive risk, and this lab uses fewer gates than
earlier labs; the Sharpe, drawdown, cost-stress and benchmark gates are
required for that reason.

Limitations fixed in advance:

- Commodity ETFs/ETNs are US-listed proxies, not MT5 CFD bid/ask ticks; this is
  signal validation, not a broker-executable track record.
- Commodity ETFs/ETNs embed roll/contango costs, expense ratios and, for ETNs
  such as DJP, issuer credit risk. Adjusted prices include distributions and
  splits but not separate financing, taxes or market impact.
- The universe is twelve long-lived surviving funds; it excludes other
  commodities and has inherent selection/survivorship considerations.
- The 10 bps one-way cost assumption may under- or overstate live execution
  costs, especially for smaller commodity ETFs; cost x2 tests sensitivity.
- Weekly stops are evaluated at weekly closes, not intraweek; gap risk and
  intraweek stop slippage are not modeled. Cash earns 0%.
- The retest filter may miss breakouts that never pull back; the 10-day expiry
  and 0.25-ATR tolerance are fixed a priori, not tuned.
- Seven pre-registered hypotheses have now been tested; the probability that
  at least one passes by chance is non-trivial, so no live promotion follows
  from a holdout pass.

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
python -m pytest tests/test_lab_breakout.py -q
python scripts/lab_breakout.py coverage --out state/lab_breakout/coverage.json
python scripts/lab_breakout.py holdout --out state/lab_breakout/holdout_2026-12-26.json
```

The holdout command must be run only after this document, the module and the
tests are committed and pushed to `main`. The results report records the panel
SHA-256, raw source hashes, pre-registration commit, metrics and gate outcomes.
