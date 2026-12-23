# Trade quality, consensus structure and external repos — 2026-12-23

Read-only structural review plus a non-frozen Lean Ledger addition. This report
does not claim trading edge, does not predict returns and does not change the
strategy. `config.json`, the frozen live/research paths and `trial1` were not
touched, and live trading remains disabled.

## 1. Evidence state

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Pre-registered trials passed | **0** |
| Pre-registered trials failed after costs | **5** |
| Pending trial | **1** (`trial1`, 4-ATR target, London + overlap) |
| Earliest pending evaluation | **2027-01-27 23:59:00 UTC**, only with >= 100 candidate trades |
| Signal information verdict (2026-12-10) | **NO INFORMATION**; M15 +1R-touch rate ~coin flip |
| Live state | Paper only; no live switch; funded size `0.00`; live start refused |

Sources: `research/trials/trials.jsonl` (read as existing registry summary;
never modified), prior reports under `docs/reports/`, and the metadata snapshot
in `docs/external-repos-2026-12-23.json`. Pending-trial bars and PnL were not
read. This report does not reopen or re-tune any spent hypothesis.

## 2. What was added (non-frozen paths only)

- `leanboard/consensus_quality.py` — pure structural diagnostics for a
  five-voice snapshot. It calls the runner's own `agents.quant.build_consensus`
  for the live decision and every single-voice / leave-one-out counterfactual,
  so it cannot drift into a second strategy implementation. It reports active
  quorum, agreement/opposition, weight shares, threshold-clearing voices,
  critical voices, flat-voice inclusion in blended confidence, and explicit
  caveats. It never produces a win probability or an edge claim.
- `leanboard/data.py` — attaches `consensus_quality` to the read-only
  `/api/voices/<symbol>` payload and a validated `research` dossier to
  `/api/board`. The dossier loader only accepts an object with a list of
  GitHub HTTPS repositories and exposes whitelisted metadata fields; a missing
  or malformed file yields an honest `available: false` block.
- `scripts/voice_quality_audit.py` — reproducible structural audit on a spent
  OHLC CSV. It never reads `trial1`, never replays entries/exits/costs, and
  marks every payload `not_edge_evidence: true` with source SHA-256.
- Lean Ledger UI (`leanboard/static/`) — a consensus-structure strip under the
  consensus band, a clearer "Blended confidence · not win probability" label,
  an "Edge evidence" ticker cell showing `UNPROVEN` with trial counts, and a
  read-only "Research dossier" panel showing the verdict and the verified
  external-repository metadata (no external code installed or executed). The
  page still uses GET routes only, strict CSP and escaped output.
- `docs/external-repos-2026-12-23.json` — curated metadata for 14 repositories
  verified through the GitHub REST API and raw LICENSE files on 2026-12-23.
- Tests: `tests/test_leanboard.py` (expanded) and
  `tests/test_voice_quality_audit.py`.

No frozen file was edited: `agents/`, `core/`, `execution/`, `market/`,
`research/`, `strategies/`, `main.py` and `runner.py` have an empty diff since
the branch base commit `836dcc7`. The pending-trial evaluator still fails closed
on branch source-digest drift (`af9e062a... != ba57e0...`), as designed; no
evaluator was run.

## 3. Consensus math findings

From frozen `agents/quant.py` (read-only):

- `strength = tanh(Σ weight × confidence × direction)` and consensus passes
  when `|strength| >= threshold` (live threshold `0.30`).
- There is **no quorum requirement**. A single voice can clear the threshold
  alone when `weight × confidence >= atanh(0.30) = 0.30952`. With the branch's
  default weights, the confidence each voice alone needs is:

  | Voice | Weight | Confidence needed to clear alone |
  |---|---|---|
  | trend | 1.1 | 0.281 |
  | momentum | 0.9 | 0.344 |
  | reversion | 0.4 | 0.774 |
  | breakout | 1.0 | 0.310 |
  | pullback | 0.6 | 0.516 |

