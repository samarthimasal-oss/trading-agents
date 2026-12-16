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

## Deviations log

Record any departure from this protocol here with a timestamp and reason.
None so far.
