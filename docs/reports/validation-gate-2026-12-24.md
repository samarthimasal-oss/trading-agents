# Fail-closed research validation gate - 2026-12-24

**Status: non-frozen, paper-only research validation increment. Policy v1.1
(2026-12-26) hardens CSCV minimum blocks, DSR variance and bootstrap block
bounds after self-review. No strategy was evaluated or promoted, no forward
trial was opened, no live permission was changed, no frozen path was edited and
no `trial1` data was read.** The evidence verdict remains **NO VALIDATED
POSITIVE EDGE**: 0 passed official trials, 5 failed after costs and 1 sealed
pending (`trial1`, locked until 2027-01-27 23:59:00 UTC). Live stays disabled,
funded size stays `0.00` and `config.json` is unchanged.

## 1. Problem

The repository already had a frozen validation library
(`research/validation.py`) and a research registry, but there was no
non-frozen, fail-closed gate that could take a future candidate evidence
packet and consistently refuse promotion unless every statistical, cost,
multiple-testing and protocol condition passed. Two gaps stood out:

1. The frozen `research/validation.py` docstring calls `pbo < 0.5` the usual
   "comfort threshold" (lines 249-250). The primary source, Bailey et al.
   (2015), states that the customary Neyman-Pearson choice is to reject models
   with **PBO > 0.05**. The frozen module cannot be edited while `trial1` is
   pending.
2. A candidate result could be presented with only its winning Sharpe, without
   full trial disclosure, without MinTRL/MinBTL checks, without 2x cost stress,
   without a bootstrap lower bound, without purged walk-forward metadata and
   without a sealed-trial refusal. Nothing in the non-frozen tooling forced
   those checks.

The research basis is documented in
[`engine-validation-research-2026-12-24.md`](engine-validation-research-2026-12-24.md)
and [`engine-architecture-research-2026-12-24.md`](engine-architecture-research-2026-12-24.md).

## 2. What shipped

### 2.1 Statistical primitives - `validation_gate/stats.py`

Dependency-light NumPy/standard-library implementations of the published
formulas:

- `return_moments`: per-observation mean, Sharpe, skewness and raw kurtosis.
- `probabilistic_sharpe_ratio`: PSR from Bailey & Lopez de Prado (2012).
- `minimum_track_record_length`: MinTRL in observations at one-sided
  confidence, with ceiling.
- `deflated_sharpe_ratio`: expected maximum Sharpe across `N` trials using
  cross-trial Sharpe variance, with DSR = PSR at that threshold. When
  `N > 1`, a non-positive or missing cross-trial Sharpe variance returns an
  undefined DSR (`None`) rather than silently deflating against zero.
- `minimum_backtest_length_years`: MinBTL in years and upper bound; reproduces
  the paper's 5-year / ~45-configuration example.
- `cscv_pbo`: deterministic enumeration of all `C(S, S/2)` symmetric splits,
  stock rank logit, PBO share below median, combination cap.
- `circular_block_bootstrap_ci`: seeded vectorised circular block bootstrap
  for the mean; default policy uses 2,000 resamples, 95% confidence, seed 42.
  Gate policy requires `2 <= block_size <= n_observations // 4` so at least
  four blocks are resampled; `block_size=1` (i.i.d.) and `block_size >= n`
  (zero-width confidence interval) are refused.
- `maximum_drawdown`: reported as a diagnostic, not used to reject by itself.

No third-party trading/statistics package was imported or copied. The module
does not import or modify the frozen `research` package.

### 2.2 Gate and policy - `validation_gate/gate.py`

All thresholds are fixed module constants; candidate payloads cannot weaken
them. `policy_summary()` returns a deep copy of the fixed policy and its
primary-source citations. The 12 gates are:

