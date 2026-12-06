# Remove Gemini/LLM Integration — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove every Gemini/LLM runtime path from `main` and `upgrade/performance-reliability` while preserving quant trading, Kronos, risk, execution, dashboards, old databases and the NO CHANGE strategy verdict.

**Architecture:** Hard deletion of the LLM client, review model and config; `TradePlan` shrinks to quant fields; sizing becomes the deterministic risk-based result; the legacy SQLite `decisions` columns remain for old databases and receive empty strings; the upgrade branch's API and React surfaces lose their LLM fields.

**Tech Stack:** Python 3.11+, Flask (main dashboard), FastAPI + React/Vite (upgrade branch), SQLite, MetaTrader5.

**Spec:** `docs/superpowers/specs/2026-12-06-remove-llm-gemini-design.md`

## Global Constraints

- Branches: `main` and `upgrade/performance-reliability` only. New commits; no history rewrite, no force-push.
- Keep Kronos, news guard, all risk gates, strategy parameters and the **NO CHANGE** verdict.
- `config.json` stays byte-identical; its `llm` block becomes an ignored unknown section.
- Never print, move or commit secrets; do not touch `state/` contents except new ignored audit files.
- Keep `decisions.llm_action` / `llm_comment` columns; new rows write `""`.
- Tests must pass before each push. PAPER/dry-run only; no strategy promotion.
- Stop the running dashboard and dry-run runner before changing `main`.

## Review Focus

- An old `config.json` containing `llm` and `require_llm_approval` must still load and pass `main.py check` after the schema rules are removed.
- An existing 13-column `decisions` table must still accept inserts after the Python signature drops the two LLM arguments.
- `TradePlan.to_dict()`, `summary()`, dashboard snapshot code and API serializers must not reference `review` after the field is deleted.
- The runner must start with no `llm` config section and must never call an LLM stage or fail on `require_llm_approval`.
- The React build and `/committee` contract must agree after `reviews` → `decisions` and `llm_*` removal.

---

### Task 1: Freeze the current state

**Files:**
- Create (ignored): `state/llm_removal_baseline.json`

**Interfaces:**
- Consumes: current running PIDs `39196` (dashboard), `21844` (dry-run runner).
- Produces: baseline hashes and test/backtest results used by later comparison.

- [ ] **Step 1: Stop the running processes**

```powershell
Stop-Process -Id 39196,21844 -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Get-Process -Id 39196,21844 -ErrorAction SilentlyContinue
Get-NetTCPConnection -LocalPort 5005 -ErrorAction SilentlyContinue
```

Expected: no processes and no listener on 5005.

- [ ] **Step 2: Record branch and file hashes**

```powershell
git rev-parse HEAD
git status --short --branch
(Get-FileHash config.json -Algorithm SHA256).Hash
(Get-FileHash state/agents.sqlite -Algorithm SHA256).Hash
```

Expected: `main` at `ffd2848...`, config and DB hashes recorded outside the repo or in `state/llm_removal_baseline.json`.

- [ ] **Step 3: Baseline the main-branch check**

```powershell
python main.py check
```

Expected: exit 0 and four steps, including `[4/4] LLM key`.

- [ ] **Step 4: Baseline the upgrade branch**

```powershell
git switch upgrade/performance-reliability
python -m pytest -q
python main.py backtest --symbol XAUUSD --bars 500 2>&1 | Tee-Object state\llm_removal_backtest_before.txt
git switch main
```

Expected: 330 tests pass; backtest summary captured. Forcing `--bars` keeps the comparison deterministic. If the backtest needs MT5 bars and the terminal is unavailable, record that and use the last committed report instead.

- [ ] **Step 5: Commit the approved design and plan**

```powershell
git add docs/superpowers/specs/2026-12-06-remove-llm-gemini-design.md docs/superpowers/plans/2026-12-06-remove-llm-gemini.md
git commit -m "docs: approve LLM removal design and plan"
```

