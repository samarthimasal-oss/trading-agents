# Pre-registered forward trial: London + overlap sessions, 4-ATR target

- **Trial id:** `2026-12-16-legacy-london-tp4-on-xauusd-m15-restricting-legacy-consens`
- **Registry:** pending revision 1 appended to `research/trials/trials.jsonl`
- **Registered:** 2026-12-16, before the candidate has traded or been replayed
  on any bar after 2026-12-16 23:59 UTC
- **Status:** open
- **Owner:** autonomous research pipeline; result must be recorded here and in
  the trial registry entry when evaluated
- **Live/funded trading:** unchanged — funded size stays 0.00, no engine is
  promoted

## Hypothesis

Restricting new legacy-path entries to the London and London/New York overlap
sessions (`07:00–16:00 UTC`) and widening the ATR take-profit from 3.0 to 4.0
ATR improves net per-trade expectancy and peak-to-trough drawdown versus the
unchanged baseline, without changing stop distance, position sizing, risk
caps, consensus logic, or the AI veto.

This is a **risk-adjusted improvement hypothesis**, not an edge claim. The
exploratory replay is in
[`legacy-filter-study-2026-12-16.md`](legacy-filter-study-2026-12-16.md); every
bootstrap interval there crosses zero and the `later` window is already spent.

## Frozen candidate

Exactly two values differ from `config.json`; both are validated by
`core/config_schema.py`:

| Key | Baseline | Candidate |
|---|---|---|
| `agents.atr_tp_mult` | 3.0 | 4.0 |
| `risk.trading_hours_utc` | [0, 24] | [7, 16] |

Everything else is identical (1.5-ATR stop, 50% risk-of-equity sizing cap
unchanged at 0.5%, 2-position cap, one position per symbol, spread gates,
partial close at 1R, breakeven 1.0 ATR, trailing 1.0 ATR with 0.25 step,
dead-market ratio 0.62, 300 s same-symbol cooldown, consensus threshold 0.30).
The candidate lives in a local, git-ignored `config.paper-candidate.json` and
is launched only as:

```powershell
python main.py run --dry-run --config config.paper-candidate.json
```

or through `POST /api/v1/runner/start` with
`{"mode": "dry-run", "config": "config.paper-candidate.json"}`. The dry-run
profile shares the demo account's market data but sends no orders, so it is an
operational check of the gate, not a source of PnL evidence.

## Evaluation window and data

- Window: fresh XAUUSD M15 bars strictly after **2026-12-16 23:59 UTC**,
  fetched into a new tagged cache (working tag `trial1`). The existing
  `bt_XAUUSD_fwd` cache (2026-10-27 → 2026-12-09) is spent and may **not** be
  used for this trial.
- Earliest evaluation: **2027-01-27 23:59 UTC** (six weeks), and only when
  the window contains at least 100 candidate trades. No interim peeking at R
  or PnL is allowed; operational health checks (runner alive, no errors) are
  fine.
- Replay: both the pinned baseline (3.0-ATR target, all sessions) and the
  candidate are replayed on the same fresh bars with the same causal engine
  and costs. No parameter may be changed after results are seen.
- Costs: recorded bar spread with a 20-point floor, $7/lot round-turn
  commission, 2-point slippage (same as the study). If the broker's tick
  archive covers the window, also run the tick-median spread sensitivity.

## Pre-registered pass criteria (all required)

1. Candidate produces **≥ 100 closed trades** in the fresh window.
2. Candidate net `expectancy_r` **> 0** after costs.
3. Candidate `expectancy_r` **> baseline** `expectancy_r` on the same bars.
4. Candidate profit factor **> 1.10**.
5. Candidate max drawdown **< baseline** max drawdown.
6. Lower bound of the 95% bootstrap CI for candidate mean R **> −0.05**
   (not clearly negative). The bootstrap uses 5,000 resamples, seed 42.
7. Tick-spread sensitivity (when ticks exist): candidate `expectancy_r` **> 0**
   with tick-median spread.

Any missed criterion is a **FAIL**, recorded as such with the full report and
metrics. A pass is still not live authorisation: promotion to any live path
requires the existing promotion gate to pass with the deployed source digest
and explicit operator sign-off; funded/live stays disabled and the AI veto
remains reject-only.

