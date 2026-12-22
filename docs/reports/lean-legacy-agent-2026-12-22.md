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

## Lean Ledger dashboard

The branch also replaces the copied main/React dashboard with **The Lean
Ledger**, a read-only loopback observatory built from scratch under
`leanboard/` (independent Flask backend, vanilla HTML/CSS/JS frontend and
inline SVG charts; no React, Tailwind, `web/dist` or build step):

```powershell
python -m leanboard --config config.json --port 8767
```

- GET-only routes: `/`, `/favicon.svg`, `/api/health`, `/api/board`,
  `/api/voices/<symbol>`; POST/PUT/PATCH/DELETE return `405 read_only`.
- The five voices and weighted consensus are recomputed live with the
  runner's own `agents.quant` math from closed bars only — the last,
  still-forming bar is sliced off before indicators run.
- Shows feed/spread quarantine, ATR stop/target geometry when consensus is
  directional and the feed is clean, 64-bar candle/EMA tape, runner board and
  Kronos telemetry (display only), Guardian/governor/active limits, broker
  positions, pending `trial1` lock, runner journal, and the removed-vs-kept
  manifest. Removed risk keys are not shown as active limits.
- Board/voices payloads are whitelisted field-by-field; credentials, config
  secrets and raw journal extras never leave the backend. Sections that
  cannot be read return `available: false` with a reason instead of invented
  values.
- Security headers include a strict self-only CSP (no inline script/style, no
  external fonts/CDNs), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`,
  `no-store` and a restrictive `Permissions-Policy`. No order entry, runner
  controls, settings writes or live switch exist.
- On 2026-12-22 it replaced the old copied dashboard process on
  `127.0.0.1:8767` (main dashboard on 8766 and main dry-run left untouched);
  live `/api/board` and `/api/voices/XAUUSD|EURUSD` returned valid JSON with
  no secret fields and the browser UI rendered with zero console errors.

## Verification

- `python -m pytest -q`: 774 passed (755 prior + 19 Lean Ledger tests).
- `python -m pytest tests/test_leanboard.py -q`: 19 passed.
- `python scripts/audit_secrets.py`: 0 credential-pattern hits, 0 tracked
  sensitive files.
- `git diff --check`: clean.
- Pending trial registry/digest test passes: the branch intentionally has a
  drifted source digest and `check_source_digest()` still refuses it; `main`
  remains at the frozen digest and was not modified.
- All behavior changes are on the isolated branch; no live or funded setting
  was enabled.
