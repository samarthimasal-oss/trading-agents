# Remove Gemini/LLM integration — design

**Date:** 2026-12-06
**Scope:** `main` (`ffd2848`) and `upgrade/performance-reliability` (`e477223`)
**Status:** proposed — awaiting approval

## Intent

Remove the Gemini/LLM committee from the trading system entirely so that it is
deterministic, offline-capable, and requires no LLM API key. The quant agents,
Kronos forecaster, news guard, risk gates, execution, EA bridge, dashboards and
research tooling stay.

The LLM is already non-authoritative: live config has
`require_llm_approval=false`, so Gemini cannot veto a trade. It can still return
a `resize` multiplier, which makes position size nondeterministic. Removing it
makes every entry use the deterministic risk-based size.

## Goals

- No Gemini client, prompt, API key loading, model name or review object remains
  in runtime code, config examples, API responses, UI, tests or current docs.
- `python main.py check` no longer has an LLM step and passes without a key.
- No network calls to `generativelanguage.googleapis.com`.
- Trading behaviour otherwise unchanged: quant consensus, Kronos, news guard,
  spread/regime/session/risk gates, sizing, execution, guardian, EA.
- Both branches build, test and run after removal; commits are pushed.

## Non-goals

- Do not remove Kronos. It is a local price forecaster, not an LLM.
- Do not change strategy parameters, risk limits, symbol list or `config.json`.
- Do not delete or migrate historical SQLite data.
- Do not rewrite git history, force-push, or retroactively edit research reports.
- Do not change the **NO CHANGE** strategy verdict.

## Approach

**Chosen: hard removal.** Delete the client and every runtime reference, drop
the `LlmReview` model and `TradePlan.review`, remove config keys and UI
surfaces, and update tests/docs. Keep two deliberate compatibility vestiges:
the local ignored `config.json` is untouched, and the `decisions` table keeps its
legacy `llm_action`/`llm_comment` columns so old databases still open. New rows
write empty strings.

Rejected alternatives:

- **Disable-only** (`llm.enabled=false`, hide UI): leaves the client, key
  loader, dependency and dead code in the repo. Does not satisfy "remove".
- **No-op adapter** (keep `LlmReview` returning approve): preserves an
  interface and vocabulary that no longer has a feature behind it, and keeps
  config/UI confusion. Rejected.

## Behavioural impact

With `require_llm_approval=false`, the only live effect of the LLM is an
occasional `resize` multiplier. After removal, size is exactly the
`RiskAgent.size_position` result (risk %, leverage cap, lot rounding). This is
the intended deterministic behaviour. No veto path existed in live config, so
trade selection is unchanged.

## Change map

### Both branches

- Delete `agents/llm_agent.py`.
- `core/models.py`: delete `LlmReview`; remove `review` from `TradePlan`,
  `summary()` and `to_dict()`.
- `agents/risk_agent.py`: `build_plan()` drops the `review` argument and the
  resize/zero-volume branch; delete `_llm_last`.
- `runner.py`: delete `LlmAgent` import/instance, the review call,
  `report["llm"]`, `vetoed-by-llm`, and `require_llm_approval` branches.
- `main.py`: remove the LLM key check from `check` (renumber remaining steps),
  delete `load_api_key`, and drop `LlmReview` from backtest/testorder plans.
- `core/state_store.py`: keep the `decisions` schema; `decision()` drops the
  `llm_action`/`llm_comment` parameters and writes empty strings, preserving old
  DBs.
- `dashboard.py` (legacy Flask): remove AI-verdict/LLM chips and payload fields.
- `selftest.py`: remove the LLM review exercise and key/model checks.
- `research/backtest.py`, `research/tune.py`: remove LLM wording from notes and
  any `LlmReview` construction; replay results stay identical.
- `config.example.json`: remove the `llm` block and
  `trading.require_llm_approval`.
- Tests: delete `tests/test_llm_advisory.py`; update fixtures and assertions in
  `test_closed_bar`, `test_sizing_execution`, `test_main_commands`,
  `test_config_schema`, `test_manifest`, `test_api_foundation`, `test_funnel`.
