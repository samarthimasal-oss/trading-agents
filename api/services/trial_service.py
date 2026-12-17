"""Read-only operational status for the pending pre-registered forward trial.

This service exposes *coverage metadata only*: registration, source-digest
match, evaluation window, cache files and the number/period of fresh bars
collected since the cutoff.  Trades, expectancy, R-multiple and P&L from trial
bars are deliberately not computed or forwarded, so the console cannot be used
to peek at interim trial results before the pre-registered evaluation date.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

ALLOWED_FIELDS = (
    "as_of_utc",
    "trial_id",
    "registered",
    "decision",
    "source_digest_matches",
    "cutoff_utc",
    "earliest_evaluation_utc",
    "evaluation_open",
    "cache_tag",
    "bar_cache_exists",
    "signal_cache_exists",
    "cache_status",
    "fresh_bars",
    "cache_period",
)

SOURCE = "scripts.legacy_london_tp4 status"


class TrialService:
    def __init__(self, root: str | Path,
                 status_provider: Callable[[], dict] | None = None):
        self.root = Path(root)
        self._status_provider = status_provider

    def _read_status(self) -> dict:
        if self._status_provider is not None:
            return self._status_provider()
        from scripts import legacy_london_tp4
        return legacy_london_tp4._status_payload()

    def status(self) -> dict:
        try:
            raw = self._read_status()
        except Exception as exc:                            # noqa: BLE001
            return {
                "available": False,
                "source": SOURCE,
                "reason": f"trial status unavailable: {exc}",
            }
        if not isinstance(raw, dict):
            return {
                "available": False,
                "source": SOURCE,
                "reason": "trial status returned an unexpected shape",
            }
        payload: dict[str, Any] = {"available": True, "source": SOURCE}
        # Copy only the operational allow-list: any trade/P&L field a future
        # provider might add is intentionally dropped here.
        for key in ALLOWED_FIELDS:
            if key in raw:
                payload[key] = raw[key]
        payload["registered"] = bool(payload.get("registered"))
        payload["source_digest_matches"] = bool(
            payload.get("source_digest_matches"))
        payload["evaluation_open"] = bool(payload.get("evaluation_open"))
        payload.setdefault("decision", None)
        return payload


__all__ = ["ALLOWED_FIELDS", "SOURCE", "TrialService"]