| # | Gate id | Rule |
|---:|---|---|
| 1 | `min_observations` | At least 100 finite net-return observations |
| 2 | `protocol` | `preregistered=true`, `fresh_holdout=true`, `sample_spent=false`, `retuned_after_holdout=false`, and `preregistration_utc < holdout_opened_utc` (timezone-aware) |
| 3 | `trial_disclosure` | `all_trials_disclosed=true`; `trial_sharpes` length equals `n_trials`; positive cross-trial Sharpe variance when `n_trials > 1`; CSCV row count equals `n_trials` |
| 4 | `min_btl` | `backtest_years >= MinBTL(n_trials)` with target expected max Sharpe 1.0 |
| 5 | `psr` | PSR >= 0.95 against benchmark Sharpe 0 |
| 6 | `dsr` | DSR >= 0.95 against expected maximum across the disclosed family; positive cross-trial Sharpe variance required when `n_trials > 1` |
| 7 | `min_trl` | Observations >= MinTRL at 95% confidence |
| 8 | `bootstrap_ci` | 95% lower bound for mean net return > 0 (circular block bootstrap, 2,000 resamples, seed 42, block size 2..n//4 / at least 4 blocks) |
| 9 | `cost_stress` | Costs included; round-trip bps > 0; stress multiplier >= 2.0; net mean > 0; gross mean > net mean; cost-stress mean > 0 and not above baseline net; break-even multiplier reported |
| 10 | `benchmark` | Net mean and per-observation Sharpe strictly beat the benchmark |
| 11 | `pbo` | CSCV PBO <= 0.05 with finite matrix, at least two configurations, even block count >= 4 enforced by the gate, and all symmetric splits <= 20,000 |
| 12 | `walk_forward` | At least two folds; purge bars >= label horizon; each gap >= purge + embargo; expanding train from index 0 with strictly increasing train end; contiguous test windows; last test end equals `n_observations` |

Verdicts are fail-closed:

- `SEALED`: `trial_id` is `trial1` (case-insensitive) or the payload sets
  `sealed: true`. No numeric evidence is parsed or evaluated; the result
  carries `sealed_until_utc = "2027-01-27 23:59:00"` and
  `eligible_for_manual_review=false`.
- `INCOMPLETE`: missing, malformed, non-finite or unknown-policy-field evidence.
  No gates are run and nothing is promoted.
- `REJECT`: evidence parsed but at least one gate failed; `failed_gates` and
  `reasons` list each failure.
- `PASS`: every gate passed. Only then is
  `eligible_for_manual_review=true`, with the explicit note that this means
  manual paper/forward review only. `paper_only=true`, `live_enabled=false`,
  `live_effect="none"`, `auto_promotion=false` and `action="none"` are always
  present in every verdict, including `PASS`.

Unknown payload keys are ignored, but a `thresholds` key cannot override the
fixed policy; a `bootstrap` object may only provide `block_size` (default 2)
and is rejected as `INCOMPLETE` if it tries to pass custom confidence,
resamples or seed, or if `block_size < 2` or `block_size > n_observations // 4`.
A CSCV matrix with fewer than 4 blocks fails the `pbo` gate instead of being
evaluated with the generic 2-block minimum.

### 2.3 CLI - `scripts/validation_gate.py`

```powershell
python scripts/validation_gate.py policy
python scripts/validation_gate.py evaluate --input state/candidate.json
python scripts/validation_gate.py evaluate --input state/candidate.json --out state/gate_result.json
```

Exit codes:

- `0`: `PASS` (manual paper/forward review only; live remains disabled).
- `1`: `REJECT`, `INCOMPLETE` or `SEALED`.
- `2`: usage error, malformed/unreadable JSON, or refused unsafe path.

Path guards resolve the real path and refuse:

- anything under frozen top-level names `agents`, `core`, `execution`,
  `market`, `research`, `strategies`, `main.py`, `runner.py` (which also
  covers `research/trials/trials.jsonl`);
- `config.json`, `main.py`, `runner.py`;
- `.env` and `.env.*` files;
- anything inside `.git`.

The CLI never imports the runner, never connects to MT5, never places orders
and never reads or modifies the trial registry. Input and output paths outside
the repository are allowed only as ordinary explicit CLI arguments; the new
tests use temporary paths and never touch secrets.

### 2.4 Policy catalog and read-only Lean Ledger panel

[`docs/validation-gate-policy-2026-12-24.json`](../validation-gate-policy-2026-12-24.json)
is a curated metadata file with the 15 fixed thresholds, the sealed trial id
and date, primary-source links, and `candidate_status` explicitly recording
**0 evaluated / 0 passed / 0 rejected**. Its `status` is
`"RESEARCH GATE — NO CANDIDATE PASSED"`.

`leanboard/data.py` loads this as an optional, best-effort
`research.validation_gate` block (`VALIDATION_POLICY_PATH`). A missing,
malformed or unsafe policy (including any policy with `live_enabled: true`,
`paper_only: false`, auto-promotion or a non-`none` live effect) fails soft:
the dossier survives, the block is marked unavailable with a reason, and
`live_enabled` stays `false`.

`leanboard/static/app.js` renders a read-only "Validation gate policy" panel
inside the research dossier: gate status, fixed-threshold count, candidates
evaluated/passed, threshold table, sealed-trial note and verification note.
`leanboard/static/style.css` adds the panel styles. The panel has no controls,
no order entry, no runner connection and no live switch. The top-level
evidence verdict, official counts and ticker are unchanged.

## 3. Reproducibility and tests

- [`tests/test_validation_gate.py`](../../tests/test_validation_gate.py):
  **45 tests** covering:
  - MinBTL reproduces the ~45-config / 5-year source example and rejects
    invalid inputs.
  - MinTRL increases with the benchmark threshold, is reported in observations
    and handles degenerate series.
  - PSR equals DSR for one trial; DSR penalises a wide 100-trial Sharpe family;
    multi-trial DSR returns undefined when cross-trial variance is zero or
    missing; raw kurtosis and degenerate inputs are handled.
  - CSCV PBO returns 0.0 for a dominant configuration, 1.0 for a reversing
    matrix and rejects invalid shapes/non-finite values/over-limit splits.
  - Circular block bootstrap is deterministic for a seed, handles flat series
    and computes drawdown; gate bounds reject `block_size` 0, 1, n//4+1 and n
    (including the degenerate zero-width interval).
  - Policy summary is a fixed copy and matches all exported constants.
  - A synthetic test payload passes all 12 gates but remains paper-only with no
    live effect; that fixture is test data, not a strategy result.
  - `trial1` and sealed payloads are refused as `SEALED` without metrics.
  - Missing/malformed/non-finite evidence returns `INCOMPLETE`; every gate has
    failure tests; PBO at 0.05 passes and 0.050001 fails (strict > 0.05
    rejection); 2-block CSCV is rejected; zero-variance multi-trial DSR is
    rejected; walk-forward leakage metadata, protocol flags, trial disclosure,
    MinBTL, DSR penalty, cost stress, benchmark and zero-mean candidates are
    rejected.
  - CLI policy/evaluate exit codes 0/1/2, frozen path refusal, secret filename
    refusal and malformed JSON handling.
- [`tests/test_leanboard.py`](../../tests/test_leanboard.py): **32 tests**
  (29 existing + 3 new), including cross-checks that every policy threshold and
  source in the catalog matches `validation_gate.policy_summary()` and module
  constants, that the policy is paper-only, that `candidate_status` reports
  zero evaluated/passed/rejected, that missing or unsafe policy fails soft, and
  that the static UI contains the read-only policy panel.

No test reads `trial1`, `research/trials/trials.jsonl`, `config.json`, `.env`
or any secret file. The synthetic fixture is generated in memory.

## 4. Deliberate limits

- The gate validates a self-attested evidence document; it cannot prove data
  provenance, git history or absence of code-level leakage. A future evaluator
  must audit those separately.
- It does not run backtests, fetch market data, read broker state or connect to
  MT5.
- It does not modify `research/validation.py`, the frozen strategy/agent/
  execution code or the trial registry. The frozen PBO docstring discrepancy
  (0.5 vs primary-source 0.05) is recorded for post-freeze cleanup; the new
  gate uses 0.05.
- It does not promote any strategy, open a forward trial or enable live
  trading. A `PASS` is only a manual review eligibility flag.
- The Lean Ledger panel is metadata only and has no live control.

## 5. Evidence state (unchanged)

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Official pre-registered trials passed / failed / pending | **0 / 5 / 1** |
| Separate pre-registered labs passed / rejected | **0 / 4** |
| New gate candidates evaluated / passed / rejected | **0 / 0 / 0** |
| Pending trial | `trial1`, sealed until **2027-01-27 23:59:00 UTC** |
| Live state | Paper only; live disabled; funded size `0.00`; live start refused |

The synthetic fixture in `tests/test_validation_gate.py` exists only to prove
the code path can emit `PASS` with `live_enabled=false`. It is not a trading
strategy, was not run on market data, is not counted in the catalog and is not
a promotion.

## 6. Verification

- Targeted tests (`python -m pytest tests/test_leanboard.py
  tests/test_validation_gate.py -o addopts="" -q`): **77 passed** (v1.1).
- Full suite: `python -m pytest -o addopts="" -q` - **861 passed** in 91.41s
  (v1.0 was 855 passed; v1.1 adds 6 parameterised gate cases).
- `python scripts/validation_gate.py policy` - exit 0 and prints the fixed
  paper-only policy at version 1.1.
- Browser check (Playwright against local read-only Lean Ledger on port 8768,
  stopped afterward): at 1440, 900, 600 and 390 px the validation panel showed
  15 threshold rows, `0 PASSED`, `0 / 0` candidates, sealed `trial1` until
  `2027-01-27 23:59:00`, the manual-review-only note, zero interactive
  controls, no horizontal overflow and no console/page errors.
- Secret audit - clean.
- Frozen paths, `config.json` and `research/trials/trials.jsonl` - empty diff
  since `836dcc7`.
- Pending-trial digest guard - still refuses branch drift as designed; no
  evaluator was run and `trial1` was not read.
- `git diff --check` - clean.

Paper only. No validated edge. No live switch.