- Docs: update `README.md`, `UPGRADE_ROADMAP.md`, `docs/reports/README.md` and
  the release report's current-status sections. Historical result tables and
  dates stay; add a dated "LLM removed" note rather than rewriting evidence.

### `main` only

- The older Flask dashboard is the only UI; remove its AI verdict card and
  `/api/snapshot` LLM fields.
- No FastAPI/React changes on this branch.

### `upgrade/performance-reliability` only

- `core/config_schema.py`: remove `llm` defaults/validation and
  `require_llm_approval` validation. Unknown top-level keys are already
  tolerated, so the untouched local `config.json` still validates.
- `api/services/committee_service.py`: drop `llm`/`llm_comment` from rows.
- `api/services/funnel_service.py`: drop the Gemini stage and LLM-specific
  reason text; keep legacy `"veto"` as a historical reject label.
- `api/services/settings_service.py`: remove the LLM settings group and key
  masking/validation.
- `api/services/strategies_service.py`: remove the lone LLM reference.
- `api/routers/research.py`: `/committee` returns the last 40 decisions as
  `decisions` (ts, symbol, action, direction, volume, reason, executed) instead
  of filtering to LLM rows and returning `reviews`; `/funnel` docstring loses
  the Gemini stage.
- React: remove LLM fields from `types.ts`; remove the LLM comment card,
  review table and LLM labels from `Committee.tsx`, `LiveTrading.tsx`,
  `Funnel.tsx`, `Settings.tsx`; update their tests and `test/setup.ts`.
- Do not touch historical `state/` files or the ignored `state/agents.sqlite`.

## Compatibility

- **Config:** local `config.json` stays byte-identical. Its `llm` block becomes
  an ignored unknown section; no code reads it. This preserves the existing
  key/secret on disk without committing it.
- **Database:** `decisions` keeps `llm_action`/`llm_comment` columns. Old rows
  remain readable; new rows carry `""`. No `ALTER`/`DROP`, no data loss.
- **API/UI:** local-only dashboard contract changes; no external consumers are
  known. `/committee` key rename is covered by frontend tests.
- **Secrets:** no key is printed, moved or committed. Secret audit reruns.

## Verification

Per branch, before pushing:

1. `python -m pytest` — all pass (count will drop by the deleted LLM tests).
2. `python main.py check` — exit 0, no LLM step, works with the untouched
   `config.json`.
3. Upgrade branch: `npm test` and `npm run build` in `web/`.
4. Dry-run smoke for ~30–60 s: runner cycles, no request to
   `generativelanguage.googleapis.com`, no `llm` logger, no order sent.
5. Fixed-bar backtest comparison on the upgrade branch before/after: trade list
   and summary match (expect resize-only differences to be absent).
6. `git grep -i "gemini\|llm"` over runtime code/tests/config example returns
   only documented legacy DB columns and historical reports.
7. Secret audit: 0 hits; `config.json` hash unchanged; `git status` clean apart
   from ignored files.

## Git and rollout

- Stop the running dashboard and dry-run processes first (PIDs recorded in the
  session); they hold the old `main` code in memory.
- Commit on `main`, push `main`.
- Switch to `upgrade/performance-reliability`, apply the equivalent changes,
  verify, commit, push.
- No force-push, no history rewrite. Old commits remain reachable.

## Risks and rollback

- **Hidden coupling**: `TradePlan.review` may be serialized into API responses
  or tests beyond the grep list. Mitigation: full test suite plus grep.
- **Sizing drift**: removing Gemini resize changes lot size on some signals.
  Mitigation: document it; fixed-bar comparison proves replay parity.
- **UI regressions**: Committee/Funnel pages depend on removed fields.
  Mitigation: frontend tests and production build.
- **Rollback**: revert the two removal commits; branches and tags are intact.
  No database migration to undo.

## Done criteria

- Both branch tips contain no Gemini/LLM runtime code or config.
- Both test suites and the frontend build pass; `check` exits 0.
- Dry-run works with no LLM key and no Gemini network call.
- Commits pushed; working trees clean; `config.json` and `state/` untouched.
- Strategy verdict remains **NO CHANGE**.
