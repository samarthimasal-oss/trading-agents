"""Read-only committee board snapshots never raise on corrupt live state."""
from __future__ import annotations

import json

from api.services.committee_service import CommitteeService


def _write(tmp_path, raw: str):
    path = tmp_path / "state" / "live.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")


def test_missing_board_is_unavailable_with_reason(tmp_path):
    payload = CommitteeService(tmp_path).snapshot()
    assert payload["available"] is False
    assert "has not been written" in payload["reason"]


def test_corrupt_board_is_unavailable_with_reason(tmp_path):
    _write(tmp_path, "{broken")
    payload = CommitteeService(tmp_path).snapshot()
    assert payload["available"] is False
    assert "unreadable" in payload["reason"]


def test_non_object_board_is_unavailable(tmp_path):
    _write(tmp_path, "[]")
    payload = CommitteeService(tmp_path).snapshot()
    assert payload["available"] is False
    assert "unknown shape" in payload["reason"]


def test_board_with_non_object_symbols_is_unavailable(tmp_path):
    _write(tmp_path, json.dumps({"ts": 1000.0, "symbols": ["XAUUSD"]}))
    payload = CommitteeService(tmp_path).snapshot()
    assert payload["available"] is False
    assert "unknown shape" in payload["reason"]


def test_malformed_fields_are_ignored_without_raising(tmp_path):
    _write(tmp_path, json.dumps({
        "ts": "not-a-number",
        "symbols": {
            "XAUUSD": {"price": 2000.1, "agents": [1, 2], "htf": "bad",
                       "forecast_candles": {"nope": 1}},
            "broken": "not-a-row",
        },
    }))

    def broken_config():
        raise RuntimeError("config unreadable")

    payload = CommitteeService(tmp_path, config_loader=broken_config,
                               clock=lambda: 5000.0).snapshot()
    assert payload["available"] is True
    assert payload["age_seconds"] is None
    assert payload["stale"] is True
    row = payload["symbols"]["XAUUSD"]
    assert row["price"] == 2000.1
    assert row["agents"] == {}
    assert row["htf"] == []
    assert row["forecast_candles"] == []
    assert "broken" not in payload["symbols"]


def test_fresh_board_age_uses_numeric_ts(tmp_path):
    _write(tmp_path, json.dumps({"ts": 1000.0, "symbols": {}}))
    payload = CommitteeService(tmp_path, clock=lambda: 1030.0).snapshot()
    assert payload["available"] is True
    assert payload["age_seconds"] == 30.0
    assert payload["stale"] is False
    assert payload["warning"] is None