Expected: commit created on `main` (the docs remain untracked when switching to the upgrade branch).

---

### Task 2: Remove the LLM from the main runtime

**Files:**
- Delete: `agents/llm_agent.py`
- Modify: `core/models.py`, `agents/risk_agent.py`, `runner.py`, `core/state_store.py`, `main.py`, `selftest.py`

**Interfaces:**
- Consumes: current `TradePlan(symbol, action, direction, volume, sl, tp, atr, entry_hint, consensus, review, reason, created_at)`.
- Produces:
  - `TradePlan(symbol, action="none", direction=0, volume=0.0, sl=0.0, tp=0.0, atr=0.0, entry_hint=0.0, consensus=Consensus(), reason="", created_at=time.time())`
  - `RiskAgent.build_plan(ctx, df, agent_cfg, consensus, account) -> TradePlan`
  - `StateStore.decision(*, symbol, action, direction, volume, sl, tp, strength, confidence, reason, executed)` writing `""` for the two legacy columns.

- [ ] **Step 1: Delete the Gemini client**

```powershell
git rm agents/llm_agent.py
```

Expected: file removed from the index.

- [ ] **Step 2: Remove `LlmReview` and `TradePlan.review` from `core/models.py`**

Delete the `LlmReview` dataclass, the `review` field and the `| llm=...` fragment in `summary()`. Keep every other field and the `to_dict()` behavior.

- [ ] **Step 3: Remove the review argument from `agents/risk_agent.py`**

Change `build_plan` to the signature above. Delete `_llm_last`, the resize block, the advisory-veto note and `review=review` from the `TradePlan` construction. Keep the `reason_bits` consensus/sizing logic.

- [ ] **Step 4: Remove the LLM stage from `runner.py`**

Delete the `LlmAgent` import and `self.llm` instance; delete the review block, `report["llm"]`, `_eval(..., "gemini", ...)`, both `require_llm_approval` branches, and the `llm_comment` field in the live-board payload. Drop the `review` parameter from `_record` and update every call site; delete its `action == "vetoed"` Telegram branch. Call `build_plan(ctx, closed_df, a, consensus, account)` and update `state_store.decision(...)` calls to the new signature.

- [ ] **Step 5: Keep the legacy SQLite columns in `core/state_store.py`**

Keep `llm_action TEXT, llm_comment TEXT` in `CREATE TABLE`. Change `decision()` to drop those parameters and insert `'', ''` in their positions. Do not migrate, drop or backfill.

- [ ] **Step 6: Clean `main.py` and `selftest.py`**

`main.py`: delete the `llm_key_check` step (renumber the remaining steps to `/3`), delete `load_api_key`, remove `LlmReview` from `cmd_testorder` and the `review=` argument, and remove `llm=...` from the status line.

`selftest.py`: delete the `load_api_key`/`LlmAgent` imports, the Gemini key print and the whole LLM review block; keep quant, backtest and risk-sizing checks.

- [ ] **Step 7: Verify the runtime has no LLM references**

```powershell
git grep -n -E "LlmReview|llm_agent|self\.llm|size_multiplier|used_llm|require_llm_approval|llm_action" -- core agents runner.py main.py selftest.py
python -c "from core.models import TradePlan; p=TradePlan('XAUUSD'); d=p.to_dict(); assert 'review' not in d; print(p.summary())"
python selftest.py
python main.py check
```

Expected: grep returns nothing (except the legacy SQL column names in `state_store.py`); the one-liner prints a plan without `llm=`; selftest prints quant/backtest/risk results and no Gemini line; check exits 0 with three steps.

- [ ] **Step 8: Commit**

```powershell
git add -A core agents runner.py main.py selftest.py
git commit -m "refactor: remove the LLM review from the main runtime"
```

---

### Task 3: Remove the LLM from the main UI, config and docs

**Files:**
- Modify: `dashboard.py`, `config.example.json`, `README.md`, `backtest/backtest.py`, `backtest/tune.py`, `agents/kronos_agent.py`

