# Validation infrastructure — trials, purged CV and multiple-testing statistics

**Date:** 2026-12-09<br>
**Branch:** `upgrade/performance-reliability`<br>
**Scope:** Research-only. No live entry, exit or risk rule changed.<br>
**Verdict:** **NO CHANGE** to the strategy. The live runner never imports the
new modules.

## Why this was the next addition

The replay engine already models next-bar fills, gaps, spread, commission and
slippage, and reports results by session, regime and month. What it could not
answer was: *given how many ideas were tried, is the winning result still
plausible?* A negative holdout is decisive, but a positive one from a large
grid needs a multiple-testing correction and a record of the search.

This batch adds that missing layer.

## 1. Trial registry (`research/trials.py`)

Every research trial is appended to `research/trials/trials.jsonl` as JSON
Lines. Rows are never edited: an update appends a revision with the same
`trial_id`, and `load_trials` returns the latest revision.

Recorded fields include the hypothesis, family, data fingerprint, source-tree
digest, symbols, timeframe, period, config, seeds, metrics, gates and decision
(`pending` / `pass` / `fail` / `inconclusive`). The id carries a short run
digest, so re-running the same study is a distinct trial rather than a silent
overwrite.

`research/tune.py` now records a study only when asked:

```powershell
python research/tune.py --register-trial
```

The report is rewritten with the `trial_id`, revision and decision. Recording
is opt-in, so the existing tune workflow is unchanged.

Inspect the registry with:

```powershell
python research/trials.py summary
python research/trials.py list --family tuning --decision fail
```

The registry matters for DSR/PBO: abandoned and failed ideas must be in the
denominator, not just the winner.

## 2. Purged walk-forward splits (`research/validation.py`)

`purged_walk_forward(...)` builds expanding temporal folds with a configurable
purge/embargo gap between the training labels and each test window. No training
observation overlaps a test window, and the test windows tile the sample
exactly. The default gap is 16 bars plus an optional serial-correlation
embargo, matching the M15 label horizon.

## 3. Deflated Sharpe Ratio

`deflated_sharpe_ratio(...)` implements the Bailey–López de Prado correction.
It takes the observed Sharpe, the number of trials and the variance of trial
Sharpes, then reports the probability that the result beats the expected
maximum under the multiple-testing null. `dsr >= 0.95` is the conventional
threshold, not a promotion gate.

The test suite verifies that the same return stream has a much lower DSR after
10,000 trials than as a single trial.

## 4. Probability of Backtest Overfitting (CSCV)

`probability_of_backtest_overfitting(...)` evaluates symmetric in-sample /
out-of-sample block combinations, selects the in-sample winner and measures how
often its out-of-sample rank falls below the cross-sectional median.

The tests pin both extremes: a config that dominates every block returns
`pbo = 0`, and two configs whose in-sample ranking reverses returns `pbo = 1`.

## 5. Reality Check

`reality_check(...)` runs White's test with a circular block bootstrap: the
statistic is the best model's mean excess return, and the null is no superior
predictive ability after data snooping. A constant edge is detected; a null
model cannot be rejected. This is the White/Politis–Romano version, not the
studentised Hansen SPA.

## 6. Intervals and calibration

- Wilson score intervals for win rates.
- Percentile bootstrap intervals for the mean, with block resampling.
- Brier score, reliability bins and expected calibration error (ECE) for any
  probability source, including Kronos confidence and agent consensus.

## Verification

- `python -m pytest`: **370 passed** (339 before this batch; 31 new tests in
  `tests/test_validation.py` and `tests/test_trials.py`).
- `python -m py_compile research/validation.py research/trials.py
  research/tune.py`: clean.
- `python research/trials.py --help`: CLI loads.
- `config.json` unchanged; no tracked `state/` changes.

## Limits and next use

- The new statistics are **research evidence**, not live filters. Nothing is
  wired into the executor and there is no automatic promotion.
- `research/walkforward.py` evaluates fixed rules with no parameter fitting, so
  it still uses contiguous folds; purged folds are available for any future
  fitted study (including the tuning grid).
- The next research step is to run a pre-registered session/regime edge scan
  with a Reality Check adjustment and record it as one trial family. Only a
  result that survives that adjustment, costs and the untouched holdout should
  be considered for promotion.
- The strategy verdict remains **NO CHANGE**: existing costed evidence is still
  negative out of sample, and nothing in this batch changes that.
