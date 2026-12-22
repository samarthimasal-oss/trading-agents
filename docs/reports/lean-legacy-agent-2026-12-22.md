# Lean legacy agent (isolated branch, 2026-12-22)

Branch: `simplify/agent-filters` (isolated worktree; `main`, `config.json`,
funded size and the pending `trial1` are untouched).

This change simplifies the active legacy runner path instead of adding more
filters. It is not a strategy claim and does **not** demonstrate an edge.

## Removed from the live legacy path

- dead-market ATR veto (ATR ratio is still reported for context);
- UTC trading-hours gate and same-symbol entry cooldown from
  `RiskAgent.pre_trade_gate`;
- high-impact news blackout wiring in the legacy cycle;
- Kronos voting in consensus, H1/H4/D1 confluence adjustment and Kronos
  exit-watch. Kronos forecasts remain display/scorecard telemetry only;
- live position-management rules: partial close at 1R, forced breakeven, ATR
  trailing and optional time stop.

## Kept

- the five quant agents and their consensus;
- ATR stop-loss / take-profit and opposite-consensus close;
- closed-bar indicators, quote/spread quarantine, position caps, risk-based
  sizing, leverage/margin/equity checks, broker-side SL/TP, the Guardian, the
  independent risk governor, the funded gate and dormant V2 behaviour;
- `config.json` keys (old keys remain accepted and are ignored where their
  behaviour was removed);
- the research replay path and the frozen pending trial registry.

Because `trial1` hashes the legacy source, the branch intentionally has a
different source digest; `scripts/legacy_london_tp4.py` still refuses
evaluation on the branch tree and before 2027-01-27 23:59 UTC. The registry
test accepts source drift only on non-main branches and only when
`check_source_digest()` rejects the drifted tree; on `main` it still requires
the frozen digest to match.

## Verification

- `python -m pytest -q`: 755 passed.
- `python scripts/audit_secrets.py`: 0 credential-pattern hits, 0 tracked
  sensitive files.
- `git diff --check`: clean.
- All behavior changes are on the isolated branch; no live or funded setting
  was enabled.
