"""Read-only view of the Kronos forecast accuracy scorecard.

``core.kronos_score.summary()`` is the single source of truth so the console
reports exactly the same hit rates, horizon split, calibration and pending
queue as the legacy dashboard and never recomputes a different statistic.  The
service only normalises the payload shape for the API; it never writes state
and never feeds back into Kronos' vote weight or any trading control.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable

SOURCE = "state/kronos_score.json"


def _score_file_error(path: Path) -> str | None:
    """Distinguish a missing scorecard (legitimately empty) from a bad file."""
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"Kronos scorecard unreadable: {exc}"
    try:
        data = json.loads(raw)
    except ValueError as exc:
        return f"Kronos scorecard unreadable: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        return "Kronos scorecard has an unknown shape"
    return None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _count(value: Any) -> int:
    number = _number(value)
    return int(number) if number is not None else 0


def _stats(raw: Any) -> dict:
    row = raw if isinstance(raw, dict) else {}
    return {
        "graded": _count(row.get("graded")),
        "hits": _count(row.get("hits")),
        "hit_rate": _number(row.get("hit_rate")),
        "avg_realized_pct": _number(row.get("avg_realized_pct")),
        "avg_error_pct": _number(row.get("avg_error_pct")),
    }


def _stat_sort_key(key: str) -> tuple[int, str]:
    text = str(key)
    try:
        return (int(text), text)
    except ValueError:
        return (10**9, text)


def _stats_map(raw: Any, *, numeric_keys: bool = False) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    items = [(str(key), value) for key, value in raw.items()]
    if numeric_keys:
        items.sort(key=lambda pair: _stat_sort_key(pair[0]))
    else:
        items.sort(key=lambda pair: pair[0])
    return {key: _stats(value) for key, value in items}


def _calibration(raw: Any) -> dict:
    row = raw if isinstance(raw, dict) else {}
    bins: list[dict] = []
    for item in row.get("bins") or []:
        if not isinstance(item, dict):
            continue
        bins.append({
            "bin": _count(item.get("bin")),
            "low": _number(item.get("low")),
            "high": _number(item.get("high")),
            "count": _count(item.get("count")),
            "mean_predicted": _number(item.get("mean_predicted")),
            "observed": _number(item.get("observed")),
        })
    return {
        "n": _count(row.get("n")),
        "brier": _number(row.get("brier")),
        "ece": _number(row.get("ece")),
        "base_rate": _number(row.get("base_rate")),
        "bins": bins,
    }


def _calibration_map(raw: Any) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    items = sorted(((str(key), value) for key, value in raw.items()),
                   key=lambda pair: _stat_sort_key(pair[0]))
    return {key: _calibration(value) for key, value in items}


def _recent(raw: Any) -> list[dict]:
    rows: list[dict] = []
    if not isinstance(raw, list):
        return rows
    for item in raw:
        if not isinstance(item, dict):
            continue
        direction = _number(item.get("dir"))
        hit = _number(item.get("hit"))
        runs = _number(item.get("runs"))
        symbol = item.get("symbol")
        timeframe = item.get("tf")
        rows.append({
            "symbol": str(symbol) if symbol is not None else None,
            "tf": str(timeframe) if timeframe is not None else None,
            "dir": int(direction) if direction is not None else None,
            "hit": int(hit) if hit in (0.0, 1.0) else None,
            "horizon": _count(item.get("horizon", 1)) or 1,
            "realized_pct": _number(item.get("realized_pct")),
            "agreement": _number(item.get("agreement")),
            "runs": int(runs) if runs is not None else None,
            "graded_at": _number(item.get("graded_at")),
        })
    return rows


def _agreement_split(raw: Any) -> dict | None:
    if not isinstance(raw, dict) or not raw:
        return None
    return {
        "unanimous": _stats(raw.get("unanimous")),
        "split": _stats(raw.get("split")),
    }


class KronosScoreService:
    def __init__(self, root: str | Path,
                 summary_provider: Callable[[], dict] | None = None):
        self.root = Path(root)
        self._summary_provider = summary_provider

    def _read_summary(self) -> dict:
        if self._summary_provider is not None:
            return self._summary_provider()
        from core import kronos_score
        return kronos_score.summary()

    def snapshot(self) -> dict:
        error = _score_file_error(self.root / "state" / "kronos_score.json")
        if error:
            return {"available": False, "source": SOURCE, "reason": error}
        try:
            raw = self._read_summary()
        except Exception as exc:                            # noqa: BLE001
            return {
                "available": False,
                "source": SOURCE,
                "reason": f"Kronos scorecard unavailable: {exc}",
            }
        if not isinstance(raw, dict):
            return {
                "available": False,
                "source": SOURCE,
                "reason": "Kronos scorecard returned an unexpected shape",
            }

        graded = _count(raw.get("graded"))
        pending = _count(raw.get("pending"))
        updated = _number(raw.get("updated"))
        recent = _recent(raw.get("recent"))
        return {
            "available": True,
            "source": SOURCE,
            "has_data": bool(graded or pending or recent or updated),
            "updated": updated,
            "graded": graded,
            "hits": _count(raw.get("hits")),
            "hit_rate": _number(raw.get("hit_rate")),
            "recent_hit_rate": _number(raw.get("recent_hit_rate")),
            "recent_graded": _count(raw.get("recent_graded")),
            "avg_realized_pct": _number(raw.get("avg_realized_pct")),
            "avg_error_pct": _number(raw.get("avg_error_pct")),
            "pending": pending,
            "by_tf": _stats_map(raw.get("by_tf")),
            "by_horizon": _stats_map(raw.get("by_horizon"), numeric_keys=True),
            "calibration": _calibration(raw.get("calibration")),
            "calibration_by_horizon": _calibration_map(
                raw.get("calibration_by_horizon")),
            "agreement_split": _agreement_split(raw.get("agreement_split")),
            "recent": recent,
        }


__all__ = ["KronosScoreService", "SOURCE"]
