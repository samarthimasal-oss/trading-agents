# Consensus persistence, quote-spread hurdle and stability pass — 2026-12-24

Read-only Lean Ledger diagnostics plus a spent-sample stability pass. This
report does not claim trading edge, does not forecast returns and does not
change the strategy. `config.json`, the frozen live/research paths and
`trial1` were not touched, and live trading remains disabled.

## 1. Evidence state (unchanged)

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Pre-registered trials passed | **0** |
| Pre-registered trials failed after costs | **5** |
| Pending trial | **1** (`trial1`, sealed until 2027-01-27 23:59:00 UTC) |
| Signal information verdict | **NO INFORMATION**; legacy consensus has no demonstrated per-trade edge after costs |
| Live state | Paper only; no live switch; funded size `0.00`; live start refused |

The pending-trial digest guard still refuses branch source drift as designed;
no evaluator was run and no `trial1` bars or PnL were read.

## 2. What was added (non-frozen paths only)

- `leanboard/consensus_stability.py` — pure causal persistence diagnostics.
  `diagnose_persistence()` recomputes recent closed-bar consensus directions
  using the runner's own `agents.quant` agents on a slice ending at each bar
  (no look-ahead, no second strategy implementation). It reports the current
  direction and run length, direction flips, direct long↔short reversals,
  pass/fail state changes, a 24-bar history strip and descriptive flags. Every
  result carries `edge_evidence: false` and a caveat. `summarize_direction_sequence()`
  provides the shared run statistics for both the live view and the audit.
- `leanboard/data.py` — attaches `consensus_persistence` to
  `/api/voices/<symbol>`, computed on closed bars only (forming bar discarded)
  with a bounded scan (default 64 bars). Adds `cost_hurdle`: the current quote
  spread expressed as a percentage of stop distance, target distance and ATR,
  plus spread as a fraction of stop R. It is explicitly **not a gate**, uses
  the entry-side quote spread only, and excludes commission, slippage, swap and
  exit-side costs. Missing feed, flat consensus or missing geometry returns an
  honest `available: false` block.
- `scripts/voice_quality_audit.py` — adds a consecutive-bar stability pass
  (`collect_directions()`) on the same spent CSV, with `--no-stability` to skip
  it. Payload keeps `not_edge_evidence: true`, `trial1_accessed: false` and the
  source SHA-256.
- Lean Ledger UI (`leanboard/static/`) — persistence strip with a 24-tick
  closed-bar direction history and causal caveat; geometry rows for
  spread/stop and spread/target with the quote-spread-only cost caveat. GET-only,
  strict CSP and escaped output are unchanged.
- Tests: new `tests/test_consensus_stability.py`; expanded
  `tests/test_leanboard.py` and `tests/test_voice_quality_audit.py`.

## 3. Spent-sample stability pass

Input remains the committed spent sample
`docs/reports/xauusd_m15_12000_2026-11-12.csv` (12,000 XAUUSD M15 bars,
2026-05-06 05:00 UTC to 2026-11-12 16:00 UTC, SHA-256
`0020ca07f18d3e414afa7c3adec95a1f9cc0561dd210a856165879ad3cf5ae77`).
The stability pass walks every consecutive closed bar after the 240-bar
warm-up with branch-default weights and the 0.30 threshold: 11,760 snapshots
from 2026-05-08 21:00 UTC to 2026-11-12 16:00 UTC.

| Diagnostic | Result |
|---|---|
| Consecutive closed-bar snapshots | 11,760 |
| Consensus passed (directional) | 9,707 (82.54%) |
| Direction flips (any change LONG/FLAT/SHORT) | 1,666 (14.17% of 11,759 transitions) |
| Direct LONG↔SHORT reversals | 85 |
| Pass/fail state changes | 1,581 |
| Passed runs | 876 |
| Single-bar passed runs | 230 (26.26% of passed runs) |
| Median passed run | 5 bars |
| Mean passed run | 11.08 bars |
| Max passed run | 185 bars |
| Longest direction run | 185 bars |
| Mean run length (long / short / flat) | 11.82 / 10.52 / 2.60 bars |

Interpretation, with limits stated up front:

- Roughly one in seven consecutive closed bars changes consensus direction,
  and about a quarter of directional (passed) runs last a single bar. Median
  directional persistence is 5 bars (75 minutes on M15), so most passes are
  short-lived descriptive states rather than sustained trends.
- This is **descriptive, spent-sample structure only**. No entries, exits,
  stops, costs or PnL are replayed; there is no trade simulation and no
  out-of-sample test. Consecutive bars are serially dependent, and this is not
  a parameter search. No weight, threshold or strategy change is proposed from
  it.
- Persistence is not a forecast, win probability or edge evidence.

Reproduce:

```powershell
python scripts/voice_quality_audit.py
python scripts/voice_quality_audit.py --json --out state/voice_quality_audit.json
python scripts/voice_quality_audit.py --no-stability --json
```

## 4. Quote-spread cost hurdle — limits

For a live directional consensus with a healthy feed and ATR geometry, Lean
Ledger displays:

- spread as % of stop distance and % of target distance;
- spread as a fraction of stop R;
- spread as % of current ATR (in the API payload).

This is an **entry-side quote-spread hurdle only**. It excludes commission,
slippage, swap/financing, spread widening at exit and all exit-side costs, so it
understates the real round-trip cost hurdle. It is labeled `is_gate: false` and
is not used by the runner, risk gates or any decision logic. No claim is made
that the strategy clears even this partial hurdle after full costs.

## 5. Verification and constraints

- Targeted tests: 37 passed (`tests/test_consensus_stability.py`,
  `tests/test_leanboard.py`, `tests/test_voice_quality_audit.py`).
- Full suite: `python -m pytest -o addopts="" -q` — **792 passed**.
- Browser check (Playwright, test server on port 8768, stopped afterward):
  persistence strip rendered with 24 closed-bar ticks at 1440/900/600/390 px,
  zero console/page errors and no horizontal overflow; mocked available
  geometry/cost hurdle rendered the spread/stop, spread/target rows and
  quote-spread-only caveat with zero errors.
- Secret audit: 0 credential-pattern hits in git history (107 commits before
  this commit), 0 tracked sensitive files, 0 log hits.
- Pending-trial guard: `scripts.legacy_london_tp4.check_source_digest()`
  refuses branch source drift (`af9e062a... != ba57e0...`) as designed; no
  evaluator was run and `trial1` was not read.
- Frozen paths (`agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py`, `runner.py`), `config.json` and
  `research/trials/trials.jsonl` have an empty diff since `836dcc7`.
- `git diff --check`: clean.

Paper only. No validated edge. No live switch.
