"""Signal-information tests: touch race, drift/skill split and trial mapping."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from research import signal_information as si


# ------------------------------------------------------------------ fixtures
def _frame(n=200, *, atr=2.0, start="2026-01-01 00:00"):
    return pd.DataFrame({
        "time": pd.date_range(start, periods=n, freq="15min"),
        "open": [100.0] * n,
        "high": [100.2] * n,
        "low": [99.8] * n,
        "close": [100.0] * n,
        "spread": [2.0] * n,
        "atr": [float(atr)] * n,
    })


def _event(value, *, side=1, symbol="XAUUSD", horizon=16, touch=1.0,
           agent_vote=1):
    return {
        "symbol": symbol,
        "side": side,
        "entry_bar": 1,
        "entry_time": "2026-01-02 00:00:00",
        "entry": 100.0,
        "risk_dist": 1.0,
        "votes": {"trend": agent_vote},
        "touch": touch,
        "mfe": 1.0,
        "mae": -0.5,
        "gross_r": float(value) + 0.01,
        "net_r": float(value),
        "returns": {horizon: float(value)},
    }


# -------------------------------------------------------------------- window
def test_window_indices_respects_bounds_and_warmup():
    frame = _frame(10)
    start, end = si.window_indices(
        frame, since="2026-01-01 00:45", until="2026-01-01 01:30", warmup=1)
    assert start == 4          # 00:45 is index 3; first bar after it is index 4
    assert end == 7            # 01:30 is index 6 and is included
    assert str(frame["time"].iloc[start]) == "2026-01-01 01:00:00"


def test_window_indices_rejects_a_window_without_bars():
    frame = _frame(10)
    with pytest.raises(ValueError):
        si.window_indices(frame, since="2027-01-01")


# ------------------------------------------------------------------- returns
def test_forward_returns_are_signed_and_scaled_by_atr():
    frame = _frame(6, atr=2.0)
    frame.loc[4, "close"] = 101.0
    frame.loc[5, "close"] = 104.0
    long = si.forward_returns(frame, 3, 1, horizons=(1, 2))
    short = si.forward_returns(frame, 3, -1, horizons=(1, 2))
    assert long[1] == pytest.approx(0.5)
    assert long[2] == pytest.approx(2.0)
    assert short[1] == pytest.approx(-0.5)
    assert short[2] == pytest.approx(-2.0)
    assert si.forward_returns(frame, 5, 1, (1,))[1] is None


# --------------------------------------------------------------------- touch
def test_first_touch_scores_the_first_barrier_hit():
    frame = _frame(6)
    frame.loc[2, "high"] = 101.2
    assert si.first_touch(frame, 1, 1, 100.0, 1.0) == 1.0

    frame = _frame(6)
    frame.loc[2, "low"] = 98.8
    assert si.first_touch(frame, 1, 1, 100.0, 1.0) == -1.0
    # A short is stopped by the same upward move.
    assert si.first_touch(frame, 1, -1, 100.0, 1.0) == 1.0


def test_first_touch_marks_a_same_bar_tie_and_censors_a_quiet_market():
    frame = _frame(6)
    frame.loc[2, "high"] = 101.5
    frame.loc[2, "low"] = 98.5
    assert si.first_touch(frame, 1, 1, 100.0, 1.0) == 0.0
    assert si.first_touch(_frame(6), 1, 1, 100.0, 1.0, max_bars=3) is None
    assert si.first_touch(frame, 1, 1, 100.0, 0.0) is None


def test_touch_summary_reports_a_coin_flip_as_neutral():
    events = []
    for index in range(200):
        # Alternating win/loss: exactly 50%, with a wide enough sample that the
        # bootstrap interval straddles the baseline.
        events.append({"touch": 1.0 if index % 2 == 0 else -1.0})
    out = si.touch_summary(events, n_bootstrap=300, block_size=1)
    assert out["n"] == 200
    assert out["rate"] == pytest.approx(0.5)
    assert out["low"] < 0.5 < out["high"]
    assert out["excludes_half"] is False


# --------------------------------------------------------------- decompose
def test_decompose_attributes_a_common_edge_to_skill():
    events = [_event(1.0, side=1) for _ in range(120)]
    events += [_event(1.0, side=-1) for _ in range(120)]
    out = si.decompose(events, 16, n_bootstrap=200, block_size=2)
    assert out["evaluable"]
    assert out["skill"] == pytest.approx(1.0)
    assert out["drift"] == pytest.approx(0.0)
    assert out["low"] == pytest.approx(1.0)


def test_decompose_attributes_a_rising_market_to_drift_not_skill():
    # Longs earn +1R because the market rose, shorts lose exactly the same:
    # skill is zero and the "edge" is beta.
    events = [_event(1.0, side=1) for _ in range(120)]
    events += [_event(-1.0, side=-1) for _ in range(120)]
    out = si.decompose(events, 16, n_bootstrap=200, block_size=2)
    assert out["skill"] == pytest.approx(0.0)
    assert out["drift"] == pytest.approx(1.0)
    assert out["low"] == pytest.approx(0.0)
    assert out["evaluable"]


def test_decompose_requires_both_sides_before_gating():
    events = [_event(1.0, side=1) for _ in range(300)]
    events += [_event(1.0, side=-1) for _ in range(10)]
    out = si.decompose(events, 16, n_bootstrap=100, block_size=2)
    assert out["evaluable"] is False
    assert out["low"] is None


# ------------------------------------------------------------------ verdicts
def _analyse(events):
    return si.analyze(events, horizons=(16,), n_bootstrap=200, block_size=2)


def test_verdict_reports_no_information_for_a_coin_flip_signal():
    rng = np.random.default_rng(7)
    events = []
    for index in range(400):
        side = 1 if index % 2 == 0 else -1
        events.append(_event(rng.normal(0.0, 0.1),
                             side=side,
                             touch=1.0 if index % 2 == 0 else -1.0))
    out = _analyse(events)
    assert out["verdict"] == "NO INFORMATION"
    assert [gate["name"] for gate in out["gates"]] == [
        "min_events", "touch_race", "side_skill"]
    assert not any(gate["passed"] for gate in out["gates"][1:])


def test_verdict_reports_information_for_a_planted_edge():
    events = [_event(0.4, side=1) for _ in range(200)]
    events += [_event(0.4, side=-1) for _ in range(200)]
    out = _analyse(events)
    assert out["verdict"] == "INFORMATIVE"
    assert all(gate["passed"] for gate in out["gates"])


def test_verdict_calls_a_one_sided_win_drift_only():
    # A signal that tilts short into a falling market wins its touch race
    # without any side-conditional skill: that is beta, not information.
    events = [_event(0.5, side=-1, touch=1.0) for _ in range(300)]
    events += [_event(-0.5, side=1, touch=-1.0) for _ in range(100)]
    out = _analyse(events)
    assert out["touch"]["excludes_half"] is True
    assert out["horizons"]["16"]["skill"] == pytest.approx(0.0)
    assert out["verdict"] == "DRIFT ONLY"


# ---------------------------------------------------------------- collection
def test_collect_events_reads_the_replay_and_the_frame(monkeypatch):
    frame = _frame(30)
    frame.loc[6, "high"] = 101.5
    cache = {"df": frame, "votes": np.zeros((30, 1), dtype=np.int8),
             "confs": np.zeros((30, 1), dtype=np.float32),
             "agents": ["trend"]}

    def fake_replay(*args, **kwargs):
        return {"trades": [{
            "entry_bar": 5, "exit_bar": 8, "side": 1, "entry": 100.0,
            "risk_dist": 1.0, "risk_usd": 100.0, "r_multiple": 0.5,
            "pnl_gross": 60.0, "entry_time": "2026-01-01 01:15:00",
            "exit_time": "2026-01-01 02:00:00", "strength": 0.4,
            "conf": 0.5, "votes": {"trend": 1},
        }]}

    out = si.collect_events(
        {"XAUUSD": cache}, {"agents": {}, "risk": {}}, ["XAUUSD"], "M15",
        since="2026-01-01 00:00", until="2026-01-01 06:00", warmup=1,
        costs={"commission_per_lot_round_turn": 0.0, "slippage_points": 0.0,
               "spread_points_by_symbol": {}, "start_equity": 100000.0},
        replay_fn=fake_replay, settings_fn=lambda symbol: {"point": 0.01})
    assert len(out["events"]) == 1
    event = out["events"][0]
    assert event["symbol"] == "XAUUSD"
    assert event["gross_r"] == pytest.approx(0.6)
    assert event["net_r"] == pytest.approx(0.5)
    assert event["touch"] == 1.0
    assert event["returns"][4] == pytest.approx(0.0)
    assert out["coverage"]["XAUUSD"]["events"] == 1


def test_cost_summary_splits_commission_from_the_signal():
    events = [{"gross_r": -0.10, "net_r": -0.12},
              {"gross_r": -0.30, "net_r": -0.32}]
    out = si.cost_summary(events)
    assert out["gross_r"] == pytest.approx(-0.20)
    assert out["net_r"] == pytest.approx(-0.22)
    assert out["cost_r"] == pytest.approx(0.02)
    assert out["cost_share_of_gross_loss"] == pytest.approx(0.1)


# ------------------------------------------------------------------- registry
def _report(verdict):
    return {
        "generated": "2026-12-09 10:00",
        "family": si.FAMILY,
        "verdict": verdict,
        "timeframe": "M15",
        "symbols": ["XAUUSD"],
        "period": ["2026-06-22", "2026-10-26"],
        "window": {"since": "2026-06-22", "until": "2026-10-26"},
        "preregistration": {"family": si.FAMILY},
        "costs": {"gross_r": -0.2, "net_r": -0.21},
        "touch": {"rate": 0.49, "low": 0.47, "high": 0.51, "edge": -0.01},
        "horizons": {"16": {"horizon": 16, "skill": -0.05, "low": -0.09,
                            "drift": 0.1, "evaluable": True}},
        "events": 1000,
        "gates": [{"name": "touch_race", "passed": False}],
        "manifest": {
            "data": {"XAUUSD": {"sha256": "abc"}},
            "code": {"source_sha256": "def"},
            "parameters": {},
        },
    }


def test_trial_mapping_fails_a_no_information_report():
    trial = si.trial_from_report(_report("NO INFORMATION"))
    assert trial["decision"] == "fail"
    assert trial["family"] == si.FAMILY
    assert trial["metrics"]["touch_rate"] == pytest.approx(0.49)
    assert trial["metrics"]["events"] == 1000


def test_trial_mapping_passes_an_informative_report():
    assert si.trial_from_report(_report("INFORMATIVE"))["decision"] == "pass"
    assert si._decision(_report("INCONCLUSIVE")) == "inconclusive"
