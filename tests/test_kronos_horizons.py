"""Horizon-correct Kronos scorecard (1/4/16 bars) and ATR-relative OOD guard."""
from __future__ import annotations

import pytest

from agents.kronos_agent import path_is_ood
from core import kronos_score

BASE_TS = 1_700_000_000.0
STEP = 900.0
BASE_CLOSE = 2000.0


def _payload(dir_=1, pred_len=16, runs=1, agreement=1.0):
    candles = [[BASE_TS + STEP * (i + 1), 0.0, 0.0, 0.0,
                BASE_CLOSE + 2.0 * (i + 1)] for i in range(pred_len)]
    return {"base_ts": BASE_TS, "base_close": BASE_CLOSE, "dir": dir_,
            "pred_len": pred_len, "candles": candles, "runs": runs,
            "agreement": agreement}


def _bars(n=17):
    return [(BASE_TS + STEP * i, BASE_CLOSE + 1.0 * i) for i in range(n)]


@pytest.fixture
def score_path(monkeypatch, tmp_path):
    path = tmp_path / "kronos_score.json"
    monkeypatch.setattr(kronos_score, "SCORE_PATH", str(path))
    return path


def test_queue_grades_one_four_and_sixteen_bars(score_path):
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15") is not None
    graded = kronos_score.grade_due("XAUUSD", "M15", _bars())
    assert [r["horizon"] for r in graded] == [1, 4, 16]
    assert all(r["hit"] == 1 for r in graded)
    assert graded[0]["realized_pct"] == pytest.approx(0.05, abs=1e-6)
    assert graded[1]["realized_pct"] == pytest.approx(0.20, abs=1e-6)
    assert graded[2]["realized_pct"] == pytest.approx(0.80, abs=1e-6)

    summary = kronos_score.summary()
    assert summary["graded"] == 1                  # headline stays next-bar
    assert set(summary["by_horizon"]) == {"1", "4", "16"}
    assert summary["by_horizon"]["1"]["graded"] == 1
    assert summary["by_horizon"]["4"]["graded"] == 1
    assert summary["by_horizon"]["16"]["graded"] == 1
    assert summary["pending"] == 0


def test_queue_and_grade_are_idempotent(score_path):
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15") is not None
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15") is None
    assert len(kronos_score.grade_due("XAUUSD", "M15", _bars())) == 3
    assert kronos_score.grade_due("XAUUSD", "M15", _bars()) == []
    assert len(kronos_score._load()["records"]) == 3


def test_horizons_count_bars_not_clock_time(score_path):
    """A weekend-sized timestamp gap must not stall the grade."""
    bars = _bars()
    shifted = [(ts + (86400 * 2 if i > 1 else 0), close)
               for i, (ts, close) in enumerate(bars)]
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15") is not None
    graded = kronos_score.grade_due("XAUUSD", "M15", shifted)
    assert [r["horizon"] for r in graded] == [1, 4, 16]


def test_short_pred_len_skips_unreachable_horizons(score_path):
    assert kronos_score.queue_forecast(_payload(pred_len=2), "XAUUSD", "M15")
    graded = kronos_score.grade_due("XAUUSD", "M15", _bars(4))
    assert [r["horizon"] for r in graded] == [1]


def test_neutral_forecast_is_recorded_but_not_a_hit(score_path):
    assert kronos_score.queue_forecast(_payload(dir_=0), "XAUUSD", "M15")
    graded = kronos_score.grade_due("XAUUSD", "M15", _bars())
    assert all(r["hit"] is None for r in graded)
    summary = kronos_score.summary()
    assert summary["graded"] == 0
    assert summary["by_horizon"]["1"]["graded"] == 0


def test_summary_calibrates_ensemble_agreement(score_path):
    assert kronos_score.queue_forecast(
        _payload(runs=4, agreement=0.75), "XAUUSD", "M15")
    assert len(kronos_score.grade_due("XAUUSD", "M15", _bars())) == 3

    summary = kronos_score.summary()
    calibration = summary["calibration"]
    assert calibration["n"] == 1
    assert calibration["brier"] == pytest.approx((0.75 - 1.0) ** 2)
    assert calibration["ece"] == pytest.approx(0.25)
    assert calibration["base_rate"] == pytest.approx(1.0)
    assert calibration["bins"][0]["count"] == 1
    assert summary["calibration_by_horizon"]["1"]["n"] == 1
    assert summary["calibration_by_horizon"]["16"]["n"] == 1


def test_single_run_is_excluded_from_calibration(score_path):
    assert kronos_score.queue_forecast(_payload(), "XAUUSD", "M15")
    kronos_score.grade_due("XAUUSD", "M15", _bars())
    calibration = kronos_score.summary()["calibration"]
    assert calibration["n"] == 0
    assert calibration["brier"] is None
    assert calibration["bins"] == []


def test_normal_path_is_not_ood():
    assert path_is_ood(0.001, 0.002, {}) is False        # 0.5 ATR
    assert path_is_ood(0.010, 0.002, {}) is False        # 5 ATR


def test_atr_relative_leg_catches_a_blowup():
    assert path_is_ood(0.020, 0.002, {}) is True         # 10 ATR
    assert path_is_ood(0.020, 0.002, {"max_path_move_atr": 12}) is False


def test_percentage_cap_still_catches_absurd_paths():
    assert path_is_ood(0.11, 0.002, {}) is True
    assert path_is_ood(0.11, 0.02, {"max_path_move_pct": 0.2}) is False