## Evaluator and pre-result clarifications

The collector/evaluator is `scripts/legacy_london_tp4.py` (research only; the
live runner never imports it). It is versioned and hashed into the evaluation
manifest without changing the engine/research source digest recorded at
pre-registration.

```powershell
python -m scripts.legacy_london_tp4 collect          # after cutoff; fresh trial1 bars + signals
python -m scripts.legacy_london_tp4 status           # operational coverage only, no R/PnL
python -m scripts.legacy_london_tp4 evaluate --record  # refuses before 2027-01-27 23:59 UTC
```

The following implementation details were fixed on **2026-12-16, before any
fresh bar after the cutoff existed** (clarifications, not deviations, and not
tuned on any trial result):

- **Profit factor** in criterion 4 is the USD `profit_factor` produced by
  `research.backtest.metrics` (the same column as the filter-study tables, with
  the study's costs). The R-based profit factor is reported for information
  only. A run with no losing USD trades reports the engine's capped value.
- **Bootstrap CI** in criterion 6 is the percentile bootstrap of candidate
  per-trade `r_multiple` values using i.i.d. resampling (block size 1), 5,000
  resamples, seed 42, 2.5th/97.5th percentiles (`research.validation.
  bootstrap_mean_interval`, matching `scripts/candidate_check.py`).
  `expectancy_r` is the mean of finite trade `r_multiple` values.
- **Max drawdown** in criterion 5 is the engine's USD peak-to-trough equity
  drawdown from `bt.metrics` on each variant's own equity curve.
- **Variant pinning:** baseline = frozen `config.json` values with
  `atr_tp_mult=3.0`, `trading_hours_utc=[0,24]` and no session filter;
  candidate = same config with `atr_tp_mult=4.0`,
  `trading_hours_utc=[7,16]` and `session_allow={"london","overlap"}` (the
  replay engine ignores `trading_hours_utc`, so both are applied to reproduce
  the study's 07:00–16:00 UTC window). The evaluator fails loudly if any frozen
  parameter drift is detected, including the vote-generating quant parameters
  (`ema_fast/slow`, `rsi_period`, `rsi_overbought/oversold`, `atr_period`,
  `breakout_lookback`) that feed the tagged signal cache. Costs are 20-point
  spread floor, $7/lot round-turn commission, 2-point slippage, $100,000 start
  equity, 300-bar history.
- **Tick sensitivity** in criterion 7 replaces recorded bar spread with the
  per-bar tick median (20-point floor) and reruns the candidate on the same
  fresh bars. If the tick archive yields at least one covered fresh bar the
  gate is required; if no tick coverage exists it is recorded as
  `not_applicable`. Any chunk that still returns `None` after retries is a
  tick fetch failure: evaluation exits non-zero and writes no report, rather
  than silently skipping the gate. Only an archive that returns empty tick
  arrays for the whole window is recorded as `not_applicable`.
- **Data guards:** the `trial1` cache must be UTC-normalised, contain bars
  strictly after the cutoff with at least 300 warmup bars before it, and its
  last bar must be within 4 days of evaluation (prevents recording a stale
  partial window). The spent `bt_XAUUSD_fwd` cache is never read.
- **Source-digest guard:** the pre-registered trial binds `code_digest`.
  `evaluate` compares the current `research.manifest.source_digest(ROOT)` with
  the registered digest and refuses before touching any cache, tick archive or
  MT5 data if they differ. `record_evaluation` also refuses a report whose
  manifest source digest differs from the registration, so source drift cannot
  be recorded as this trial. The evaluator script itself is outside the hashed
  tree and is captured as `inputs.evaluator_script` in the evaluation
  manifest. The operational `status` command reports
  `source_digest_matches`, `bar_cache_exists` and `signal_cache_exists`
  (no R/PnL).
- **Tick archive freshness:** an online evaluation always refetches the tick
  archive for the fresh window instead of reusing an older
  `state/tick_XAUUSD_M15_trial1.csv`; `--offline` reuses an existing tick CSV
  without contacting MT5 (or records `not_applicable` when none exists).
  Explicit `--tick-stats` still reads the given CSV. This prevents gate 7 from
  being graded on a partial tick window.

## Deviations log

Record any departure from this protocol here with a timestamp and reason.
None so far.
