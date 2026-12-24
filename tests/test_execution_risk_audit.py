"""Tests for the read-only post-freeze execution/indicator audit."""
from __future__ import annotations

import json

from scripts import execution_risk_audit as audit


def test_baseline_same_quote_stays_inside_risk_budget():
    result = audit.simulate_plan_to_order()
    assert result["placed"] is True
    assert result["risk_budget_breached"] is False
    assert result["actual_risk_usd"] <= result["risk_budget_usd"] + 1e-6
    assert result["sent_volume"] == result["plan_volume"]


def test_favorable_price_move_reproduces_risk_budget_breach():
    result = audit.probe_favorable_price_move()
    assert result["placed"] is True
    assert result["quote2_ask"] > result["quote1_ask"]
    assert result["sent_sl"] == result["plan_sl"]
    assert result["actual_stop_distance"] > result["plan_stop_distance"]
    assert result["risk_budget_breached"] is True
    assert result["risk_ratio_to_budget"] > 1.0
    assert result["actual_risk_usd"] > result["risk_budget_usd"]


def test_freeze_level_above_risk_assumption_reproduces_breach():
    result = audit.probe_freeze_level()
    assert result["placed"] is True
    assert result["sent_sl"] < result["plan_sl"]
    assert result["actual_stop_distance"] > result["plan_stop_distance"]
    assert result["risk_budget_breached"] is True
    assert result["risk_ratio_to_budget"] > 2.0


def test_close_position_mt5_error_is_reproduced_without_orders():
    result = audit.probe_close_send_error()
    assert result["raised"] is True
    assert result["exception_type"] == "MT5Error"
    assert "simulated disconnect" in result["message"]
    assert result["orders_sent"] == 1  # the fake recorded the attempt; no real order exists


def test_rsi_pure_gain_edge_case_is_reproduced():
    result = audit.probe_rsi_pure_gain()
    assert result["rsi_last"] == 50.0
    assert result["uses_flat_fill_value"] is True
    assert result["matches_expected_limit"] is False


def test_report_is_json_safe_and_marks_constraints():
    report = audit.build_report()
    json.dumps(report)
    assert report["constraints"]["frozen_paths_touched"] is False
    assert report["constraints"]["live_orders_placed"] is False
    assert report["constraints"]["uses_real_mt5"] is False
    assert report["constraints"]["trial1_accessed"] is False
    assert report["summary"]["defect_count"] >= 4
    assert "price_move_risk_within_budget" in report["summary"]["failed_checks"]
    assert "freeze_level_risk_within_budget" in report["summary"]["failed_checks"]
    assert "close_position_handles_mt5_error" in report["summary"]["failed_checks"]


def test_main_writes_json_and_returns_nonzero_while_defects_exist(tmp_path):
    out = tmp_path / "audit.json"
    code = audit.main(["--out", str(out), "--json"])
    assert code == 1
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["summary"]["defect_count"] >= 4
    assert payload["checks"]
