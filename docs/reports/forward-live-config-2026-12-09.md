# Forward test of the live configuration — new bars, same conclusion

**Date:** 2026-12-09<br>
**Branch:** `upgrade/performance-reliability` @ `ece5d37`<br>
**Scope:** Research-only. No live entry, exit, risk or sizing rule changed.<br>
**Verdict:** **FORWARD FAIL — NO CHANGE.**

## Why this test is different

Every previous result — the cost-aware tuning, the 119-candidate study and the
session/regime scan — replayed bars that had already been used for research.
The tuning holdout is spent, so it cannot confirm anything again. That left one
honest gap: does the unchanged live configuration make money on bars **no study
has ever seen**?

This batch fills that gap. On 2026-12-09 fresh M15 bars were fetched from the
connected demo terminal into a *tagged* cache (`state/bt_*_fwd.*`), so the
frozen 7,980-bar research caches were not modified. The test window is strictly
after their last bar: **2026-10-26 19:30 → 2026-12-09 05:45 UTC**, i.e. 2,767
XAUUSD bars and 3,015 FX bars (43 calendar days, one market regime).

The configuration, weights, threshold, dead-market gate, costs and pass/fail
rule were fixed **before** the forward bars were fetched. This is a single
pre-registered test of the live config, not a new search.

## Pre-registration

| Item | Value |
|---|---|
| Family | `forward_live_config` |
| Hypothesis | the unchanged live quant config has positive net expectancy after 2026-10-26 19:15 UTC |
| Window | bars strictly after the frozen caches; holdout and tuning data excluded |
| Minimum sample | 300 bars and 200 net-R trades |
| Gates | net R > 0, PF(R) > 1, 95% bootstrap low > 0, XAUUSD net R > 0 |
| Settings | α = 0.05, 2,000 bootstraps, block 10, seed 42 |
| Costs | $7/lot round turn, 2-point slippage, floors 20/8/10/8 |

## Method

`research/forward_test.py` loads the live weights and threshold
(`consensus_threshold` 0.30, Kronos weight 1.1, dead-market ratio 0.62), the
same conservative replay used by every other study (next-bar fills, ask on
buys, gap fills at the gap open, stop-before-target, 1R partial, breakeven,
trailing, time stop), and the labelled cost model. It starts at the first bar
after the cutoff, so no position or signal leaks in from before the window.
Signals were generated with the same five quant agents on the forward cache,
with more than 2,500 bars of pre-cutoff warmup.

## Result

**2,010 trades. Net −381.9R, mean −0.190R, PF(R) 0.61, PnL −$64,636.78,
win rate 31.3%, closed-trade drawdown $65,208.** The 95% bootstrap interval for
mean R is [−0.229, −0.150] and the one-sided p is 1.0.

| Symbol | Trades | Net R | Avg R | PF(R) | PnL | Max DD |
|---|---:|---:|---:|---:|---:|---:|
| EURUSD | 519 | −121.6 | −0.234 | 0.55 | −$21,532.26 | $21,744 |
| GBPUSD | 524 | −127.4 | −0.243 | 0.53 | −$22,149.70 | $22,254 |
| USDJPY | 512 | −132.8 | −0.259 | 0.48 | −$24,825.26 | $25,032 |
| XAUUSD | 455 | −0.18 | −0.000 | 1.00 | +$3,870.44 | $12,353 |

XAUUSD is the only symbol with positive USD PnL, but its risk-normalised result
is flat-to-negative (−0.18R over 455 trades, PF 1.00) and its USD profit is
position-size and compounding noise. The three FX crosses lose on every
measure. Longs (−0.188R) and shorts (−0.192R) are equally bad.

## Gate table

| Gate | Result | Detail |
|---|---|---|
| window_bars | PASS | 2,767 ≥ 300 |
| min_trades | PASS | 2,010 ≥ 200 |
| positive_net_r | **FAIL** | −381.915R ≤ 0 |
| profit_factor_r | **FAIL** | 0.61 ≤ 1.0 |
| interval_excludes_zero | **FAIL** | 95% low −0.229 ≤ 0 |
| primary_symbol_positive | **FAIL** | XAUUSD −0.178R ≤ 0 |

## What this means

- The live configuration loses on data that was never used to choose it. This
  is consistent with the train/validation/holdout evidence and with the
  session/regime scan, and it is the strongest single result in the repo
  because there is no in-sample defence left.
- The demo account's small realised profit (+$430.55) came from a handful of
  trades inside this same period, while the full signal stream over the whole
  window lost $64.6k. The demo result is luck and sample size, not an edge.
- **`config.json` is unchanged** (SHA-256 `80F43B…49BF9`); the live system
  stays PAPER/dry-run. The forward window is now spent too, so it cannot be
  used again to confirm a future candidate.
- What could change the verdict: a genuinely different signal or risk rule,
  pre-registered before its own new untouched window. Another parameter sweep
  over the bars used here would only add selection bias.

## Caveats

- One 43-day window in one regime; a single test cannot rule out a regime the
  window did not contain. It can and does rule out promoting *this*
  configuration on the evidence available.
- The bootstrap treats the merged trade sequence as one series; concurrent
  positions across symbols are not independent, so the interval is
  approximate.
- The forward fetch used the broker's M15 bars, not real ticks, so slippage is
  modelled at 2 points plus the spread floor, as in the other studies.
- The tagged cache is local (`state/`), not committed. The manifest pins its
  content hash and bar range so the run can be audited and regenerated.

## Reproduce

```powershell
python research/forward_test.py --register-trial
```

- Report: `state/forward_test.json`.
- Registry row: `research/trials/trials.jsonl`, trial
  `2026-12-09-forward-live-config-the-unchanged-live-quant-configuration-h-a70cdb8c`,
  decision `fail`, revision 1, code digest from `ece5d37`.
- The frozen 7,980-bar caches were not modified; the report records both the
  forward and frozen cache hashes.
- 414 Python tests pass.
