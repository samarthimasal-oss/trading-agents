# Lean Ledger evidence dossier: rejected lab holdouts - 2026-12-24

> Update 2026-12-26: the catalog now contains five rejected pre-registered
> labs after the six-currency FX carry holdout also failed; see
> [`fxcarry-holdout-results-2026-12-26.md`](fxcarry-holdout-results-2026-12-26.md).
> The 2026-12-24 counts and verification details below describe the original
> four-lab dossier increment.

**Status: read-only dashboard transparency increment. No strategy promoted, no
forward trial opened, no edge claim, no `trial1` access and no frozen path
changed.** The official conclusion remains **NO VALIDATED POSITIVE EDGE**: 0
passed trials, 5 failed after costs and 1 sealed pending (`trial1`, locked
until 2027-01-27 23:59 UTC). Live stays disabled, funded size stays `0.00` and
`config.json` is unchanged.

## 1. Problem

The Lean Ledger research dossier showed the official trial counts
(0 passed / 5 failed / 1 sealed) and the external repository catalog, but it
did not show the four separate pre-registered non-frozen lab hypotheses. A
reader could therefore see only the official registry without seeing that four
additional fresh-holdout tests were also run and all four were rejected. That
was an incomplete evidence picture, even though the top-level verdict was
already negative.

## 2. Change

A new curated metadata file,
[`docs/research-labs-2026-12-24.json`](../research-labs-2026-12-24.json),
records the four lab hypotheses and their frozen holdout outcomes:

| Lab | Holdout | Obs | Net CAGR | Sharpe | Max DD | Gates | Failed gates |
|---|---|---:|---:|---:|---:|---:|---|
| Trend-filtered cross-sectional ETF momentum | 2018-2026 Yahoo ETFs | 94 months | +9.24% | 0.799 | -20.1% | 8/10 | max drawdown -20.1% vs -20.0%; drawdown worse than buy & hold (-18.6%) |
| Low-volatility sector rotation | 2000-2017 Yahoo sector SPDRs | 214 months | +7.61% | 0.702 | -33.9% | 9/10 | max drawdown -33.9% vs -30.0% |
| Cross-sectional ETF momentum | 2006-2017 Yahoo asset-class ETFs | 129 months | +7.94% | 0.621 | -23.9% | 9/10 | max drawdown -23.9% vs -20.0% |
| Daily time-series momentum | 2005-2017 Yahoo `GC=F` + FX | 661 weeks | +3.10% | 0.347 | -20.3% | 5/8 | Sharpe 0.347 vs 0.40; bootstrap CI low -0.0316% vs >0; max drawdown -20.3% vs -20.0% |

Each row also records observation counts, t-stat, bootstrap 95% CI lower
bound, failed-gate thresholds and values, evaluated UTC timestamp, and paths
to the pre-registration, results report and machine-readable output. All four
rows have `status: "rejected"`, `promoted: false`, `forward_trial: false` and
`retuned: false`.

`leanboard/data.py` now loads this catalog as an optional, best-effort
`research.labs` block (`LAB_CATALOG_PATH`). A missing or malformed lab catalog
does not hide the rest of the dossier: the UI shows the lab section as
unavailable with its reason instead of inventing rows. `leanboard/static/`
renders a "Pre-registered lab evidence" panel inside the research dossier with
three summary tiles (hypotheses tested, rejected on holdout, promoted/forward),
the per-lab table, failed-gate details, report paths and verification note.
The top ticker's evidence note also appends the number of rejected lab tests.
The dossier panel eyebrow now mentions pre-registered labs.

## 3. Reproducibility and tests

Tests in [`tests/test_leanboard.py`](../../tests/test_leanboard.py) verify:

- the catalog loads all four labs and every row is rejected with no promotion,
  forward trial or re-tuning;
- every lab's `net_cagr_pct`, `sharpe`, `max_drawdown_pct`, `t_stat`,
  observations, bootstrap CI lower bound, gate pass count and failed-gate
  thresholds/values match its saved holdout JSON under `docs/reports/`;
- every referenced pre-registration, results report and result JSON exists;
- a missing or empty lab catalog fails soft with an explicit reason and leaves
  the base dossier available;
- the static UI contains the lab-evidence section and failed-gate rendering.

No runtime network call, external code import, MT5 connection, order entry or
trial evaluation was added.

## 4. Evidence state (unchanged)

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Official pre-registered trials passed / failed / pending | **0 / 5 / 1** |
| Separate pre-registered labs passed / rejected | **0 / 4** |
| Pending trial | `trial1`, sealed until **2027-01-27 23:59:00 UTC** |
| Live state | Paper only; live disabled; funded size `0.00`; live start refused |

The lab holdouts are separate from the official trial registry. They were
non-frozen research checks; rejection means no promotion, no forward trial and
no re-tuning on the now-spent samples. No finding here creates an edge claim.

## 5. Verification and constraints

- Targeted tests: `python -m pytest tests/test_leanboard.py -o addopts="" -q`
  - **29 passed**.
- Full suite: `python -m pytest -o addopts="" -q` - **813 passed**.
- Browser render check (Playwright, local read-only Lean Ledger): 1440, 900,
  600 and 390 px widths all showed 4 lab rows, rejected badges, failed-gate
  detail and official trial tiles, with no document overflow and no console or
  page errors.
- Secret audit: `python scripts/audit_secrets.py` - clean.
- Frozen paths (`agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py`, `runner.py`), `config.json` and
  `research/trials/trials.jsonl` have an empty diff since `836dcc7`.
- Pending-trial guard: `scripts.legacy_london_tp4.check_source_digest()` still
  refuses branch drift as designed; no evaluator was run and `trial1` was not
  read.
- `git diff --check`: clean.

Paper only. No validated edge. No live switch.
