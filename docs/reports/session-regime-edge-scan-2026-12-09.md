# Session/regime edge scan — pre-registered family, Reality Check, no edge

**Date:** 2026-12-09<br>
**Branch:** `upgrade/performance-reliability` @ `ac16b6b`<br>
**Scope:** Research-only. No entry, exit, risk or sizing rule changed; the live
runner does not import the scan.<br>
**Verdict:** **NO EDGE SURVIVES MULTIPLE TESTING — NO CHANGE.**

## Why this scan

The validation-infrastructure report left one concrete research question open:
the replay already *reports* results by session and volatility regime, but those
tables were never tested as a family. Reading the best cell after the fact is
exactly how selection bias enters, so the hypothesis, cells, sample floor and
correction were fixed before the first run and recorded in the trial registry.

The question: **does the live quant baseline earn different net expectancy in
some UTC session × ATR-regime cell, enough to justify a session/regime filter?**

## Pre-registration

Fixed before looking at any result; changing any of these is a new trial.

| Item | Value |
|---|---|
| Family | `session_regime_edge` |
| Unit | session × regime, **pooled across the four live symbols** |
| Sessions | `asia`, `london`, `overlap`, `newyork`, `off` (UTC, as in `market.features`) |
| Regime buckets | `low_vol` < 0.85, `normal_vol` 0.85–1.15, `high_vol` ≥ 1.15 (ATR ÷ rolling median at the decision bar) |
| Cells | 15 (5 × 3) |
| Minimum sample | 100 net-R trades per tested cell, 200 across the family |
| Return metric | net `r_multiple` after commission, slippage and spread |
| Correction | White Reality Check, circular block bootstrap |
| Settings | α = 0.05, 2,000 bootstraps, block 10, seed 42 |
| Decision rule | candidate only if the best eligible cell has ≥100 net-R trades, positive mean R, a 95% bootstrap interval above zero **and** RC p ≤ 0.05 |

The scan window is the tuning split's **train + validation**, bars 300 → 6056
per symbol; the already-used holdout (bars 6056+) is excluded for every symbol.
The labels are read at the decision bar (`entry_bar - 1`), not the fill bar, so
session/regime match what the live gate saw.

## Method

`research/edge_scan.py` replays the live quant configuration over the cached
M15 signals (`XAUUSD`, `EURUSD`, `GBPUSD`, `USDJPY`), with the live consensus
threshold, agent weights, dead-market gate and the usual cost model: $7/lot
round turn, 2-point slippage, spread floors XAUUSD 20, EURUSD 8, GBPUSD 10,
USDJPY 8. Every trade is labelled with its symbol, UTC session, ATR-regime
bucket and cell, then summarised per cell with Wilson and block-bootstrap
intervals. The family test packs each eligible cell into one NaN-padded row over
the common exit-time-ordered trade timeline, so the Reality Check compares all
cells on the same bootstrap draws.

## Result

**3,935 replayed trades; 3,775 net-R trades in 12 eligible cells; 0 unlabelled.**
12 of 15 cells clear the 100-trade floor; `overlap|low_vol` (39),
`off|high_vol` (65) and `newyork|low_vol` (56) are reported descriptively but
not tested.