- Mixed directions also pass whenever the weighted sum clears `±0.30`;
  opposing voices reduce strength but do not veto it. The "majority" branch
  in `build_consensus` triggers only when all active voices share one sign.
- `confidence` is a clip-normalized weighted average of each voice's
  confidence over **all** voices, including flat ones. It is neither a
  direction measure nor a calibrated win probability.
- The five voices read the same bars and largely the same EMA/ATR/RSI/Donchian
  features, so their votes are correlated by construction, not independent
  evidence.

These are properties of the rule, not PnL findings.

## 4. Spent-sample structural audit

Input: committed, already-spent
`docs/reports/xauusd_m15_12000_2026-11-12.csv` (12,000 XAUUSD M15 bars,
2026-05-06 05:00 UTC to 2026-11-12 16:00 UTC, SHA-256
`0020ca07f18d3e414afa7c3adec95a1f9cc0561dd210a856165879ad3cf5ae77`).
The default audit samples every 8 bars after the 240-bar warm-up and uses the
branch's default weights and 0.30 threshold.

| Diagnostic | Result |
|---|---|
| Sampled snapshots | 1,470 |
| Consensus passed | 1,207 (82.11%) |
| Below threshold | 263 |
| One voice alone clears (of passed) | 1,176 (97.43%) |
| One voice alone clears (of all samples) | 80.00% |
| Passed snapshots with an active majority | 1,057 (87.57%) |
| Passed snapshots with at least one opposing active voice | 284 (23.53%) |
| Passed snapshots that drop/flip if one voice removed | 856 (70.92%) |
| Passed snapshots aligned with leave-one-out holding and no opposition | 3 (0.25%) |
| Passed snapshots with at least one flat voice included in blended confidence | 97.6% |
| Average active / flat voices among passed | 2.02 / 2.98 |
| Average blended confidence / active-only confidence (passed) | 0.5176 / 0.6904 |
| Average blended − active confidence gap (passed) | −0.1728 |
| Average flat-voice contribution to blended confidence (passed) | 0.2106 |

`single_voice_clears` counts by voice among passed snapshots: trend 1,107,
pullback 304, momentum 197, breakout 114, reversion 0 (a snapshot can have
more than one single-voice clearer). `critical_voices` (whose removal changes
consensus): trend 799, pullback 57, breakout 54, momentum 28.

Structure labels are precedence-ordered: 1,176 `single_voice` (high severity),
28 `fragile` (medium), 3 `aligned` (low) and 263 `below_threshold` for the
full sample. Overlapping flags are kept separately in the payload (for example,
some `single_voice` snapshots also lack an active majority or contain an
opposing voice), so the label count alone understates those conditions.

Interpretation, with limits stated up front:

- Consensus passes most of the time on this sample, and most passes can be
  driven by a single voice — overwhelmingly trend or pullback in this column.
  Blended confidence includes flat voices and sits below active-only
  confidence on average.
- This is **descriptive, spent-sample structure only**. It does not replay
  entries, exits or costs, does not use `trial1`, and is not an out-of-sample
  test. Overlapping windows (8-bar step over 15-minute bars) are correlated.
  No weight, threshold or parameter change is proposed from it.

Reproduce:

```powershell
python scripts/voice_quality_audit.py
python scripts/voice_quality_audit.py --json --out state/voice_quality_audit.json
```

## 5. External repository review

Metadata snapshot date: 2026-12-23. Each row below was checked through the
GitHub REST API and repository LICENSE file where present; no repository code
was copied, installed or imported. Stars and update dates are metadata, not
evidence of edge.

