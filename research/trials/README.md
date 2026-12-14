# Research trial registry

`trials.jsonl` is the append-only record of every research trial. It exists so
selection bias is measurable: the Deflated Sharpe Ratio and the Probability of
Backtest Overfitting need to know **how many ideas were tried**, including the
ones that failed and the ones that were abandoned.

## Rules

- One JSON object per line (JSON Lines).
- Never edit or delete a line. An update appends a new revision with the same
  `trial_id` and `revision + 1`; `load_trials` returns the latest revision.
- Record the hypothesis, data/code fingerprints, cost model, gates and decision
  **before** looking at more than one out-of-sample result.
- The registry is intentionally git-tracked. A trial that is not in the file
  does not exist for multiple-testing adjustments.

## Schema (version 1)

| Field | Meaning |
|---|---|
| `trial_id` | date + family + hypothesis slug + short run digest |
| `created_at`, `updated_at` | UTC ISO-8601 timestamps |
| `hypothesis` | the pre-registered claim being tested |
| `family` | search family used by DSR/PBO adjustments |
| `data_fingerprint` | hash of the replayed bar data |
| `code_digest` | hash of the Python source tree at run time |
| `symbols`, `timeframe`, `period` | scope of the replay |
| `config` | winner, suggested patch, costs and split |
| `seeds` | Monte Carlo / bootstrap seeds |
| `metrics` | holdout trades, PnL, PF, win rate, expectancy, drawdown |
| `gate` | `approved` and the named gate results |
| `decision` | `pending`, `pass`, `fail` or `inconclusive` |
| `notes` | human-readable reason |

## Recording a tuning study

```powershell
python research/tune.py --register-trial
```

This appends the study result after the holdout is evaluated and rewrites the
report with the `trial_id`. `--trial-family`, `--trial-hypothesis` and
`--trial-path` override the defaults. Recording is opt-in so existing research
runs are unchanged.

## Commands

```powershell
python research/trials.py list
python research/trials.py list --family tuning --decision fail
python research/trials.py summary
python research/trials.py update <trial_id> --decision pass --notes "reviewed"
python research/trials.py register path/to/trial.json
```

`research/validation.py` consumes the family's Sharpe values for the Deflated
Sharpe Ratio and a performance matrix for PBO. Neither is a promotion gate on
its own; both answer "could this result be the best of many noisy tries?".