**Interfaces:**
- Consumes: the runtime produced by Task 2.
- Produces: a dashboard snapshot with no `llm_*` keys and an example config with no `llm` section.

- [ ] **Step 1: Remove the dashboard LLM surfaces**

In `dashboard.py`: delete `llm_model`/`llm_enabled` from the snapshot payload, the `llmstate` KPI text, the `LLM veto` filter, the `LLM` table column and cell, the `AI:` status line, and the `d.llm` chip logic. Keep the decisions table and all non-LLM cards.

- [ ] **Step 2: Remove the config keys**

In `config.example.json`: delete the whole `llm` object and `trading.require_llm_approval`. Do not touch the local `config.json`.

- [ ] **Step 3: Update the user-facing text**

`README.md`: remove the Gemini committee from the architecture diagram and prose, replace the “Keys (LLM, optional Telegram)” section with Telegram-only guidance, and update the limitations line that mentions the live LLM committee.

`backtest/backtest.py`, `backtest/tune.py`: remove “LLM veto/committee” from the honesty notes; the replay remains quant(+Kronos).

`agents/kronos_agent.py`: replace “context for the LLM committee” comments with plain forecast-context wording.

- [ ] **Step 4: Verify**

```powershell
git grep -n -i "llm\|gemini" -- dashboard.py config.example.json README.md backtest agents/kronos_agent.py
python -c "import json; c=json.load(open('config.example.json')); assert 'llm' not in c and 'require_llm_approval' not in c['trading']; print('config ok')"
python -c "import dashboard; print('dashboard imports ok')"
```

Expected: grep returns nothing; both one-liners print OK.

- [ ] **Step 5: Commit**

```powershell
git add dashboard.py config.example.json README.md backtest agents/kronos_agent.py
git commit -m "refactor: remove LLM surfaces from the main dashboard and docs"
```

---

### Task 4: Verify and push `main`

**Files:**
- No source changes expected.

**Interfaces:**
- Consumes: Tasks 2–3.
- Produces: a pushed `main` commit with a clean tree.

- [ ] **Step 1: Run the full main smoke suite**

```powershell
python main.py check
python selftest.py
python -c "import json; c=json.load(open('config.json')); assert 'llm' in c; print('old config still loads')"
```

Expected: check exit 0 with no LLM step; selftest passes without a Gemini line; the untouched `config.json` still loads.

- [ ] **Step 2: Run a bounded dry-run**

```powershell
$p = Start-Process python -ArgumentList "main.py","run","--dry-run" -RedirectStandardOutput state\llm_removal_dryrun.out.log -RedirectStandardError state\llm_removal_dryrun.err.log -PassThru
Start-Sleep -Seconds 35
Stop-Process -Id $p.Id -ErrorAction SilentlyContinue
Get-Content state\llm_removal_dryrun.err.log -Tail 40
Select-String -Path state\llm_removal_dryrun.*.log -Pattern "llm|gemini|generativelanguage" -CaseSensitive:$false
```

Expected: `DRY-RUN: no real orders will be sent`, no telemetry to Gemini, and no `llm`/`gemini` log lines.

- [ ] **Step 3: Confirm no secret or data changes**

```powershell
git status --short
git diff --stat HEAD
(Get-FileHash config.json -Algorithm SHA256).Hash
```

Expected: only intended files; config hash matches Task 1; no `state/` files staged.

- [ ] **Step 4: Secret audit**

```powershell
git grep -n -i -E "AIza[0-9A-Za-z_-]{20,}|gemini_api_key|GEMINI_API_KEY" -- .
```

Expected: no hits in tracked files.

- [ ] **Step 5: Push**

