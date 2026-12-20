"""Read-only Edge & Adaptation service: evidence, verdict and config summary."""
from __future__ import annotations

import json

from api.services.edge_service import ADAPTATION_NOTE, EdgeService


def write_config(root, **overrides):
    config = {
        "trading": {
            "symbols": ["XAUUSD", "EURUSD"],
            "require_llm_approval": False,
        },
        "agents": {
            "ema_fast": 12, "ema_slow": 34, "atr_period": 14,
            "atr_sl_mult": 1.5, "atr_tp_mult": 3.0,
            "weight_trend": 1.1, "weight_momentum": 0.9,
            "weight_reversion": 0.4, "weight_breakout": 1.0,
            "weight_pullback": 0.6, "weight_kronos": 1.1,
            "consensus_threshold": 0.3,
        },
        "kronos": {
            "enabled": True, "ensemble_runs": 3, "min_agreement": 0.6,
            "timeframes": ["H1", "H4", "D1"],
        },
        "news": {
            "enabled": True, "window_before_min": 10,
            "window_after_min": 10, "min_impact": "High",
        },
        "risk": {
            "risk_percent_per_trade": 0.5,
            "max_notional_leverage_per_position": 2.5,
            "max_positions": 2, "max_open_same_symbol": 1,
            "max_daily_loss_percent": 3.0,
            "max_equity_drawdown_percent": 15.0,
            "max_spread_points": 40,
            "max_spread_points_by_symbol": {"XAUUSD": 80, "EURUSD": 20},
            "trading_hours_utc": [7, 16],
            "breakeven_atr": 1.0, "trailing_atr": 1.0,
            "trailing_step_atr": 0.25, "partial_close_enabled": True,
            "partial_close_at_r": 1.0, "partial_close_pct": 50,
            "time_stop_minutes": 0, "dead_market_atr_ratio": 0.62,
            "min_gap_seconds_between_same_symbol_trades": 300,
        },
        "ai": {"enabled": False},
        "strategies": {"live_enabled": False},
        "ea": {"enabled": False, "allow_live": False},
        "mt5": {"password": "mt5-secret-value"},
        "llm": {"api_key": "llm-secret-value"},
    }
    config.update(overrides)
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return config


def write_status(root, engines=None):
    engines = engines if engines is not None else {
        name: {"decision": "research", "live": False, "note": "research only"}
        for name in ("trend", "breakout", "smc", "momentum", "mean_reversion")
    }
    (root / "research").mkdir(parents=True, exist_ok=True)
    (root / "research" / "strategy_status.json").write_text(json.dumps({
        "updated": "2026-12-12", "note": "no promotion", "engines": engines,
    }), encoding="utf-8")


