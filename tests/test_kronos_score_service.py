"""Read-only Kronos scorecard service: horizon split, pending, calibration."""
from __future__ import annotations

import pytest

from api.services.kronos_score_service import KronosScoreService
from core import kronos_score

BASE_TS = 1_700_000_000.0
STEP = 900.0
BASE_CLOSE = 2000.0


def _payload(base_ts=BASE_TS, dir_=1, pred_len=16, runs=3, agreement=0.67):
    candles = [[base_ts + STEP * (i + 1), 0.0, 0.0, 0.0,
                BASE_CLOSE + 2.0 * (i + 1)] for i in range(pred_len)]
    return {"base_ts": base_ts, "base_close": BASE_CLOSE, "dir": dir_,
            "pred_len": pred_len, "candles": candles, "runs": runs,
            "agreement": agreement}


def _bars(n=17, base_ts=BASE_TS):
    return [(base_ts + STEP * i, BASE_CLOSE + 1.0 * i) for i in range(n)]


def test_snapshot_matches_core_summary_with_horizons_pending_and_calibration(
        monkeypatch, tmp_path):
    score_path = tmp_path / "kronos_score.json"
    monkeypatch.setattr(kronos_score, "SCORE_PATH", str(score_path))
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15") is not None
    assert kronos_score.queue_forecast(
        _payload(base_ts=BASE_TS + STEP * 30), "XAUUSD", "H1") is not None
    graded = kronos_score.grade_due("XAUUSD", "M15", _bars())
    assert [r["horizon"] for r in graded] == [1, 4, 16]

    snapshot = KronosScoreService(
        tmp_path, summary_provider=kronos_score.summary).snapshot()

    assert snapshot["available"] is True
    assert snapshot["source"] == "state/kronos_score.json"
    assert snapshot["has_data"] is True
    assert snapshot["graded"] == 1
    assert snapshot["hits"] == 1
    assert snapshot["hit_rate"] == pytest.approx(1.0)
    assert snapshot["recent_hit_rate"] == pytest.approx(1.0)
    assert snapshot["recent_graded"] == 1
    assert snapshot["pending"] == 1
    assert list(snapshot["by_horizon"]) == ["1", "4", "16"]
    assert snapshot["by_horizon"]["16"]["graded"] == 1
    assert snapshot["by_horizon"]["16"]["avg_realized_pct"] == pytest.approx(
        0.8, abs=1e-4)
    assert list(snapshot["by_tf"]) == ["M15"]
    assert snapshot["calibration"]["n"] == 1
    assert snapshot["calibration"]["bins"]
    assert snapshot["calibration_by_horizon"]["16"]["n"] == 1
    assert snapshot["agreement_split"]["split"]["graded"] == 1
    assert snapshot["agreement_split"]["unanimous"]["graded"] == 0
    assert len(snapshot["recent"]) == 3
    assert snapshot["recent"][0]["symbol"] == "XAUUSD"
    assert snapshot["recent"][0]["horizon"] == 16
    assert set(snapshot["recent"][0]) >= {
        "symbol", "tf", "dir", "hit", "horizon", "realized_pct",
        "agreement", "runs", "graded_at"}


def test_empty_scorecard_is_available_without_fabricating_metrics(
        monkeypatch, tmp_path):
    monkeypatch.setattr(kronos_score, "SCORE_PATH",
                        str(tmp_path / "missing.json"))
    snapshot = KronosScoreService(
        tmp_path, summary_provider=kronos_score.summary).snapshot()
    assert snapshot["available"] is True
    assert snapshot["has_data"] is False
    assert snapshot["graded"] == 0
    assert snapshot["hits"] == 0
    assert snapshot["hit_rate"] is None
    assert snapshot["pending"] == 0
    assert snapshot["updated"] is None
    assert snapshot["by_horizon"] == {}
    assert snapshot["by_tf"] == {}
    assert snapshot["recent"] == []
    assert snapshot["calibration"]["n"] == 0
    assert snapshot["calibration"]["brier"] is None
    assert snapshot["calibration"]["bins"] == []
    assert snapshot["calibration_by_horizon"] == {}
    assert snapshot["agreement_split"] is None