```powershell
git push origin main
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

Expected: local and remote hashes match; push succeeds without force.

---

### Task 5: Remove the LLM from the upgrade core

**Files:**
- Delete: `agents/llm_agent.py`, `tests/test_llm_advisory.py`
- Modify: `core/models.py`, `agents/risk_agent.py`, `runner.py`, `core/state_store.py`, `core/config_schema.py`, `main.py`, `selftest.py`, `dashboard.py`, `config.example.json`, `research/backtest.py`, `research/tune.py`
- Test: `tests/test_closed_bar.py`, `tests/test_sizing_execution.py`, `tests/test_config_schema.py`

**Interfaces:**
- Consumes: Task 2’s interfaces, plus the upgrade-only `build_plan(..., atr: float | None = None)`.
- Produces: `RiskAgent.build_plan(ctx, df, agent_cfg, consensus, account, atr=None)`; `validate_config` that ignores `llm` and `require_llm_approval`.

- [ ] **Step 1: Switch cleanly**

```powershell
git switch upgrade/performance-reliability
git status --short --branch
```

Expected: branch tip `e477223`; only ignored/untracked build artifacts. If `web/node_modules` or `web/dist` blocks the switch, move them to `state/` first; they are generated.

- [ ] **Step 2: Delete the client and the LLM test**

```powershell
git rm agents/llm_agent.py tests/test_llm_advisory.py
```

- [ ] **Step 3: Apply the core removals**

Repeat Task 2 Steps 2–6, preserving the upgrade-only `atr` parameter and the sizing note in `build_plan`. Also repeat Task 2 Step 3's dashboard removal for the upgrade `dashboard.py`, delete the `llm` block and `require_llm_approval` from `config.example.json`, and remove LLM wording from `research/backtest.py` / `research/tune.py` notes. In `core/config_schema.py`, delete the `llm` default/default-validation and the `require_llm_approval` rule; leave unknown top-level keys tolerated.

- [ ] **Step 4: Update the core tests**

- `test_closed_bar.py`: drop the `LlmReview` import and argument; call `build_plan(..., consensus, account, atr=...)`.
- `test_sizing_execution.py`: same; assert the volume equals the deterministic risk size.
- `test_config_schema.py`: delete the LLM cases; add `test_config_without_llm_still_validates` loading `config.example.json`.
- `test_main_commands.py`: drop the `require_llm_approval` fixture key.

- [ ] **Step 5: Run the core tests**

```powershell
python -m pytest tests/test_closed_bar.py tests/test_sizing_execution.py tests/test_config_schema.py tests/test_main_commands.py -q
```

Expected: all pass.

- [ ] **Step 6: Commit**

```powershell
git add -A core agents runner.py main.py selftest.py dashboard.py config.example.json research tests
git commit -m "refactor: remove the LLM review from the upgrade core"
```

---

### Task 6: Remove the LLM from the upgrade API

**Files:**
- Modify: `api/services/committee_service.py`, `api/services/funnel_service.py`, `api/services/settings_service.py`, `api/services/strategies_service.py`, `api/routers/research.py`
- Test: `tests/test_api_foundation.py`, `tests/test_funnel.py`, `tests/test_manifest.py`, `tests/test_journal_schema.py` (create)

**Interfaces:**
- Consumes: `TradePlan` without `review`, `StateStore.decision` without LLM parameters.
- Produces:
  - `/committee` response keys `decisions`, `decisions_available`, `decisions_reason` (list rows `{ts, symbol, action, direction, volume, reason, executed}`); no `reviews`, `llm_action`, `llm_comment`.
  - `FunnelService.STAGES` with six entries: signal, agents, kronos, risk, execution, closed.

- [ ] **Step 1: Remove the API fields**

`committee_service.py`: drop `llm`/`llm_comment` from rows.
`funnel_service.py`: remove `("gemini", "Gemini review")` from `STAGES`; keep `"veto"` in `_REJECT` for historical rows; update the module docstring.
`settings_service.py`: delete `trading.require_llm_approval` and both `llm.*` patch keys plus the `llm` block in `public()`.
`strategies_service.py`: delete the lone LLM reference.
`research.py`: replace the LLM-filtered `reviews` builder with the last 40 `journal.decisions` returned as `decisions`; update the `/funnel` docstring.

- [ ] **Step 2: Update the API tests**

`test_api_foundation.py`: seed rows without `llm_action`/`llm_comment`; assert `payload["decisions"][0]["reason"]`.
`test_funnel.py`: remove the gemini seed row; expect 9 evaluations and 7 XAUUSD rows; stage list without gemini; delete the gemini-veto test.
`test_manifest.py`: rename the sample `llm` config key to `news` so the fixture is not LLM-themed; keep the hash assertions.

Add `tests/test_journal_schema.py`:

```python
import sqlite3
from core.state_store import StateStore