def write_trials(root, rows):
    path = root / "research" / "trials"
    path.mkdir(parents=True, exist_ok=True)
    (path / "trials.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


TRIAL_ROWS = [
    {"trial_id": "trial-old", "family": "forward_live_config",
     "timeframe": "M15", "symbols": ["XAUUSD", "EURUSD"],
     "decision": "fail", "revision": 1,
     "period": ["2026-10-01 00:00:00", "2026-11-01 00:00:00"],
     "created_at": "2026-12-09T06:07:54Z"},
    {"trial_id": "trial-multi", "family": "xauusd_htf_smc",
     "timeframe": "M15", "symbols": ["XAUUSD"], "decision": "pending",
     "revision": 1, "metrics": {"sentinel": "PEEK_SENTINEL_1"},
     "period": ["2026-10-01 00:00:00", "2026-11-01 00:00:00"],
     "created_at": "2026-12-14T12:44:30Z"},
    {"trial_id": "trial-multi", "family": "xauusd_htf_smc",
     "timeframe": "M15", "symbols": ["XAUUSD"], "decision": "fail",
     "revision": 2, "metrics": {"sentinel": "PEEK_SENTINEL_2"},
     "period": ["2026-10-01 00:00:00", "2026-11-01 00:00:00"],
     "created_at": "2026-12-14T12:44:30Z"},
    {"trial_id": "trial-pending", "family": "legacy_london_tp4",
     "timeframe": "M15", "symbols": ["XAUUSD"], "decision": "pending",
     "revision": 1, "metrics": {"pnl": "PEEK_SENTINEL_3"},
     "period": ["2026-12-16 23:59:00", "2027-01-27 23:59:00"],
     "created_at": "2026-12-16T10:50:00Z"},
]

RAW_TRIAL_STATUS = {
    "available": True,
    "as_of_utc": "2026-12-20 10:00:00",
    "trial_id": "trial-pending",
    "registered": True,
    "decision": "pending",
    "source_digest_matches": True,
    "cutoff_utc": "2026-12-16 23:59:00",
    "earliest_evaluation_utc": "2027-01-27 23:59:00",
    "evaluation_open": False,
    "fresh_bars": 171,
    "net_pnl": "PEEK_SENTINEL_4",
    "trades": ["PEEK_SENTINEL_5"],
}


def service(root, clock=lambda: 1797747125.0):
    return EdgeService(root, trial_provider=lambda: dict(RAW_TRIAL_STATUS),
                       clock=clock)


def test_aggregates_evidence_engines_adaptation_and_pending_trial(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path)
    write_trials(tmp_path, TRIAL_ROWS)

    payload = service(tmp_path).status()

    assert payload["available"] is True
    assert payload["as_of_utc"].startswith("2026-12-20 ")
    verdict = payload["verdict"]
    assert verdict["code"] == "no_validated_edge"
    assert verdict["label"] == "NO VALIDATED EDGE"
    assert verdict["state"] == "none"
    assert verdict["live"] is False
    assert "2 failed" in verdict["detail"]
    assert "1 pending" in verdict["detail"]

    evidence = payload["evidence"]
    assert evidence["available"] is True
    assert evidence["unique_trials"] == 3
    assert evidence["failed"] == 2
    assert evidence["pending"] == 1
    assert evidence["passed"] == 0
    assert evidence["other"] == 0
    # Latest revision supersedes the earlier pending row for the same id.
    assert [row["trial_id"] for row in evidence["trials"]] == [
        "trial-pending", "trial-multi", "trial-old",
    ]
    multi = evidence["trials"][1]
    assert multi["decision"] == "fail"
    assert multi["revision"] == 2

    engines = payload["engines"]
    assert engines["available"] is True
    assert engines["total"] == 5
    assert engines["live_promoted"] == 0
    assert engines["research_only"] == 5
    assert all(engine["live"] is False for engine in engines["engines"])

    adaptation = payload["adaptation"]
    assert adaptation["available"] is True
    assert adaptation["note"] == ADAPTATION_NOTE
    assert adaptation["signal"]["consensus_threshold"] == 0.3
    assert adaptation["signal"]["weights"]["kronos"] == 1.1
    assert adaptation["signal"]["kronos_timeframes"] == ["H1", "H4", "D1"]
    assert adaptation["risk"]["risk_per_trade_pct"] == 0.5
    assert adaptation["risk"]["xauusd_max_spread_points"] == 80
    assert adaptation["risk"]["trading_hours_utc"] == [7, 16]
    assert adaptation["management"]["partial_close_pct"] == 50
    assert adaptation["management"]["same_symbol_cooldown_seconds"] == 300
    assert adaptation["guards"] == {
        "ai_veto_enabled": False,
        "ai_veto_role": "reject-only",
        "v2_pipeline_enabled": False,
        "ea_allow_live": False,
        "require_llm_approval": False,
        "funded_trial_id": None,
    }

    trial = payload["trial"]
    assert trial["available"] is True
    assert trial["decision"] == "pending"
    assert trial["evaluation_open"] is False
    assert trial["fresh_bars"] == 171


def test_pending_trial_metrics_and_pnl_are_never_forwarded(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path)
    write_trials(tmp_path, TRIAL_ROWS)

    payload = service(tmp_path).status()

    encoded = json.dumps(payload)
    assert "PEEK_SENTINEL" not in encoded
    assert "metrics" not in payload["evidence"]["trials"][0]
    assert "net_pnl" not in payload["trial"]
    assert "trades" not in payload["trial"]
    # Secrets from config are not part of the adaptation allow-list either.
    assert "mt5-secret-value" not in encoded
    assert "llm-secret-value" not in encoded


def test_corrupt_trial_registry_is_unavailable_and_verdict_unknown(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path)
    path = tmp_path / "research" / "trials"
    path.mkdir(parents=True)
    (path / "trials.jsonl").write_text(
        json.dumps(TRIAL_ROWS[0]) + "\n{not-json\n", encoding="utf-8")

    payload = service(tmp_path).status()

    assert payload["available"] is True
    assert payload["evidence"]["available"] is False
    assert "line 2" in payload["evidence"]["reason"]
    assert payload["verdict"]["code"] == "unknown"
    assert payload["verdict"]["label"] == "EVIDENCE UNAVAILABLE"
    assert payload["verdict"]["live"] is None
    assert payload["adaptation"]["available"] is True


def test_wrong_shaped_registry_and_status_fail_closed(tmp_path):
    write_config(tmp_path)
    (tmp_path / "research" / "trials").mkdir(parents=True)
    (tmp_path / "research" / "trials" / "trials.jsonl").write_text(
        "[]\n", encoding="utf-8")
    write_status(tmp_path, engines=["trend", "breakout"])

    payload = service(tmp_path).status()

    assert payload["evidence"]["available"] is False
    assert "not an object" in payload["evidence"]["reason"]
    assert payload["engines"]["available"] is False
    assert "no engine map" in payload["engines"]["reason"]
    assert payload["verdict"]["code"] == "unknown"


def test_engine_live_flag_must_be_a_real_boolean(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path, engines={"trend": {"decision": "research",
                                              "live": "false"}})
    write_trials(tmp_path, TRIAL_ROWS)

    payload = service(tmp_path).status()

    assert payload["engines"]["available"] is False
    assert "boolean live flag" in payload["engines"]["reason"]
    assert payload["verdict"]["code"] == "unknown"


def test_passed_trial_without_promotion_is_not_live(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path)
    write_trials(tmp_path, [{
        "trial_id": "trial-pass", "family": "legacy_london_tp4",
        "decision": "pass", "revision": 1,
        "created_at": "2027-01-28T00:00:00Z",
    }])

    payload = service(tmp_path).status()

    assert payload["verdict"]["code"] == "validated_not_live"
    assert payload["verdict"]["label"] == "TRIAL PASSED - NOT LIVE"
    assert payload["verdict"]["state"] == "validated"
    assert payload["verdict"]["live"] is False


def test_live_promoted_engine_is_flagged(tmp_path):
    write_config(tmp_path)
    write_status(tmp_path, engines={"trend": {"decision": "pass", "live": True}})
    write_trials(tmp_path, [{
        "trial_id": "trial-pass", "family": "trend",
        "decision": "pass", "revision": 1,
    }])

    payload = service(tmp_path).status()

    assert payload["verdict"]["code"] == "live_promoted"
    assert payload["verdict"]["label"] == "LIVE ENGINE REPORTED"
    assert payload["verdict"]["state"] == "live"
    assert payload["verdict"]["live"] is True


def test_missing_or_broken_config_only_disables_adaptation(tmp_path):
    write_status(tmp_path)
    write_trials(tmp_path, TRIAL_ROWS)
    payload = service(tmp_path).status()
    assert payload["adaptation"]["available"] is False
    assert "config.json" in payload["adaptation"]["reason"]
    assert payload["verdict"]["code"] == "no_validated_edge"

    def broken_loader():
        raise RuntimeError("config exploded")

    payload = EdgeService(tmp_path, config_loader=broken_loader,
                          trial_provider=lambda: dict(RAW_TRIAL_STATUS),
                          clock=lambda: 1797747125.0).status()
    assert payload["adaptation"]["available"] is False
    assert "config exploded" in payload["adaptation"]["reason"]
    assert payload["evidence"]["available"] is True


def test_wrong_shaped_config_section_disables_only_adaptation(tmp_path):
    write_config(tmp_path, risk=["not", "an", "object"])
    write_status(tmp_path)
    write_trials(tmp_path, TRIAL_ROWS)

    payload = service(tmp_path).status()

    assert payload["adaptation"]["available"] is False
    assert "section shape" in payload["adaptation"]["reason"]
    assert payload["evidence"]["available"] is True
    assert payload["engines"]["available"] is True
    assert payload["verdict"]["code"] == "no_validated_edge"
