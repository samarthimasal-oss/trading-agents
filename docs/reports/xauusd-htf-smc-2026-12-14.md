# XAUUSD H4-aligned SMC - pre-registered trial, no promotion

**Date:** 2026-12-14<br>
**Branch:** `upgrade/next-generation` (after `b248362`)<br>
**Trial:** `2026-12-14-xauusd-htf-smc-on-xauusd-m15-smc-liquidity-sweep-displa`<br>
**Scope:** Research only. The H4 filter is opt-in and off by default; no live
entry, exit, sizing or risk rule changed.<br>
**Verdict:** **FAIL - H4 alignment did not rescue SMC, and the sample is
underpowered. No engine promoted.**

## Question

The V2 upgrade left one requirement only partly exercised: XAUUSD H1/H4
direction. The SMC engine already combines a liquidity sweep, displacement and
an FVG/order block, but it ignored higher-timeframe direction. This trial asked
one question:

> On XAUUSD M15, do SMC sweep + displacement entries that agree with the
> completed H4 EMA(20/50) trend have positive net expectancy after costs in the
> frozen forward window, and do they beat the same engine without the filter?

Nothing else was tuned. The filter was tested on/off, not parameter-searched.

## Pre-registration

Recorded in `research/trials/trials.jsonl` as a `pending` revision **before**
the holdout was replayed. The result was appended as revision 2.

| Item | Value |
|---|---|
| Family | `xauusd_htf_smc` |
| Symbol / timeframe | XAUUSD M15 |
| Window | Bars strictly after `2026-10-26 19:15:00` UTC, the end of the frozen 7,980-bar training cache (2,767 bars) |
| HTF rule | H4 EMA(20) vs EMA(50), only the previous **completed** H4 bucket is visible |
| Strategy | SMC defaults; `htf_filter=true` vs `false` |
| Return metric | Net R after spread, slippage and commission |
| Costs | 20-point spread floor, 2 points slippage per fill, $7/lot round turn on 100 oz |
| Minimum sample | 100 aligned net-R trades |
| Bootstrap | Circular block bootstrap, 2,000 draws, block 10, seed 42, alpha 0.05 |
| Decision rule | Pass only if aligned trades >= 100, net R > 0, PF(R) > 1, the 95% bootstrap low > 0, and aligned mean R > the no-filter mean R |

"Unaligned" in the trial record means the same SMC engine with the H4 filter
**off**. It is not a counter-trend subset; it contains both aligned and
counter-trend entries.

## Implementation

- `market/features.py`: `add_htf_trend()` builds H1 and H4 EMA(20/50) trend
  columns. Each base-timeframe row is mapped to the trend of the previous
  completed bucket (`shift(1)`), so the current H1/H4 candle is never visible.
  The causality test now includes these columns.
- `strategies/smc.py`: added opt-in `htf_filter` (default `false`) and
  `htf_timeframe` (default `h4`). When enabled, a long needs a positive H4
  trend and a short needs a negative one; the evidence records the alignment.
- `research/htf_smc.py`: pre-registration, frozen-cache replay, commission
  conversion, block bootstrap and trial recording. It never reads
  `config.json` or touches the live runner.

## Result

| Variant | Trades | Net R | Avg R | PF(R) | Win rate | Max DD |
|---|---:|---:|---:|---:|---:|---:|
| H4-aligned | 32 | **-4.45** | **-0.139** | 0.71 | 28.1% | 6.3R |
| H4 filter off | 50 | -1.94 | -0.039 | 0.91 | 28.0% | 8.0R |

- Delta avg R (aligned - no filter): **-0.100**
- Bootstrap 95% interval for aligned mean R: **[-0.371, +0.104]**

Every pre-registered gate failed:

| Gate | Result |
|---|---|
| `min_trades` (>=100) | FAIL (32) |
| `positive_net_r` | FAIL |
| `profit_factor_r` (>1) | FAIL |
| `interval_excludes_zero` | FAIL |
| `beats_unaligned` | FAIL |

## Interpretation

1. **H4 alignment did not improve SMC.** The aligned subset was worse on net R,
   average R and profit factor, and it reduced frequency from about 1.8 to 1.3
   trades per day. This is not the "fewer, better trades" effect the filter was
   meant to produce.
2. **SMC itself remains negative in the forward window.** The no-filter
   baseline earned -1.94R over 50 trades. The V2 walk-forward already showed
   SMC as the largest out-of-sample drag; this window agrees.
3. **The trial is underpowered.** Only 32 aligned trades were available against
   a 100-trade floor. The direction is negative and the interval includes zero,
   so the honest conclusion is "no evidence of improvement", not "proof of
   harm". The pre-registered gate is a fail either way; lowering the floor after
   seeing the result would be data dredging.
4. **Do not tune this family further.** Adding more H4 variants (different EMAs,
   H1+H4 agreement, slope thresholds) after this result would multiply the
   selection bias without a new, independently motivated hypothesis.

## Limitations

- The forward window was already used for the legacy-config forward trial. It is
  not a virgin holdout for all research; the trial registry accounts for the
  extra test but cannot undo the reuse.
- Fills use bar OHLC with a spread floor and slippage, not tick-level broker
  fills. Commission is converted to price with a fixed 100 oz contract.
- Only XAUUSD M15 and one HTF construction were tested. H1 alignment, H1+H4
  agreement and other HTF definitions are untested.
- The SMC sample is small (32 aligned trades), so the confidence interval is
  wide.
- No native EA or Strategy Tester run was performed for this variant; it is not
  wired into live execution.

## Decision

- Trial decision: **fail**.
- `research/strategy_status.json` is unchanged; no engine is promoted.
- `htf_filter` is **off by default**; the legacy and V2 live paths are unchanged.
- Funded live remains 0.00 lots and blocked until a pre-registered forward trial
  passes on the deployed source digest.

## Reproduce

```powershell
cd "C:\Users\Samarth\OneDrive\Documents\Default Project\trading_agents"
python -m research.htf_smc preregister   # only for a fresh registry entry
python -m research.htf_smc run --record
python -m research.htf_smc run           # reproduce without changing the registry
python research/trials.py list --family xauusd_htf_smc
python -m pytest tests/test_htf_smc.py tests/test_features_causality.py tests/test_strategies.py
```