| Repository | License (verified) | Stars | Decision / takeaway |
|---|---|---:|---|
| [eslazarev/purged-cross-validation](https://github.com/eslazarev/purged-cross-validation) | MIT | 71 | Best next validation tool (post-freeze): purged/embargoed and walk-forward CV with deflated/probabilistic Sharpe. |
| [stefan-jansen/machine-learning-for-trading](https://github.com/stefan-jansen/machine-learning-for-trading) | MIT | 22,677 | Concept reference for walk-forward, triple-barrier/meta-labeling and cost modeling; no notebooks imported. |
| [zero-was-here/tradingbot](https://github.com/zero-was-here/tradingbot) | MIT | 247 | Closest XAUUSD research analogue; README reports no statistically demonstrated edge. Reference only. |
| [microsoft/qlib](https://github.com/microsoft/qlib) | MIT | 51,354 | Research-platform reference for point-in-time data and rolling evaluation; too large for the lean stack. |
| [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | LGPL-3.0 | 32,654 | Long-term event-driven architecture reference; migration would touch frozen paths. |
| [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | Apache-2.0 | 23,145 | Mature deterministic engine reference; heavy migration for this MT5 stack. |
| [jesse-ai/jesse](https://github.com/jesse-ai/jesse) | MIT | 8,940 | Compact strategy/backtest reference; no framework migration. |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | GPL-3.0 | 58,237 | Dry-run-first workflow and protections reference; copyleft, no code copied. |
| [skfolio/skfolio](https://github.com/skfolio/skfolio) | BSD-3-Clause | 2,808 | Future optional research dependency for multi-asset portfolio/risk work. |
| [bashtage/arch](https://github.com/bashtage/arch) | NCSA | 1,732 | Future optional dependency for volatility/ARCH or multiple-testing inference. |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) | Apache-2.0 | 127,138 | Reference for structured multi-agent research only; more agents are not evidence. |
| [francomascareloai/EA_SCALPER_XAUUSD](https://github.com/francomascareloai/EA_SCALPER_XAUUSD) | PolyForm Noncommercial 1.0.0 | 343 | Validation-checklist reference only; noncommercial license, no code copied, EA frozen. |
| [naplesblue/riskbound](https://github.com/naplesblue/riskbound) | MIT | 25 | Concept reference for volatility-target sizing and negative-results harness; risk caps already exist. |
| [MooreSi/forex-gold](https://github.com/MooreSi/forex-gold) | AGPL-3.0 | 19 | Execution/dashboard reference only; copyleft, existing bridge boundary retained. |

Held back from recommendation after inspection: `polakowo/vectorbt`
(Apache-2.0 with Commons Clause — no selling), `hudson-and-thames/mlfinlab`
(custom copyright protection and licensing agreement, non-standard terms), and
`esvhd/pypbo` (AGPL-3.0). Other repositories whose GitHub metadata reports
"Other" or no license were not added to the catalog.

The recurring lesson: public projects are stronger on bookkeeping, validation
discipline and safety than on transferable edge. The binding constraint here is
the five-voice signal itself, and the pending forward trial is the only
scheduled test that can change the verdict. No external code was needed or
used for this audit.

## 6. Verification and constraints

- Targeted tests: `tests/test_leanboard.py` and
  `tests/test_voice_quality_audit.py` — 30 passed.
- Full suite: 785 tests collected, `python -m pytest -o addopts="" -q` exit 0.
- Secret audit: `python scripts/audit_secrets.py` — 0 credential-pattern hits
  across git history (106 commits scanned before this commit), 444 tracked
  files, 0 tracked sensitive files, 0 log hits.
- Pending-trial guard: `scripts.legacy_london_tp4.check_source_digest()` still
  refuses branch drift; no evaluation was attempted and `trial1` was not read.
- Frozen paths: empty diff since `836dcc7`; `config.json` and
  `research/trials/trials.jsonl` untouched.
- `git diff --check`: clean.
- UI payload additions remain JSON-safe and GET-only; the dossier loader
  rejects non-GitHub URLs and malformed shapes.

Paper only. No validated edge. No live switch.
