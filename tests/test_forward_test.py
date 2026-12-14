"""Forward test: cutoff isolation, pre-registered gates and trial mapping."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from research import forward_test as fwd
from research import trials


# ------------------------------------------------------------------ fixtures
def _frame(n=600, start="2026-10-24 00:00", atr=2.0):
    return pd.DataFrame({
        "time": pd.date_range(start, periods=n, freq="15min"),
        "open": [2000.0] * n,
        "high": [2001.0] * n,
        "low": [1999.0] * n,
        "close": [2000.0] * n,
        "spread": [20.0] * n,
        "atr": [float(atr)] * n,
    })


def _trade(r, *, symbol="XAUUSD", i=0, side=1):
    return {
        "symbol": symbol, "entry_bar": i, "exit_bar": i + 1,
        "entry_time": f"2026-11-01 {i % 24:02d}:00:00",
        "exit_time": f"2026-11-02 {i % 24:02d}:00:00",
        "side": side, "r_multiple": float(r),
        "pnl": round(float(r) * 1000, 2),
    }


def _cache(n=600):
    frame = _frame(n)
    return {"df": frame, "votes": np.zeros((n, 1), dtype=np.int8),
            "confs": np.zeros((n, 1), dtype=np.float32), "agents": ["trend"]}


# ------------------------------------------------------------------- cutoff
def test_first_forward_index_is_strictly_after_the_cutoff():
    frame = _frame(20, start="2026-10-26 18:45")
    # 18:45, 19:00, 19:15 are at/below the cutoff; 19:30 is the first new bar.
    assert fwd.first_forward_index(frame) == 3
    assert str(frame["time"].iloc[3]) == "2026-10-26 19:30:00"


def test_first_forward_index_handles_timezone_aware_bars():
    frame = _frame(8, start="2026-10-26 19:00")
    frame["time"] = frame["time"].dt.tz_localize("UTC")
    assert fwd.first_forward_index(frame) == 2


# ------------------------------------------------------------------ metrics
def test_aggregate_metrics_summarise_net_r_and_closed_trade_drawdown():
    rows = [
        _trade(1.0, i=1),
        _trade(-0.5, i=2),
        _trade(-1.0, i=3),
        _trade(2.0, i=4, side=-1),
    ]
    out = fwd.aggregate_metrics(rows)
    assert out["trades"] == 4
    assert out["net_r"] == pytest.approx(1.5)
    assert out["avg_r"] == pytest.approx(0.375)
    assert out["win_rate_pct"] == pytest.approx(50.0)
    assert out["profit_factor_r"] == pytest.approx(2.0)
    assert out["pnl"] == pytest.approx(1500.0)
    # cumulative 1000, 500, -500, 1500 -> worst peak-to-trough 1500
    assert out["max_drawdown_usd"] == pytest.approx(1500.0)
    assert out["long"]["trades"] == 3
    assert out["short"]["trades"] == 1


# ----------------------------------------------------------------- analysis
def test_analysis_passes_a_planted_forward_edge():
    rng = np.random.default_rng(11)
    trades = [_trade(rng.normal(0.3, 1.0), i=i) for i in range(240)]
    out = fwd.analyze(trades, bars=400, n_bootstrap=500)
    assert out["evaluable"]
    assert out["candidate"]
    assert out["verdict"].startswith("FORWARD PASS")
    assert out["mean_interval"]["low"] > 0
    assert all(gate["passed"] for gate in out["gates"])


def test_analysis_fails_a_negative_forward_window():
    rng = np.random.default_rng(12)
    trades = [_trade(rng.normal(-0.19, 1.0), i=i) for i in range(240)]
    out = fwd.analyze(trades, bars=2767, n_bootstrap=500)
    assert out["evaluable"]
    assert not out["candidate"]
    assert out["verdict"] == "FORWARD FAIL — NO CHANGE"
    failed = {gate["name"] for gate in out["gates"] if not gate["passed"]}
    assert {"positive_net_r", "profit_factor_r", "interval_excludes_zero",
            "primary_symbol_positive"} == failed


def test_analysis_is_inconclusive_below_the_sample_floor():
    out = fwd.analyze([_trade(0.2, i=i) for i in range(50)], bars=400)
    assert not out["evaluable"]
    assert not out["candidate"]
    assert out["verdict"].startswith("INCONCLUSIVE")


def test_primary_symbol_gate_is_separate_from_the_aggregate():
    rng = np.random.default_rng(13)
    good = [_trade(rng.normal(0.5, 0.5), symbol="EURUSD", i=i)
            for i in range(120)]
    bad = [_trade(rng.normal(-0.1, 0.5), symbol="XAUUSD", i=200 + i)
           for i in range(120)]
    out = fwd.analyze(good + bad, bars=400, n_bootstrap=500)
    assert out["aggregate"]["net_r"] > 0
    gates = {gate["name"]: gate["passed"] for gate in out["gates"]}
    assert gates["primary_symbol_positive"] is False
    assert not out["candidate"]


# ---------------------------------------------------------------- execution
def test_collect_forward_starts_after_the_cutoff_and_tags_symbols():
    cache = _cache(600)
    calls = []

    def fake_replay(frame, info, cfg, votes, confs, names, weights, threshold,
                    **kwargs):
        calls.append(kwargs["start"])
        return {"trades": [{"entry_bar": kwargs["start"], "exit_bar": 191,
                            "exit_time": "2026-10-30 10:00",
                            "side": 1, "r_multiple": 1.0, "pnl": 100.0}]}

    out = fwd.collect_forward(
        {"XAUUSD": cache}, {"agents": {}, "risk": {}}, ["XAUUSD"], "M15",
        cutoff=fwd.CUTOFF_UTC,
        costs={"commission_per_lot_round_turn": 7.0, "slippage_points": 2.0,
               "spread_points": 8.0},
        replay_fn=fake_replay, settings_fn=lambda symbol: {"point": 0.01,
                                                           "digits": 2})
    assert calls == [270]
    assert out["coverage"]["XAUUSD"]["bars"] == 330
    assert out["coverage"]["XAUUSD"]["start_index"] == 270
    assert out["trades"][0]["symbol"] == "XAUUSD"


def test_run_forward_builds_a_manifest_for_the_forward_bars():
    rng = np.random.default_rng(14)
    trades = []
    for index in range(240):
        trades.append({
            "entry_bar": 190, "exit_bar": 191,
            "entry_time": "2026-10-27 00:00:00",
            "exit_time": f"2026-10-27 {index % 24:02d}:15:00",
            "side": 1 if index % 2 else -1,
            "r_multiple": round(float(rng.normal(0.2, 1.0)), 3),
            "pnl": round(float(rng.normal(0.2, 1.0)) * 1000, 2),
        })

    def fake_replay(*args, **kwargs):
        return {"trades": trades}

    report = fwd.run_forward(
        {"XAUUSD": _cache(600)},
        {"agents": {"consensus_threshold": 0.3},
         "risk": {"dead_market_atr_ratio": 0.62}},
        symbols=["XAUUSD"], timeframe="M15",
        costs={"commission_per_lot_round_turn": 7.0, "slippage_points": 2.0,
               "spread_points": 8.0},
        replay_fn=fake_replay,
        settings_fn=lambda symbol: {"point": 0.01, "digits": 2})
    assert report["bars"] == 330
    assert report["period"][0] == "2026-10-26 19:30:00"
    assert report["coverage"]["XAUUSD"]["trades"] == 240
    assert report["manifest"]["parameters"]["cutoff_utc"] == fwd.CUTOFF_UTC
    assert report["manifest"]["split"]["forward_only"] is True
    assert report["manifest"]["data"]["XAUUSD"]["bars"] == 330
    assert report["family"] == fwd.FAMILY


# -------------------------------------------------------------------- trial
def _report() -> dict:
    return {
        "generated": "2026-12-09 12:00",
        "timeframe": "M15",
        "symbols": ["XAUUSD"],
        "period": ["2026-10-26 19:30:00", "2026-12-09 05:45:00"],
        "bars": 2767,
        "costs": {"commission_per_lot_round_turn": 7.0},
        "preregistration": {"cutoff_utc": fwd.CUTOFF_UTC, "alpha": 0.05},
        "aggregate": {"trades": 2010, "r_trades": 2010, "net_r": -381.9,
                      "avg_r": -0.19, "profit_factor_r": 0.61,
                      "pnl": -64636.78},
        "by_symbol": {"XAUUSD": {"net_r": -0.178}},
        "primary_symbol": {"symbol": "XAUUSD", "trades": 455,
                           "net_r": -0.178},
        "mean_interval": {"low": -0.229},
        "nominal_p": 1.0,
        "verdict": "FORWARD FAIL — NO CHANGE",
        "evaluable": True,
        "candidate": False,
        "gates": [{"name": "positive_net_r", "passed": False}],
        "manifest": {
            "code": {"source_sha256": "abc"},
            "data": {"XAUUSD": {"sha256": "def"}},
        },
    }


def test_trial_from_forward_report_is_schema_valid_and_maps_the_decision():
    trial = fwd.trial_from_forward_report(
        _report(), created_at="2026-12-09T12:00:00Z")
    assert trials.validate_trial(trial) == []
    assert trial["decision"] == "fail"
    assert trial["family"] == fwd.FAMILY
    assert trial["hypothesis"] == fwd.HYPOTHESIS
    assert trial["metrics"]["net_r"] == -381.9
    assert trial["metrics"]["primary_symbol_net_r"] == -0.178
    assert trial["gate"]["candidate"] is False
    assert trial["seeds"] == [fwd.SEED]


def test_inconclusive_forward_report_maps_to_inconclusive_trial():
    report = _report()
    report["evaluable"] = False
    report["candidate"] = False
    report["verdict"] = "INCONCLUSIVE — too few bars"
    trial = fwd.trial_from_forward_report(
        report, created_at="2026-12-09T12:00:00Z")
    assert trial["decision"] == "inconclusive"


def test_record_forward_report_revises_the_same_run(tmp_path):
    path = tmp_path / "trials.jsonl"
    first = fwd.record_forward_report(
        _report(), path=str(path), created_at="2026-12-09T12:00:00Z")
    second = fwd.record_forward_report(
        _report(), path=str(path), created_at="2026-12-09T12:00:00Z")
    assert first["revision"] == 1
    assert second["revision"] == 2
    assert len(trials.load_trials(path=str(path))) == 1
