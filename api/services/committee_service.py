"""Read the runner's live signal board (``state/live.json``) without inventing data.

This file is written by the runner each poll.  It is not a durable log; the
page labels its age and says "no recent board" when it is old or absent.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class CommitteeService:
    def __init__(self, root: str | Path, config_loader: Callable[[], dict] | None = None,
                 clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self.path = self.root / "state" / "live.json"
        self.config_loader = config_loader or (lambda: {})
        self.clock = clock

    def snapshot(self) -> dict:
        def unavailable(reason: str) -> dict:
            return {
                "available": False,
                "reason": reason,
                "stale": True,
                "age_seconds": None,
                "symbols": {},
            }

        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return unavailable("state/live.json has not been written by the runner")
        except OSError as exc:
            return unavailable(f"live board unreadable: {exc}")
        try:
            data = json.loads(text)
        except ValueError as exc:
            return unavailable(f"live board unreadable: {exc}")
        if not isinstance(data, dict):
            return unavailable("live board has an unknown shape")
        raw_symbols = data.get("symbols")
        if raw_symbols is None:
            raw_symbols = {}
        if not isinstance(raw_symbols, dict):
            return unavailable("live board has an unknown shape")
        ts = _finite(data.get("ts"))

        now = self.clock()
        age = max(0.0, now - ts) if ts else None
        try:
            trading = (self.config_loader() or {}).get("trading") or {}
            poll = _finite(trading.get("poll_seconds")) or 15.0
        except Exception:                                    # noqa: BLE001
            poll = 15.0
        if poll <= 0:
            poll = 15.0
        stale = age is None or age > max(60.0, poll * 4)
        symbols = {}
        for name, row in raw_symbols.items():
            if not isinstance(row, dict):
                continue
            symbols[name] = {
                "price": row.get("price"),
                "atr": row.get("atr"),
                "spread": row.get("spread"),
                "regime": row.get("regime"),
                "direction": row.get("dir"),
                "strength": row.get("strength"),
                "confidence": row.get("conf"),
                "action": row.get("action"),
                "why": row.get("why"),
                "agents": row.get("agents") if isinstance(row.get("agents"), dict) else {},
                "kronos_direction": row.get("kronos_dir"),
                "kronos_summary": row.get("kronos_summary"),
                "kronos_agreement": row.get("kronos_agreement"),
                "kronos_runs": row.get("kronos_runs"),
                "news": row.get("news"),
                "htf": row.get("htf") if isinstance(row.get("htf"), list) else [],
                "forecast_candles": (row.get("forecast_candles")
                                     if isinstance(row.get("forecast_candles"), list)
                                     else []),
            }
        return {
            "available": True,
            "stale": stale,
            "age_seconds": age,
            "mode": data.get("mode"),
            "equity": data.get("equity"),
            "daily_pnl": data.get("daily_pnl"),
            "symbols": symbols,
            "warning": ("live board is stale; start the runner for a fresh board"
                        if stale else None),
        }


__all__ = ["CommitteeService"]
