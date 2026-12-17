"""Read-only trial status service: operational coverage, never interim P&L."""
from __future__ import annotations

from api.services.trial_service import TrialService
from scripts import legacy_london_tp4

RAW_STATUS = {
    "as_of_utc": "2026-12-17 07:55:31.886424",
    "trial_id": "2026-12-16-legacy-london-tp4-on-xauusd-m15-restricting-legacy-consens",
    "registered": True,
    "decision": "pending",
    "source_digest_matches": True,
    "cutoff_utc": "2026-12-16 23:59:00",
    "earliest_evaluation_utc": "2027-01-27 23:59:00",
    "evaluation_open": False,
    "cache_tag": "trial1",
    "bar_cache_exists": True,
    "signal_cache_exists": True,
    "fresh_bars": 25,
    "cache_period": ["2026-12-17 00:00:00", "2026-12-17 06:00:00"],
}


def test_status_exposes_operational_coverage_only(tmp_path):
    payload = TrialService(tmp_path, status_provider=lambda: RAW_STATUS).status()
    assert payload["available"] is True
    assert payload["registered"] is True
    assert payload["decision"] == "pending"
    assert payload["source_digest_matches"] is True
    assert payload["evaluation_open"] is False
    assert payload["fresh_bars"] == 25
    assert payload["cache_period"] == RAW_STATUS["cache_period"]
    assert payload["cache_tag"] == "trial1"


def test_status_strips_any_trade_or_pnl_fields_from_the_provider(tmp_path):
    leaky = {
        **RAW_STATUS,
        "trades": 42,
        "expectancy_r": 0.25,
        "net_pnl": 1900.0,
        "profit_factor": 1.4,
        "r_multiple": [1.0, -1.0],
        "extra": "unexpected",
    }
    payload = TrialService(tmp_path, status_provider=lambda: leaky).status()
    assert payload["available"] is True
    for key in ("trades", "expectancy_r", "net_pnl", "profit_factor",
                "r_multiple", "extra"):
        assert key not in payload


def test_status_defaults_booleans_when_provider_omits_them(tmp_path):
    payload = TrialService(
        tmp_path, status_provider=lambda: {"decision": "pending"}).status()
    assert payload["available"] is True
    assert payload["registered"] is False
    assert payload["source_digest_matches"] is False
    assert payload["evaluation_open"] is False


def test_status_failure_degrades_to_unavailable(tmp_path):
    def boom():
        raise OSError("trial registry unreadable")

    payload = TrialService(tmp_path, status_provider=boom).status()
    assert payload["available"] is False
    assert "trial registry unreadable" in payload["reason"]


def test_non_dict_status_is_rejected(tmp_path):
    payload = TrialService(
        tmp_path, status_provider=lambda: ["nope"]).status()
    assert payload["available"] is False
    assert "unexpected shape" in payload["reason"]


def test_default_provider_calls_the_evaluator_status_payload(
        monkeypatch, tmp_path):
    seen = {}

    def fake_status():
        seen["called"] = True
        return dict(RAW_STATUS)

    monkeypatch.setattr(legacy_london_tp4, "_status_payload", fake_status)
    payload = TrialService(tmp_path).status()
    assert seen.get("called") is True
    assert payload["available"] is True
    assert payload["fresh_bars"] == 25
    assert payload["decision"] == "pending"