def test_old_decisions_table_accepts_new_writer(tmp_path):
    db = sqlite3.connect(tmp_path / "old.sqlite")
    db.execute("""CREATE TABLE decisions (
        ts REAL, symbol TEXT, action TEXT, direction INTEGER, volume REAL,
        sl REAL, tp REAL, strength REAL, confidence REAL,
        llm_action TEXT, llm_comment TEXT, reason TEXT, executed INTEGER)""")
    db.commit(); db.close()
    store = StateStore(str(tmp_path / "old.sqlite"))
    try:
        store.decision(symbol="XAUUSD", action="buy", direction=1, volume=0.1,
                       sl=1.0, tp=2.0, strength=0.5, confidence=0.6,
                       reason="test", executed=False)
        row = store.recent_decisions(limit=1)[0]
        assert row["llm_action"] == ""
        assert row["llm_comment"] == ""
    finally:
        store.close()
```

- [ ] **Step 3: Run the API tests**

```powershell
python -m pytest tests/test_api_foundation.py tests/test_funnel.py tests/test_manifest.py tests/test_journal_schema.py -q
```

Expected: all pass.

- [ ] **Step 4: Commit**

```powershell
git add api tests/test_api_foundation.py tests/test_funnel.py tests/test_manifest.py tests/test_journal_schema.py
git commit -m "refactor: remove LLM fields from the upgrade API"
```

---

### Task 7: Remove the LLM from the React app

**Files:**
- Modify: `web/src/lib/types.ts`, `web/src/pages/Committee.tsx`, `web/src/pages/Committee.test.tsx`, `web/src/pages/Funnel.tsx`, `web/src/pages/Funnel.test.tsx`, `web/src/pages/LiveTrading.tsx`, `web/src/pages/Settings.tsx`, `web/src/test/setup.ts`

**Interfaces:**
- Consumes: `/committee` `decisions` contract and six-stage funnel from Task 6.
- Produces: a UI with no LLM labels, fields or settings; production build passes.

- [ ] **Step 1: Update the types**

Remove `llm_action`/`llm_comment` from every interface. Rename `reviews`/`reviews_available`/`reviews_reason` to `decisions`/`decisions_available`/`decisions_reason`, matching the API from Task 6.

- [ ] **Step 2: Update the pages**

`Committee.tsx`: remove the LLM comment card and the LLM review table; render the decision journal from `decisions` with action/reason/executed. Update empty-state copy to “No decisions recorded yet.”
`LiveTrading.tsx`: remove the `LLM {action}` badge; fall back to `reason`/event detail.
`Funnel.tsx`: remove the Gemini stage label/description; rely on the six-stage payload.
`Settings.tsx`: remove the LLM/Gemini settings group and any `llm.*` patch keys.
`setup.ts`: remove LLM fixtures.

- [ ] **Step 3: Update the tests**

Remove LLM fixtures and assertions; assert the Committee page shows a decision reason and does not contain `LLM`/`Gemini`; assert the funnel has six stages.

- [ ] **Step 4: Run the frontend checks**

```powershell
cd web
npm test -- --run
npm run build
cd ..
```

Expected: tests pass and Vite build succeeds.

- [ ] **Step 5: Commit**

```powershell
git add web
git commit -m "refactor: remove LLM panels from the dashboard"
```

---

### Task 8: Verify the upgrade branch, document, and push

**Files:**
- Modify: `README.md`, `UPGRADE_ROADMAP.md`, `docs/reports/README.md`, `docs/reports/upgrade-performance-reliability.md`

**Interfaces:**
- Consumes: Tasks 5–7.
- Produces: a verified, pushed upgrade branch with a dated removal note.

- [ ] **Step 1: Update current docs**

Remove Gemini from the README architecture/keys/status sections. Add one dated line at the top of `UPGRADE_ROADMAP.md` and the two report indexes: “Gemini/LLM removed 2026-12-06; historical references below describe the prior system.” Do not rewrite historical result tables.

- [ ] **Step 2: Run the full backend suite**

```powershell
python -m pytest -q
```

Expected: all pass; the count is the old 330 minus the deleted LLM advisory tests, plus any new config-absence test.

- [ ] **Step 3: Run the full frontend suite and build**

```powershell
cd web
npm test -- --run
npm run build
cd ..
```

Expected: pass.

- [ ] **Step 4: Check the untouched config and DB**

```powershell
python main.py check
python -c "import json; c=json.load(open('config.json')); assert 'llm' in c; print('old config still loads')"
python -c "import sqlite3; db=sqlite3.connect('state/agents.sqlite'); cols=[r[1] for r in db.execute('pragma table_info(decisions)')]; assert 'llm_action' in cols and 'llm_comment' in cols; print('legacy columns intact')"
```

Expected: check exit 0 with no LLM step; old config loads; legacy columns exist.

- [ ] **Step 5: Replay parity**

```powershell
python main.py backtest --symbol XAUUSD --bars 500 2>&1 | Tee-Object state\llm_removal_backtest_after.txt
```

Expected: trades, win rate, total R and PF match `state/llm_removal_backtest_before.txt`; if the baseline used different bars, rerun the baseline on the pre-removal commit before comparing. Record any difference and explain it.

- [ ] **Step 6: Bounded dry-run**

```powershell
$p = Start-Process python -ArgumentList "main.py","run","--dry-run" -RedirectStandardOutput state\llm_removal_upgrade_dryrun.out.log -RedirectStandardError state\llm_removal_upgrade_dryrun.err.log -PassThru
Start-Sleep -Seconds 35
Stop-Process -Id $p.Id -ErrorAction SilentlyContinue
Select-String -Path state\llm_removal_upgrade_dryrun.*.log -Pattern "llm|gemini|generativelanguage" -CaseSensitive:$false
```

Expected: no matches; runner logs DRY-RUN.

- [ ] **Step 7: Grep and secret audit**

```powershell
git grep -n -i "llm\|gemini" -- "*.py" "*.ts" "*.tsx" "*.json"
git grep -n -i -E "AIza[0-9A-Za-z_-]{20,}|gemini_api_key|GEMINI_API_KEY" -- .
```

Expected: only the legacy SQL column names in `core/state_store.py` (if kept) and historical docs; no secrets.

- [ ] **Step 8: Commit and push**

```powershell
git add README.md UPGRADE_ROADMAP.md docs/reports
git commit -m "docs: record the LLM removal"
git status --short
git push origin upgrade/performance-reliability
git rev-parse HEAD
git ls-remote origin refs/heads/upgrade/performance-reliability
```

Expected: clean tree; local and remote tips match; no force.

---

## Final verification

- [ ] `main` and `upgrade/performance-reliability` both pushed.
- [ ] No Gemini/LLM runtime code, config example, API field or UI label remains.
- [ ] Both branches pass their check suites; frontend tests/build pass on upgrade.
- [ ] Old `config.json` and old SQLite rows still work.
- [ ] `config.json` hash unchanged; no tracked `state/` files; generated audit logs are ignored; no secrets committed.
- [ ] Strategy verdict remains **NO CHANGE**.