def test_provider_failure_degrades_to_unavailable(tmp_path):
    def boom():
        raise OSError("disk unreadable")

    snapshot = KronosScoreService(tmp_path, summary_provider=boom).snapshot()
    assert snapshot["available"] is False
    assert snapshot["source"] == "state/kronos_score.json"
    assert "disk unreadable" in snapshot["reason"]


def test_non_dict_summary_is_rejected(tmp_path):
    snapshot = KronosScoreService(
        tmp_path, summary_provider=lambda: ["nope"]).snapshot()
    assert snapshot["available"] is False
    assert "unexpected shape" in snapshot["reason"]


def test_default_provider_calls_core_summary(monkeypatch, tmp_path):
    seen = {}

    def fake_summary():
        seen["called"] = True
        return {"graded": 4, "hits": 3, "hit_rate": 0.75, "pending": 2}

    monkeypatch.setattr(kronos_score, "summary", fake_summary)
    snapshot = KronosScoreService(tmp_path).snapshot()
    assert seen.get("called") is True
    assert snapshot["available"] is True
    assert snapshot["graded"] == 4
    assert snapshot["hit_rate"] == pytest.approx(0.75)
    assert snapshot["pending"] == 2
    assert snapshot["has_data"] is True


def test_non_finite_and_invalid_values_normalise_to_null(tmp_path):
    summary = {
        "graded": True, "hits": "2", "hit_rate": float("nan"),
        "pending": None, "updated": "nan",
        "by_horizon": {
            "16": {"graded": 2, "hits": 1, "hit_rate": 0.5,
                   "avg_realized_pct": "bad", "avg_error_pct": float("inf")},
            "4": None,
        },
        "recent": [
            {"symbol": "XAUUSD", "tf": "M15", "dir": 1, "hit": 1,
             "horizon": 0, "realized_pct": 0.1, "agreement": 0.67,
             "runs": 3, "graded_at": 100.0},
            "bad",
        ],
    }
    snapshot = KronosScoreService(
        tmp_path, summary_provider=lambda: summary).snapshot()
    assert snapshot["graded"] == 0
    assert snapshot["hits"] == 2
    assert snapshot["hit_rate"] is None
    assert snapshot["pending"] == 0
    assert snapshot["updated"] is None
    assert list(snapshot["by_horizon"]) == ["4", "16"]
    assert snapshot["by_horizon"]["16"]["avg_realized_pct"] is None
    assert snapshot["by_horizon"]["16"]["avg_error_pct"] is None
    assert snapshot["by_horizon"]["4"]["graded"] == 0
    assert len(snapshot["recent"]) == 1
    assert snapshot["recent"][0]["horizon"] == 1
    assert snapshot["has_data"] is True


def test_corrupt_scorecard_file_is_unavailable_not_empty(tmp_path):
    path = tmp_path / "state" / "kronos_score.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    called = []

    def provider():
        called.append(True)
        return {"graded": 0}

    snapshot = KronosScoreService(
        tmp_path, summary_provider=provider).snapshot()
    assert snapshot["available"] is False
    assert snapshot["source"] == "state/kronos_score.json"
    assert "unreadable" in snapshot["reason"]
    assert called == []


def test_scorecard_with_unknown_shape_is_unavailable(tmp_path):
    path = tmp_path / "state" / "kronos_score.json"
    path.parent.mkdir(parents=True)
    for raw in ("[1, 2]", '{"records": "oops"}', '"text"'):
        path.write_text(raw, encoding="utf-8")
        snapshot = KronosScoreService(
            tmp_path, summary_provider=lambda: {"graded": 0}).snapshot()
        assert snapshot["available"] is False, raw
        assert "unknown shape" in snapshot["reason"]
