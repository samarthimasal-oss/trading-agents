# Daily time-series momentum — pre-registration (2026-12-22)

Status: **PRE-REGISTERED before the 2005–2017 holdout was evaluated.**
Scope: non-frozen research lab only. No live config, funded size, frozen source
file, `trial1` cache, or official trial registry is touched by this study.

## 1. Why this hypothesis exists

The current M15 consensus/SMC family and its forward-live configuration did not
show a positive net edge in the November-covering forward window (2,010 trades,
mean −0.190R, net −381.9R, PF 0.61). Re-tuning that same family on spent M15
data is not justified. A genuinely different, economically motivated signal is
needed.

This study tests **daily time-series momentum** — the tendency of an asset's
own past return to predict its future return — on a small multi-asset universe.
The rule is long-only, unlevered, weekly rebalanced, and uses equal notional
weights across assets whose 63-day momentum is positive; otherwise it holds
cash. Long-only avoids negative FX carry and short-squeeze risk. Equal weight
is intentionally simpler than volatility targeting, which did not improve
risk-adjusted returns in the development scan.

The hypothesis is **not** that trend-following must work. It is a single,
falsifiable test:

> Over the untouched 2005–2017 daily history, a weekly long-only 63-day
> time-series momentum rule on gold and three major FX pairs has positive net
> return after spread, slippage, commission and swap, and adds risk-adjusted
> value versus equal-weight buy-and-hold.

## 2. Disclosure of the development sample (spent)

The rule was selected after inspecting **MT5 broker D1 bars from 2018-01-02 to
2025-12-02** (the oldest D1 history available from the demo terminal; MT5
requests for pre-2018 history did not return). This sample is **spent** and is
reported only as in-sample motivation, not as validation.

In that scan:

- 21-, 63-, 126- and 252-trading-day lookbacks were compared;
- long-only and long-short variants were compared;
- equal-weight and inverse-volatility target sizing were compared;
- 63-day long-only equal-weight had the strongest risk-adjusted result and the
  simplest specification, so it was selected.

In-sample result of the exact rule on MT5 D1 2018-04-06 → 2025-12-01 (399
weeks after the 63-bar warm-up):

| Metric | Rule | Equal-weight buy & hold (same weeks) |
|---|---:|---:|
| Net CAGR | +8.25% | +4.15% |
| Annualized vol | 8.35% | 5.66% |
| Sharpe (weekly, ×√52) | 0.992 | 0.747 |
| t-stat of mean weekly net | 2.75 | 2.07 |
| Max drawdown | −8.5% | −9.8% |
| Win rate (weeks) | 54.9% | 55.6% |
| 95% block-bootstrap mean-week CI | [+0.0677%, +0.2542%] | — |
| Cost ×2 CAGR / Sharpe | +8.10% / 0.976 | — |

Costs averaged 0.0026%/week turnover and 0.0155%/week swap. The strategy was
long on average 2.24 assets and in cash on 7 of 399 evaluated weeks. This is an
in-sample, selected result and could be selection bias.

The raw pre-2018 Yahoo Finance JSON files were downloaded only to confirm
coverage (row counts/date ranges/timestamp conventions); no returns, signals,
or strategy results were computed from them before this document was
committed.

## 3. Universe and data

Primary holdout source: Yahoo Finance daily chart JSON, 2005-01-03 to
2017-12-29 (13 calendar years), fetched with a browser user-agent:

| Logical symbol | Yahoo ticker | Use | Timestamp convention |
|---|---|---|---|
| XAUUSD | `GC=F` | COMEX gold futures front-month continuous, USD/oz proxy | 00:00 New York (04:00/05:00 UTC) |
| EURUSD | `EURUSD=X` | EUR/USD spot | 00:00 London (23:00 UTC summer / 00:00 UTC winter) |
| GBPUSD | `GBPUSD=X` | GBP/USD spot | 00:00 London |
| USDJPY | `USDJPY=X` | USD/JPY spot (JPY per USD) | 00:00 London |

Yahoo does not carry `XAUUSD=X`; COMEX gold futures are used as the gold proxy.
GC=F includes contract-roll price gaps already present in the continuous
series. We still apply the broker's XAUUSD spot spread/slippage/commission/swap
assumptions as a conservative cost model; this may overcharge gold carry rather
than undercharge it. The holdout is therefore a **signal-validation test**, not
a broker-executable track record.

Cleaning rules:

1. Keep rows with finite positive open and close; drop weekend rows.
2. Convert timestamps to the exchange-local trading date as shown above.
3. Use the intersection of dates present for all four symbols.
4. Sort ascending; drop duplicate dates.

## 4. Exact frozen rule

For each symbol `i` and each ISO week `t`:

1. Let `t_sig` be the **last common trading date** of week `t` (normally
   Friday).
