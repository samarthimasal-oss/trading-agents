"""Per-engine promotion from research to live execution.

A strategy may only reach the live pipeline when **all** of these are true:

1. it is explicitly listed in ``strategies.live_engines``;
2. ``research/strategy_status.json`` marks it ``decision: "pass"`` and
   ``live: true``;
3. the promotion records a trial id and a source digest;
4. the recorded digest matches the running source tree.

Everything else stays research-only.  The default status file deliberately
contains no promoted engine: the current evidence is negative.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from strategies.registry import STRATEGY_CLASSES

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATUS = ROOT / "research" / "strategy_status.json"


@dataclass(frozen=True)
class Promotion:
    engine: str
    requested: bool
    approved: bool
    decision: str
    trial_id: str
    code_digest: str
    reasons: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "engine": self.engine,
            "requested": self.requested,
            "approved": self.approved,
            "decision": self.decision,
            "trial_id": self.trial_id,
            "code_digest": self.code_digest,
            "reasons": list(self.reasons),
        }


def load_status(path: str | os.PathLike | None = None) -> dict:
    target = Path(path) if path else DEFAULT_STATUS
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:                                # noqa: BLE001
        return {}


def _requested(config: dict | None) -> list[str]:
    section = (config or {}).get("strategies") or {}
    raw = section.get("live_engines") or []
    if not isinstance(raw, list):
        return []
    return [str(name).strip() for name in raw if str(name).strip()]


def _entry(status: dict, engine: str) -> dict:
    engines = status.get("engines") if isinstance(status, dict) else None
    if not isinstance(engines, dict):
        return {}
    entry = engines.get(engine)
    return entry if isinstance(entry, dict) else {}


def evaluate_promotions(config: dict | None,
                        status_path: str | os.PathLike | None = None,
                        *, current_digest: str | None = None) -> list[Promotion]:
    """Return one transparent promotion decision per known engine."""
    status = load_status(status_path or (
        (config or {}).get("strategies") or {}).get("promotion_file"))
    requested = set(_requested(config))
    out: list[Promotion] = []
    for engine in STRATEGY_CLASSES:
        entry = _entry(status, engine)
        reasons: list[str] = []
        if engine not in requested:
            reasons.append("not listed in strategies.live_engines")
        decision = str(entry.get("decision") or "research").lower()
        if decision != "pass":
            reasons.append(f"research decision is {decision!r}")
        if not bool(entry.get("live", False)):
            reasons.append("live flag is not true")
        trial_id = str(entry.get("trial_id") or "").strip()
        if not trial_id:
            reasons.append("no validation trial id")
        digest = str(entry.get("code_digest") or "").strip()
        if not digest:
            reasons.append("no source digest")
        elif current_digest is None:
            reasons.append("running source digest is unavailable")
        elif digest != str(current_digest):
            reasons.append("trial digest does not match the running source")
        out.append(Promotion(
            engine=engine,
            requested=engine in requested,
            approved=not reasons,
            decision=decision,
            trial_id=trial_id,
            code_digest=digest,
            reasons=tuple(reasons or ("approved",)),
        ))
    return out


def approved_engines(config: dict | None,
                     status_path: str | os.PathLike | None = None,
                     *, current_digest: str | None = None) -> set[str]:
    return {p.engine for p in evaluate_promotions(
        config, status_path, current_digest=current_digest) if p.approved}


def record_engine_status(engine: str, *, decision: str, live: bool,
                         trial_id: str, code_digest: str, note: str = "",
                         status_path: str | os.PathLike | None = None,
                         updated: str = "") -> dict:
    """Atomically write one engine's promotion record.

    This is a deliberate manual/CLI action.  Nothing in the live loop calls it
    automatically from a backtest result.
    """
    if engine not in STRATEGY_CLASSES:
        raise ValueError(f"unknown engine {engine!r}")
    if decision not in ("research", "pass", "fail", "inconclusive"):
        raise ValueError(f"invalid decision {decision!r}")
    path = Path(status_path) if status_path else DEFAULT_STATUS
    status = load_status(path)
    engines = status.get("engines")
    if not isinstance(engines, dict):
        engines = {}
    engines[engine] = {
        "decision": decision,
        "live": bool(live),
        "trial_id": str(trial_id),
        "code_digest": str(code_digest),
        "note": str(note),
    }
    status["engines"] = engines
    if updated:
        status["updated"] = str(updated)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)
    return status


def promotion_report(config: dict | None,
                     status_path: str | os.PathLike | None = None,
                     *, current_digest: str | None = None) -> dict:
    promotions = evaluate_promotions(config, status_path,
                                     current_digest=current_digest)
    return {
        "current_digest": current_digest,
        "status_file": str(status_path or
                           ((config or {}).get("strategies") or {}).get(
                               "promotion_file") or DEFAULT_STATUS),
        "approved": sorted(p.engine for p in promotions if p.approved),
        "engines": [p.as_dict() for p in promotions],
    }


__all__ = [
    "DEFAULT_STATUS",
    "Promotion",
    "approved_engines",
    "evaluate_promotions",
    "load_status",
    "promotion_report",
    "record_engine_status",
]
