"""Tests for the spent-sample five-voice structural audit script."""
from __future__ import annotations

import hashlib
import json

import pytest

from scripts import voice_quality_audit as audit


def _write_bars(path, count=320):
    rows = ["time,open,high,low,close,tick_volume"]
    price = 3500.0
    for index in range(count):
        open_ = price
        close = price + 0.5
        high = max(open_, close) + 0.25
        low = min(open_, close) - 0.25
        rows.append(
            f"{1_790_000_000 + index * 900},{open_:.5f},{high:.5f},"
            f"{low:.5f},{close:.5f},{1000 + index}"
        )
        price = close
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_default_source_is_spent_report_sample_not_trial1():
    text = str(audit.DEFAULT_CSV).replace("\\", "/")
    assert text.endswith("docs/reports/xauusd_m15_12000_2026-11-12.csv")
    assert "trial1" not in text
    assert audit.DEFAULT_CSV.exists()


def test_summarize_computes_structural_rates_without_pnl():
    records = [
        {
            "passed": True, "structure": "single_voice",
            "single_voice_clears": True, "clearer_voices": ["trend"],
            "critical_voices": ["trend"], "active_majority": True,
            "opposition_present": False, "leave_one_out_holds": False,
            "flat_count": 4, "active_count": 1,
            "agree_share_of_active_weight": 1.0,
            "blended_confidence": 0.5, "active_confidence": 0.9,
            "confidence_gap": -0.4, "flat_confidence_contribution": 0.3,
        },
        {
            "passed": False, "structure": "below_threshold",
            "single_voice_clears": False, "clearer_voices": [],
            "critical_voices": [], "active_majority": False,
            "opposition_present": False, "leave_one_out_holds": None,
            "flat_count": 3, "active_count": 2,
            "agree_share_of_active_weight": None,
            "blended_confidence": 0.4, "active_confidence": 0.5,
            "confidence_gap": -0.1, "flat_confidence_contribution": 0.2,
        },
    ]
    summary = audit.summarize(records)
    assert summary["sampled"] == 2
    assert summary["passed"] == 1
    assert summary["below_threshold"] == 1
    assert summary["structures"] == {"below_threshold": 1, "single_voice": 1}
    assert summary["rates_pct"]["pass_rate"] == 50.0
    assert summary["rates_pct"]["single_voice_clears_of_passed"] == 100.0
    assert summary["rates_pct"]["single_voice_clears_of_all_samples"] == 50.0
    assert summary["rates_pct"]["fragile_leave_one_out_of_passed"] == 100.0
    assert summary["averages"]["blended_confidence_passed"] == 0.5
    assert summary["averages"]["active_confidence_passed"] == 0.9
    assert summary["averages"]["confidence_gap_passed"] == -0.4
    assert summary["single_voice_clearer_counts"] == {"trend": 1}
    assert summary["critical_voice_counts"] == {"trend": 1}


def test_run_audit_on_synthetic_spent_sample_is_honest_and_reproducible(tmp_path):
    csv_path = tmp_path / "bars.csv"
    _write_bars(csv_path)
    payload = audit.run_audit(csv_path, step=20, min_bars=240)
    json.dumps(payload, allow_nan=False)
    assert payload["not_edge_evidence"] is True
    assert payload["bars"] == 320
    assert payload["source_sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert payload["rule"]["trial1_accessed"] is False
    assert payload["rule"]["entry_used"] is False
    assert payload["rule"]["pnl_used"] is False
    assert payload["rule"]["sample_step_bars"] == 20
    assert payload["rule"]["threshold"] == pytest.approx(
        audit.config_for_audit()["consensus_threshold"])
    assert payload["summary"]["sampled"] == 4
    assert payload["first_sampled_utc"]
    assert payload["limitations"]
    assert payload["rule"]["stability_step_bars"] == 1
    stability = payload["stability"]
    assert stability["available"] is True
    assert stability["not_edge_evidence"] is True
    assert stability["trial1_accessed"] is False
    assert stability["bars_evaluated"] == payload["bars"] - 240
    assert stability["current_direction"] in (-1, 0, 1)
    assert stability["passed_share_pct"] is not None
    assert stability["first_bar_utc"]
    assert stability["last_bar_utc"]


def test_run_audit_can_skip_stability_pass(tmp_path):
    csv_path = tmp_path / "bars.csv"
    _write_bars(csv_path)
    payload = audit.run_audit(csv_path, step=40, min_bars=240, include_stability=False)
    json.dumps(payload, allow_nan=False)
    assert payload["not_edge_evidence"] is True
    assert payload["rule"]["stability_step_bars"] is None
    assert payload["stability"]["available"] is False
    assert payload["stability"]["reason"] == "stability pass disabled"
    assert payload["stability"]["trial1_accessed"] is False


def test_collect_directions_and_summary_are_consecutive(tmp_path):
    csv_path = tmp_path / "bars.csv"
    _write_bars(csv_path)
    frame = audit.load_frame(csv_path)
    conf = audit.config_for_audit()
    directions = audit.collect_directions(frame, conf, min_bars=240)
    assert len(directions) == 320 - 240
    assert set(directions) <= {-1, 0, 1}
    summary = audit.summarize_direction_sequence(directions)
    assert summary["bars"] == 80
    assert summary["direction_flip_rate_pct"] is not None


def test_run_audit_threshold_override_is_recorded(tmp_path):
    csv_path = tmp_path / "bars.csv"
    _write_bars(csv_path)
    payload = audit.run_audit(csv_path, step=100, min_bars=240, threshold=0.99)
    assert payload["rule"]["threshold"] == pytest.approx(0.99)
    assert payload["summary"]["passed"] == 0
    assert payload["summary"]["sampled"] > 0


def test_load_frame_rejects_missing_columns_and_step(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("time,close\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        audit.load_frame(bad)
    good = tmp_path / "good.csv"
    _write_bars(good, count=60)
    with pytest.raises(ValueError, match="step"):
        audit.collect_records(audit.load_frame(good), audit.config_for_audit(), step=0)