2. Let `M_i,t = close_i(t_sig) / close_i(t_sig − 63 bars) − 1`.
   If fewer than 63 prior common bars exist, symbol `i` is inactive.
3. Active set `A_t = { i : M_i,t > 0 }`.
4. Target weight for week `t+1`:
   - if `A_t` is non-empty: `w_i = 1 / |A_t|` for `i ∈ A_t`, else `0`;
   - if `A_t` is empty: all weights `0` (cash, 0% return).
   No leverage, no shorting, no volatility scaling, no extra filters.
5. Execute at the **open of the next common trading date** after `t_sig` and
   exit at the open of the first common trading date of the week after next
   (one-week holding period). Rebalance weekly.
6. Asset returns in USD: `exit_open / entry_open − 1` for XAUUSD, EURUSD and
   GBPUSD; `1 − entry_open / exit_open` for USDJPY.
7. Costs (same assumptions as the development sample):
   - one-way cost per unit turnover = `(spread/2 + slippage) × point / price`
     plus one-way commission (`$3.50` per lot on a `$7` round turn);
   - `point`, contract size, spread points, slippage points, commission and
     long/short swap points from the MT5 demo symbol specifications
     (`XAUUSD`: 0.01, 100 oz, 20, 2, $7, swap −12.6/−4.6 points; `EURUSD`:
     0.00001, 100k, 8, 2, $7, −0.7/−1.0; `GBPUSD`: 0.00001, 100k, 10, 2,
     $7, −0.2/−2.2; `USDJPY`: 0.001, 100k, 8, 2, $7, −0.1/−0.6);
   - swap: 7 charges per week (five trading rollovers plus two extra for the
     triple Wednesday rollover), using the long swap point for long positions;
   - turnover is measured against end-of-week drifted weights, then the book is
     reset to target next week;
   - cash earns 0%.
8. The first evaluated week is the first ISO-week anchor with at least 63
   prior common bars; the 63-bar warm-up is not counted as performance.

The implementation is `scripts/lab_tsmom.py` (function `simulate`, mode
`equal_weight`, lookback `(63,)`). Tests are in `tests/test_lab_tsmom.py`.

## 5. Holdout evaluation and gates

The holdout is evaluated **once**. No lookback, universe, cost rule, weighting
or filter may be changed after seeing holdout results. Additive diagnostics
(cost ×2, equal-weight buy-and-hold on the same weeks, bootstrap interval,
sub-periods, per-symbol contributions) are reported, but only the pre-specified
primary rule can satisfy the gates.

Required gates (all must pass):

1. At least **500** weekly observations after warm-up.
2. Net geometric CAGR > 0.
3. Sharpe ratio (mean weekly net return / weekly SD × √52) ≥ **0.40**.
4. 95% circular block-bootstrap CI for mean weekly net return has lower bound
   **> 0** (block size 10, 5,000 resamples, seed 42).
5. Max drawdown no worse than **−20%**.
6. Positive net CAGR in at least **2 of 3** sub-periods:
   2005–2009, 2010–2014, 2015–2017 (by entry date).
7. Cost-stress (all costs ×2) net CAGR > 0.
8. Sharpe exceeds the equal-weight weekly-rebalanced buy-and-hold benchmark
   over the exact same weeks and cost assumptions.

Bootstrap, cost-stress and benchmark are computed by `evaluate()` in
`scripts/lab_tsmom.py`; `all_gates_passed` is recorded verbatim.

## 6. Decision rule

- **All gates pass:** the rule earns a fresh forward trial on D1 bars strictly
  after 2026-12-22 (pre-registered separately in non-frozen lab docs while the
  official registry is frozen by pending `trial1`). It still does not change
  `config.json`, funded size, or live trading. Final promotion requires the
  later forward trial to pass and the `trial1` freeze to end.
- **Any gate fails:** hypothesis fails for this holdout. Record the negative
  result; do not re-tune on the holdout; do not promote. Further work would
  require a new, independently motivated pre-registration.

## 7. Reproduction

```powershell
python -m pytest tests/test_lab_tsmom.py -q
python scripts/lab_tsmom.py dev --out state/lab_results/dev_2026-12-22.json
python scripts/lab_tsmom.py holdout --out state/lab_results/holdout_2026-12-22.json
```

`state/` is git-ignored. The holdout results report records the source JSON
SHA-256 values, the panel hash, and the pre-registration commit.

## 8. Explicit non-goals

- No edits to `agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py` or `runner.py` while `trial1` is pending.
- No reading of `state/bt_XAUUSD_trial1.csv` or any `trial1` bars/PnL.
- No change to `config.json` or funded/live permissions.
- No claim that this is a validated live edge; the holdout is one historical
  signal-validation sample and a forward trial is still required.