| Cell | Trades | Wins | Win rate | Mean R | PnL | PF(R) |
|---|---:|---:|---:|---:|---:|---:|
| asia \| high_vol | 138 | 53 | 38.4% | **−0.024** | −5,024.39 | 0.94 |
| overlap \| normal_vol | 278 | 104 | 37.4% | −0.068 | +4,301.30 | 0.84 |
| overlap \| high_vol | 578 | 172 | 29.8% | −0.194 | −25,702.60 | 0.60 |
| newyork \| high_vol | 254 | 78 | 30.7% | −0.201 | −3,074.80 | 0.56 |
| london \| normal_vol | 585 | 171 | 29.2% | −0.204 | −6,908.30 | 0.58 |
| london \| high_vol | 197 | 61 | 31.0% | −0.207 | −6,298.00 | 0.56 |
| asia \| normal_vol | 528 | 155 | 29.4% | −0.222 | −15,908.00 | 0.53 |
| london \| low_vol | 157 | 44 | 28.0% | −0.262 | −9,437.00 | 0.51 |
| asia \| low_vol | 576 | 147 | 25.5% | −0.319 | −17,316.80 | 0.42 |
| off \| normal_vol | 158 | 42 | 26.6% | −0.335 | −14,864.00 | 0.31 |
| off \| low_vol | 113 | 22 | 19.5% | −0.402 | −3,834.90 | 0.33 |
| newyork \| normal_vol | 213 | 44 | 20.7% | −0.437 | −18,889.50 | 0.28 |

The best eligible cell is `asia|high_vol` at **−0.0236R** per trade — still
negative. Its 95% interval is [−0.130, +0.078], nominal p = 0.627, Bonferroni
p = 1.0 and DSR ≈ 0.0004. The family Reality Check returns **p = 1.0**
(statistic −1.4514): the maximum cell mean is *below* what the bootstrap
distribution expects under no edge, so there is nothing to correct into
significance.

`overlap|normal_vol` is the only cell with positive USD (+$4,301) while its mean
R is −0.068. That is position-size variation across symbols, not an edge; the
risk-normalised metric is what the family tests.

Marginals confirm the same picture. Every session is negative — asia −0.245R
(1,242 trades), london −0.214R (939), overlap −0.147R (895), newyork −0.329R
(523), off −0.317R (336). Every symbol is negative, with XAUUSD closest to flat
(−0.007R, −$7,937) and the FX crosses between −0.21R and −0.36R.

## Gate table

| Gate | Result | Detail |
|---|---|---|
| cell_min_trades | PASS | 138 net-R trades ≥ 100 |
| positive_expectancy | **FAIL** | mean −0.0236R ≤ 0 |
| interval_excludes_zero | **FAIL** | 95% low −0.130 ≤ 0 |
| reality_check | **FAIL** | RC p = 1.0 > 0.05 |

A session/regime filter can only *remove* trades from this baseline. Since every
session and every eligible cell loses after costs, any filter built on these
labels would either do nothing or make the book smaller with the same negative
expectancy. **No filter was added and `config.json` is unchanged** (SHA-256
`80F43B…49BF9`). The live system stays PAPER/dry-run.

## What this does and does not rule out

- **Ruled out:** the planned "trade only the good session/regime" branch, at
  the family level and at the pooled per-session level, on train+validation
  evidence.
- **Not tested:** symbol × session × regime interactions. That is a 60-cell
  family; testing it needs either a larger sample or a pre-registered subset,
  and it would be a separate trial with its own registry row.
- **Not a promotion decision:** the scan is evidence about the current baseline,
  not a new candidate. It cannot promote or retire the strategy, and it does not
  touch the holdout.
- The handful of winning demo trades on account `5057915388` remain a
  microscopic, non-random sample next to 3,775 replayed trades. They are not
  evidence against this result.

## Reproduce

```powershell
python research/edge_scan.py --offline --register-trial
```

- Report: `state/edge_scan.json` (ignored by git; regenerate with the command).
- Registry row: `research/trials/trials.jsonl`,
  trial `2026-12-09-session-regime-edge-across-the-four-live-symbols-pooled-net-e4f48235`,
  decision `fail`, revision 1, code digest from commit `ac16b6b`.
- Manifest in the report pins the data, signal caches, settings, config hash,
  costs, split and scan parameters, so the run can be tied to its exact inputs.

## Next

No promotion, and no session/regime filter. The remaining honest paths are a
symbol × cell family on a larger sample, or a change to the signal itself — both
must be pre-registered, costed, and confirmed on a *new* untouched period. The
failed family is now in the registry, so its trials count in future
multiple-testing corrections.
