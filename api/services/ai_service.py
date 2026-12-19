"""Read-only AI-veto status for the operator console.

The veto is reject-only: it can refuse an already-selected setup but can never
choose a direction, size, entry, stop or target.  This service reads the
configured model metadata and the runner's latest ``state/live.json`` snapshot;
it never evaluates a model and never mutates anything.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from core.ai_veto import AIVeto

LIVE_STALE_SECONDS = 300.0


class AIService:
    def __init__(self, root: str | Path, config_getter: Callable[[], dict],
                 *, clock: Callable[[], float] = time.time,
                 veto_factory: Callable[..., Any] = AIVeto):
        self.root = Path(root)
        self._config_getter = config_getter
        self._clock = clock
        self._veto_factory = veto_factory
        self._lock = threading.Lock()
        self._key: str | None = None
        self._veto: Any = None

    def _configured_veto(self) -> tuple[Any, str]:
        config_error = ""
        try:
            config = self._config_getter() or {}
        except Exception as exc:                        # noqa: BLE001
            config = {}
            config_error = str(exc)
        section = dict(config.get("ai") or {})
        if not section.get("model_path"):
            section["model_path"] = str(self.root / "models" / "ai_veto.joblib")
        for key in ("model_path", "metadata_path"):
            value = section.get(key)
            if isinstance(value, str) and value and not os.path.isabs(value):
                section[key] = str(self.root / value)
        local = dict(config)
        local["ai"] = section
        key = json.dumps(section, sort_keys=True, default=str)
        with self._lock:
            if self._veto is None or key != self._key:
                self._veto = self._veto_factory(local)
                self._key = key
            return self._veto, config_error

    def status(self) -> dict:
        veto, config_error = self._configured_veto()
        payload = veto.status()
        payload["config_error"] = config_error
        payload["live"] = self._live_snapshot()
        payload["stale_after_seconds"] = LIVE_STALE_SECONDS
        return payload

    def _live_snapshot(self) -> dict:
        def empty(reason: str) -> dict:
            return {
                "available": False,
                "reason": reason,
                "mode": None,
                "ts": None,
                "age_seconds": None,
                "stale": True,
                "ai": None,
                "v2": None,
            }

        path = self.root / "state" / "live.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return empty("state/live.json has not been written by the runner")
        except OSError as exc:
            return empty(f"live board unreadable: {exc}")
        try:
            data = json.loads(text)
        except ValueError as exc:
            return empty(f"live board unreadable: {exc}")
        if not isinstance(data, dict):
            return empty("live board has an unknown shape")
        ts = data.get("ts")
        age_seconds = None
        if isinstance(ts, (int, float)) and not isinstance(ts, bool):
            age_seconds = round(max(0.0, self._clock() - float(ts)), 1)
        return {
            "available": True,
            "mode": data.get("mode"),
            "ts": ts,
            "age_seconds": age_seconds,
            "stale": age_seconds is None or age_seconds > LIVE_STALE_SECONDS,
            "ai": data.get("ai"),
            "v2": data.get("v2"),
        }


__all__ = ["AIService", "LIVE_STALE_SECONDS"]
