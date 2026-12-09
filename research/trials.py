"""Append-only trial registry for research experiments.

Every test is a trial.  Selection bias is a function of how many ideas were
tried, including abandoned ones, so the registry records the hypothesis, data
and code fingerprints, config, gate and outcome *before* a result can be
cherry-picked.  Rows are JSON Lines and never edited in place: an update appends
a new revision with the same ``trial_id``.  ``load_trials`` returns the latest
revision; ``load_history`` returns every revision.

Default location: ``research/trials/trials.jsonl`` (git-tracked).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import logging
import os
import re
from collections import Counter
from datetime import datetime, timezone

log = logging.getLogger("trials")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIALS_DIR = os.path.join(ROOT, "research", "trials")
DEFAULT_PATH = os.path.join(TRIALS_DIR, "trials.jsonl")
SCHEMA_VERSION = 1
DECISIONS = ("pending", "pass", "fail", "inconclusive")

REQUIRED_FIELDS = (
    "trial_id", "created_at", "hypothesis", "family", "data_fingerprint",
    "code_digest", "symbols", "timeframe", "period", "config", "seeds",
    "metrics", "gate", "decision",
)


def _now() -> str:
    return (datetime.now(timezone.utc).replace(microsecond=0)
            .isoformat().replace("+00:00", "Z"))


def _slug(text: str, limit: int = 40) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return (clean[:limit].strip("-") or "trial")


def make_trial_id(*, hypothesis: str, family: str,
                  created_at: str | None = None) -> str:
    """Human-readable, date-prefixed trial id."""
    stamp = str(created_at or _now())[:10]
    return f"{stamp}-{_slug(family, 20)}-{_slug(hypothesis, 40)}"


def new_trial(
    *,
    hypothesis: str,
    family: str,
    symbols,
    timeframe: str,
    period,
    data_fingerprint: str,
    code_digest: str,
    config: dict | None = None,
    seeds=None,
    metrics: dict | None = None,
    gate: dict | None = None,
    decision: str = "pending",
    author: str = "",
    notes: str = "",
    trial_id: str | None = None,
    created_at: str | None = None,
) -> dict:
    """Build a schema-shaped trial with a pending decision by default."""
    created = str(created_at or _now())
    trial = {
        "schema_version": SCHEMA_VERSION,
        "revision": 1,
        "trial_id": str(trial_id or make_trial_id(
            hypothesis=hypothesis, family=family, created_at=created)),
        "created_at": created,
        "updated_at": None,
        "author": str(author or ""),
        "hypothesis": str(hypothesis or "").strip(),
        "family": str(family or "").strip(),
        "data_fingerprint": str(data_fingerprint or ""),
        "code_digest": str(code_digest or ""),
        "symbols": [str(symbol).upper() for symbol in (symbols or [])],
        "timeframe": str(timeframe or "").upper(),
        "period": [str(value) for value in (period or [])],
        "config": copy.deepcopy(dict(config or {})),
        "seeds": [int(value) for value in (seeds or [])],
        "metrics": copy.deepcopy(dict(metrics or {})),
        "gate": copy.deepcopy(dict(gate or {})),
        "decision": str(decision or "pending").lower(),
        "notes": str(notes or ""),
    }
    errors = validate_trial(trial)
    if errors:
        raise ValueError("invalid trial: " + "; ".join(errors))
    return trial


def validate_trial(trial: dict) -> list[str]:
    """Return every schema problem; an empty list means valid."""
    errors: list[str] = []
    if not isinstance(trial, dict):
        return ["trial must be a JSON object"]
    for field in REQUIRED_FIELDS:
        if field not in trial:
            errors.append(f"missing field: {field}")
    if errors:
        return errors
    if not str(trial.get("trial_id") or "").strip():
        errors.append("trial_id must be non-empty")
    if not str(trial.get("hypothesis") or "").strip():
        errors.append("hypothesis must be non-empty")
    if not str(trial.get("family") or "").strip():
        errors.append("family must be non-empty")
    if not isinstance(trial.get("symbols"), list) or not trial["symbols"]:
        errors.append("symbols must be a non-empty list")
    if not isinstance(trial.get("period"), list) or len(trial["period"]) != 2:
        errors.append("period must be a two-element list")
    if not isinstance(trial.get("config"), dict):
        errors.append("config must be an object")
    if not isinstance(trial.get("seeds"), list):
        errors.append("seeds must be a list")
    if not isinstance(trial.get("metrics"), dict):
        errors.append("metrics must be an object")
    if not isinstance(trial.get("gate"), dict):
        errors.append("gate must be an object")
    if str(trial.get("decision") or "").lower() not in DECISIONS:
        errors.append("decision must be one of " + ", ".join(DECISIONS))
    try:
        revision = int(trial.get("revision", 1))
    except (TypeError, ValueError):
        revision = 0
    if revision < 1:
        errors.append("revision must be a positive integer")
    return errors


def _read_rows(path: str) -> list[dict]:
    if not os.path.isfile(path):
        return []
    rows: list[dict] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                log.warning("%s:%d: invalid JSON (%s)", path, line_number, exc)
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _append(path: str, trial: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload = json.dumps(trial, sort_keys=True, separators=(",", ":"))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(payload + "\n")


def register_trial(trial: dict, *, path: str = DEFAULT_PATH) -> dict:
    """Append a new trial (revision 1); reject duplicate ids."""
    errors = validate_trial(trial)
    if errors:
        raise ValueError("invalid trial: " + "; ".join(errors))
    existing = {row.get("trial_id") for row in _read_rows(path)}
    if trial["trial_id"] in existing:
        raise ValueError(f"trial already exists: {trial['trial_id']}")
    _append(path, trial)
    return trial


def update_trial(trial_id: str, patch: dict, *,
                 path: str = DEFAULT_PATH,
                 decision: str | None = None,
                 notes: str | None = None) -> dict:
    """Append a new revision with ``patch`` applied; never edit history."""
    latest = {row["trial_id"]: row for row in load_trials(path=path)}
    if trial_id not in latest:
        raise KeyError(f"unknown trial: {trial_id}")
    updated = copy.deepcopy(latest[trial_id])
    for key, value in dict(patch or {}).items():
        if key in ("trial_id", "revision", "created_at"):
            continue
        updated[key] = copy.deepcopy(value)
    if decision is not None:
        updated["decision"] = str(decision).lower()
    if notes is not None:
        updated["notes"] = str(notes)
    updated["trial_id"] = trial_id
    updated["revision"] = int(latest[trial_id].get("revision", 1)) + 1
    updated["updated_at"] = _now()
    errors = validate_trial(updated)
    if errors:
        raise ValueError("invalid trial update: " + "; ".join(errors))
    _append(path, updated)
    return updated


def load_trials(*, path: str = DEFAULT_PATH) -> list[dict]:
    """Latest revision per trial, ordered by creation time."""
    latest: dict[str, dict] = {}
    for row in _read_rows(path):
        trial_id = str(row.get("trial_id") or "")
        if not trial_id:
            continue
        current = latest.get(trial_id)
        if current is None or int(row.get("revision", 1) or 1) >= int(
                current.get("revision", 1) or 1):
            latest[trial_id] = row
    return sorted(latest.values(), key=lambda row: str(row.get("created_at") or ""))


def load_history(*, path: str = DEFAULT_PATH) -> list[dict]:
    """Every appended revision, in file order."""
    return _read_rows(path)


def summary_trials(trials: list[dict] | None = None, *,
                   path: str = DEFAULT_PATH) -> dict:
    rows = trials if trials is not None else load_trials(path=path)
    decisions = Counter(str(row.get("decision") or "unknown") for row in rows)
    families = Counter(str(row.get("family") or "unknown") for row in rows)
    return {
        "total": len(rows),
        "by_decision": dict(sorted(decisions.items())),
        "by_family": dict(sorted(families.items())),
        "pending": [row.get("trial_id") for row in rows
                    if str(row.get("decision")) == "pending"],
    }


def outcome_from_report(report: dict) -> dict:
    """Turn a ``research.tune`` report into registry metrics/gates/decision."""
    winner = report.get("winner") or {}
    label = str(winner.get("label") or "")
    holdout = report.get("holdout") or {}
    row = holdout.get(label) if label else None
    metrics = dict((row or {}).get("metrics") or {})
    gates = report.get("gates") or []
    approved = bool(report.get("approved"))
    if approved:
        decision = "pass"
    elif label:
        decision = "fail"
    else:
        decision = "inconclusive"
    return {
        "metrics": {
            "trades": int(metrics.get("trades") or 0),
            "pnl": float(metrics.get("pnl") or 0.0),
            "profit_factor": float(metrics.get("profit_factor") or 0.0),
            "win_rate_pct": float(metrics.get("win_rate_pct") or 0.0),
            "avg_pnl_per_trade": float(metrics.get("avg_pnl_per_trade") or 0.0),
            "max_drawdown_sum_per_symbol": float(
                metrics.get("max_drawdown_sum_per_symbol") or 0.0),
        },
        "gate": {
            "approved": approved,
            "gates": [{"name": gate.get("name"),
                       "passed": bool(gate.get("passed"))}
                      for gate in gates],
        },
        "decision": decision,
        "config": {"winner": label,
                   "suggestion": copy.deepcopy(report.get("suggestion") or {})},
        "notes": str(report.get("reason") or label or "no winner"),
    }


def _digest(value) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _report_period(report: dict, data: dict) -> list[str]:
    """First and last bar timestamps, from manifests or the split dates."""
    firsts = [str(summary.get("first")) for summary in data.values()
              if summary.get("first")]
    lasts = [str(summary.get("last")) for summary in data.values()
             if summary.get("last")]
    if not firsts or not lasts:
        split_dates = report.get("split_dates") or {}
        firsts = [str(window.get("start"))
                  for window in split_dates.values() if window.get("start")]
        lasts = [str(window.get("end"))
                 for window in split_dates.values() if window.get("end")]
    return [min(firsts), max(lasts)] if firsts and lasts else ["", ""]


def trial_from_study_report(
    report: dict,
    *,
    family: str = "tuning",
    hypothesis: str | None = None,
    author: str = "",
    created_at: str | None = None,
) -> dict:
    """Build a registry trial from a ``research.tune`` report.

    The fingerprint covers the replayed bar data and the code tree, and the
    trial id carries a short run digest so a re-run is a distinct trial rather
    than a silent edit of the earlier result.
    """
    manifest = dict(report.get("manifest") or {})
    data = dict(manifest.get("data") or {})
    symbols = [str(symbol).upper()
               for symbol in (report.get("symbols") or manifest.get("symbols")
                              or data)]
    data_fingerprint = _digest({
        symbol: (data.get(symbol) or {}).get("sha256")
        for symbol in symbols})
    code_digest = str((manifest.get("code") or {}).get("source_sha256") or "")
    outcome = outcome_from_report(report)
    created = str(created_at or _now())
    label = str(outcome["config"]["winner"] or "no-winner")
    run_digest = _digest({
        "data": data_fingerprint,
        "code": code_digest,
        "winner": label,
        "generated": report.get("generated"),
        "costs": report.get("costs"),
    })[:8]
    trial_id = f"{make_trial_id(hypothesis=hypothesis or family, family=family, created_at=created)}-{run_digest}"
    config = {
        "winner": label,
        "suggestion": copy.deepcopy(outcome["config"]["suggestion"]),
        "costs": copy.deepcopy(report.get("costs") or {}),
        "top_k": report.get("top_k"),
        "frequency_floor_per_1000_bars": report.get(
            "frequency_floor_per_1000_bars"),
        "min_holdout_pf": report.get("min_holdout_pf"),
        "min_holdout_expectancy": report.get("min_holdout_expectancy"),
        "split": copy.deepcopy(report.get("split") or {}),
    }
    return new_trial(
        trial_id=trial_id,
        created_at=created,
        author=author,
        hypothesis=hypothesis or (
            "the validation-selected weights, threshold and exit variant beat "
            "the live baseline on the untouched holdout after costs"),
        family=family,
        symbols=symbols or ["XAUUSD"],
        timeframe=str(report.get("timeframe") or manifest.get("timeframe")
                      or "M15"),
        period=_report_period(report, data),
        data_fingerprint=data_fingerprint,
        code_digest=code_digest,
        config=config,
        seeds=[],
        metrics=outcome["metrics"],
        gate=outcome["gate"],
        decision=outcome["decision"],
        notes=outcome["notes"],
    )


def record_study_report(
    report: dict,
    *,
    path: str = DEFAULT_PATH,
    family: str = "tuning",
    hypothesis: str | None = None,
    author: str = "",
) -> dict:
    """Append a study result; an identical run id becomes a new revision."""
    trial = trial_from_study_report(
        report, family=family, hypothesis=hypothesis, author=author)
    existing = {row.get("trial_id") for row in load_trials(path=path)}
    if trial["trial_id"] not in existing:
        return register_trial(trial, path=path)
    return update_trial(
        trial["trial_id"],
        {"metrics": trial["metrics"], "gate": trial["gate"],
         "config": trial["config"], "notes": trial["notes"]},
        path=path, decision=trial["decision"])


def _print_trial(row: dict) -> None:
    metrics = row.get("metrics") or {}
    print("%s | %s | %-10s | trades=%s pnl=%s" % (
        row.get("trial_id"), row.get("family"), row.get("decision"),
        metrics.get("trades", 0), metrics.get("pnl", 0.0)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Append-only research trial registry")
    parser.add_argument("--path", default=DEFAULT_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    register = sub.add_parser("register", help="append a trial JSON file")
    register.add_argument("file", help="path to a complete trial JSON object")

    update = sub.add_parser("update", help="append a new revision")
    update.add_argument("trial_id")
    update.add_argument("--decision", choices=DECISIONS, default=None)
    update.add_argument("--notes", default=None)
    update.add_argument("--patch", default=None,
                        help="JSON object merged into the latest revision")

    listing = sub.add_parser("list", help="show the latest revision per trial")
    listing.add_argument("--family", default=None)
    listing.add_argument("--decision", choices=DECISIONS, default=None)
    listing.add_argument("--history", action="store_true")

    sub.add_parser("summary", help="counts by family and decision")

    args = parser.parse_args(argv)
    if args.command == "register":
        with open(args.file, "r", encoding="utf-8") as handle:
            trial = json.load(handle)
        register_trial(trial, path=args.path)
        print(trial["trial_id"])
        return 0
    if args.command == "update":
        patch = json.loads(args.patch) if args.patch else {}
        updated = update_trial(args.trial_id, patch, path=args.path,
                               decision=args.decision, notes=args.notes)
        print(f"{updated['trial_id']} revision {updated['revision']}")
        return 0
    if args.command == "list":
        rows = (load_history(path=args.path) if args.history
                else load_trials(path=args.path))
        for row in rows:
            if args.family and row.get("family") != args.family:
                continue
            if args.decision and row.get("decision") != args.decision:
                continue
            _print_trial(row)
        return 0
    summary = summary_trials(path=args.path)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
