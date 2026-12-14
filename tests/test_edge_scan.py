"""Pre-registered session/regime scan and its multiple-testing correction."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from market import features
from research import edge_scan
from research import trials


# ------------------------------------------------------------------ fixtures
def _frame(n=40, start="2026-01-05 06:30", atr=2.0):
    return pd.DataFrame({
        "time": pd.date_range(start, periods=n, freq="15min"),
        "open": [2000.0] * n,
        "high": [2001.0] * n,
        "low": [1999.0] * n,
        "close": [2000.0] * n,
        "spread": [20.0] * n,
        "atr": [float(atr)] * n,
    })


def _trade(session, regime, r, *, symbol="XAUUSD", i=0, side=1):
    return {
        "session": session, "regime": regime, "symbol": symbol,
        "entry_bar": i, "entry_time": f"2026-01-01 {i % 24:02d}:00:00",
        "exit_time": f"2026-01-02 {i % 24:02d}:00:00", "exit_bar": i + 1,
        "side": side, "r_multiple": float(r), "pnl": round(float(r) * 1000, 2),
    }


def _family_trades(rng, *, edge=0.30):
    trades = []
    for i in range(120):
        trades.append(_trade("asia", "low_vol", rng.normal(edge, 1.0), i=i))
    for i in range(150):
        trades.append(_trade("london", "normal_vol", rng.normal(-0.05, 1.0),
                             i=i + 200))
    for i in range(150):
        trades.append(_trade("newyork", "high_vol", rng.normal(0.0, 1.0),
                             i=i + 400))
    return trades


# ---------------------------------------------------------- pre-registration
def test_family_is_pinned_and_matches_the_feature_sessions():
    assert edge_scan.SESSIONS == features.SESSIONS
    assert len(edge_scan.CELL_KEYS) == 15
    assert edge_scan.MIN_CELL_TRADES == 100
    assert edge_scan.RC_ALPHA == 0.05
    assert edge_scan.SEED == 42


def test_session_label_is_public_and_matches_the_private_mapping():
    for hour in range(24):
        assert (features.session_label(hour)
                == features._session_label(hour))


# -------------------------------------------------------------------- labels
def test_regime_buckets_are_fixed_at_the_pre_registered_boundaries():
    assert edge_scan.regime_bucket(0.62) == "low_vol"
    assert edge_scan.regime_bucket(0.8499) == "low_vol"
    assert edge_scan.regime_bucket(0.85) == "normal_vol"
    assert edge_scan.regime_bucket(1.1499) == "normal_vol"
    assert edge_scan.regime_bucket(1.15) == "high_vol"
    assert edge_scan.regime_bucket(None) == "unknown"
    assert edge_scan.regime_bucket(float("nan")) == "unknown"


def test_annotation_uses_the_decision_bar():
    frame = _frame(n=20)
    # decision bar 2 is 07:00 UTC (london); the fill is bar 3.
    normal = edge_scan.annotate_trades(
        [{"entry_bar": 3, "r_multiple": 1.0}], frame, symbol="xauusd")
    assert normal[0]["symbol"] == "XAUUSD"
    assert normal[0]["session"] == "london"
    assert normal[0]["regime"] == "normal_vol"
    assert normal[0]["cell"] == "london|normal_vol"
    assert normal[0]["atr_ratio"] == pytest.approx(1.0)

    quiet = _frame(n=20)
    quiet.loc[2, "atr"] = 1.0        # 1.0 / median(2.0, 2.0) = 0.5
    row = edge_scan.annotate_trades(
        [{"entry_bar": 3, "r_multiple": 1.0}], quiet, symbol="XAUUSD")[0]
    assert row["regime"] == "low_vol"

    busy = _frame(n=20)
    busy.loc[2, "atr"] = 3.0         # 3.0 / 2.0 = 1.5
    row = edge_scan.annotate_trades(
        [{"entry_bar": 3, "r_multiple": 1.0}], busy, symbol="XAUUSD")[0]
    assert row["regime"] == "high_vol"


# ------------------------------------------------------------------- metrics
def test_cell_metrics_summarise_r_pnl_and_sides():
    rows = [
        {"r_multiple": 1.0, "pnl": 1000.0, "side": 1},
        {"r_multiple": -1.0, "pnl": -1000.0, "side": -1},
        {"r_multiple": 2.0, "pnl": 2000.0, "side": 1},
        {"r_multiple": 0.5, "pnl": 500.0, "side": 1},
        {"r_multiple": None, "pnl": 0.0, "side": 1},
    ]
    out = edge_scan.cell_metrics(rows)
    assert out["trades"] == 5
    assert out["r_trades"] == 4
    assert out["wins"] == 3
    assert out["win_rate_pct"] == pytest.approx(75.0)
    assert out["avg_r"] == pytest.approx(0.625)
    assert out["profit_factor_r"] == pytest.approx(3.5)
    assert out["pnl"] == pytest.approx(2500.0)
    assert out["long"]["trades"] == 4
    assert out["short"]["trades"] == 1
    assert out["short"]["avg_r"] == pytest.approx(-1.0)
    low, high = out["wilson_win_rate"]
    assert 0.0 < low < 0.5 < high < 1.0


def test_nominal_p_separates_a_mean_from_zero():
    assert edge_scan.nominal_p([0.3] * 120) is None       # zero variance
    assert edge_scan.nominal_p([0.3, -0.1, 0.2]) is not None
    assert edge_scan.nominal_p(np.random.default_rng(1).normal(0.3, 1, 200)) < 0.01


# ------------------------------------------------------------ reality matrix
def test_reality_matrix_puts_each_trade_in_exactly_one_row():
    trades = [
        _trade("asia", "low_vol", 1.0, i=2),
        _trade("london", "normal_vol", -1.0, i=1),
        _trade("asia", "low_vol", 0.5, i=4),
        _trade("london", "normal_vol", 0.25, i=3),
        _trade("asia", "high_vol", 9.0, i=5),      # not in the tested family
        {"session": "asia", "regime": "low_vol", "r_multiple": None},
    ]
    matrix, usable = edge_scan.reality_matrix(
        trades, [("asia", "low_vol"), ("london", "normal_vol")])
    assert matrix.shape == (2, 4)
    assert len(usable) == 4
    assert np.isnan(matrix).sum() == 4
    assert all(np.sum(~np.isnan(matrix[:, j])) == 1 for j in range(4))
    assert [trade["exit_time"] for trade in usable] == sorted(
        trade["exit_time"] for trade in usable)


# ----------------------------------------------------------------- analysis
def test_analysis_finds_a_planted_cell_edge():
    rng = np.random.default_rng(3)
    out = edge_scan.analyze(_family_trades(rng), n_bootstrap=500)
    assert out["family"]["evaluable"]
    assert out["family"]["cells_tested"] == 3
    assert out["family"]["best_cell"]["cell"] == "asia|low_vol"
    assert out["family"]["reality_check"]["p_value"] <= 0.05
    assert out["family"]["candidate"]
    assert out["verdict"].startswith("CANDIDATE")
    assert all(gate["passed"] for gate in out["family"]["gates"])
    best = out["family"]["best_cell"]
    assert best["mean_interval"]["low"] > 0


def test_analysis_does_not_promote_identical_cells():
    rng = np.random.default_rng(5)
    base = [round(float(value), 3) for value in rng.normal(0, 1, 120)]
    trades = []
    for index, (session, regime) in enumerate(
            [("asia", "low_vol"), ("london", "normal_vol"),
             ("newyork", "high_vol")]):
        for i, value in enumerate(base):
            trades.append(_trade(session, regime, value, i=i + index * 200))
    out = edge_scan.analyze(trades, n_bootstrap=400)
    assert out["family"]["reality_check"]["p_value"] > 0.5
    assert not out["family"]["candidate"]
    assert out["verdict"] == "NO EDGE SURVIVES MULTIPLE TESTING"


def test_analysis_is_inconclusive_below_the_sample_floor():
    trades = [_trade("asia", "low_vol", 0.2, i=i) for i in range(50)]
    out = edge_scan.analyze(trades)
    assert not out["family"]["evaluable"]
    assert not out["family"]["candidate"]
    assert "INCONCLUSIVE" in out["verdict"]


def test_analysis_ignores_unknown_sessions_and_regimes():
    trades = [
        _trade("asia", "low_vol", 0.2, i=i) for i in range(120)
    ] + [
        _trade("weekend", "low_vol", 9.0, i=500 + i) for i in range(20)
    ] + [
        _trade("london", "normal_vol", 0.0, i=600 + i) for i in range(120)
    ]
    out = edge_scan.analyze(trades, n_bootstrap=300)
    assert out["excluded_unknown"] == 20
    assert out["family"]["cells_tested"] == 2


# ----------------------------------------------------------------- execution
def test_scan_window_stops_before_the_tuning_holdout():
    start, end, split = edge_scan.scan_window(1200)
    assert start == 300
    assert end == split.holdout_start
    assert end < 1200
    assert start < end


def test_run_scan_wires_caches_replay_and_manifest():
    rng = np.random.default_rng(7)
    n = 1200
    stamps = pd.date_range("2026-06-01 00:00", periods=n,
                           freq="15min").to_list()
    stamps[400] = pd.Timestamp("2026-06-02 07:00")   # london decision bar
    stamps[600] = pd.Timestamp("2026-06-02 16:00")   # newyork decision bar
    atrs = np.full(n, 2.0)
    atrs[600] = 1.0                                  # low-vol newyork cell
    frame = pd.DataFrame({
        "time": stamps,
        "open": np.full(n, 2000.0), "high": np.full(n, 2001.0),
        "low": np.full(n, 1999.0), "close": np.full(n, 2000.0),
        "spread": np.full(n, 20.0), "atr": atrs,
    })
    cache = {"df": frame, "votes": np.zeros((n, 1), dtype=np.int8),
             "confs": np.zeros((n, 1), dtype=np.float32), "agents": ["trend"]}
    trades = []
    for i in range(120):
        trades.append({
            "entry_bar": 401, "exit_bar": 402,
            "entry_time": str(frame["time"].iloc[401]),
            "exit_time": str(frame["time"].iloc[402]),
            "side": 1 if i % 2 else -1,
            "r_multiple": round(float(rng.normal(0.3, 1.0)), 3),
            "pnl": round(float(rng.normal(0.3, 1.0)) * 1000, 2),
        })
    for i in range(120):
        trades.append({
            "entry_bar": 601, "exit_bar": 602,
            "entry_time": str(frame["time"].iloc[601]),
            "exit_time": str(frame["time"].iloc[602]),
            "side": -1, "r_multiple": -0.1, "pnl": -100.0,
        })

    def fake_replay(*args, **kwargs):
        return {"trades": trades}

    def fake_settings(symbol):
        return {"point": 0.01, "digits": 2}

    report = edge_scan.run_scan(
        {"XAUUSD": cache}, {"agents": {"consensus_threshold": 0.3},
                            "risk": {"dead_market_atr_ratio": 0.62}},
        symbols=["XAUUSD"], timeframe="M15",
        costs={"commission_per_lot_round_turn": 7.0, "slippage_points": 2.0,
               "spread_points": 8.0, "spread_points_by_symbol": {"XAUUSD": 20.0}},
        replay_fn=fake_replay, settings_fn=fake_settings)

    assert report["scan_window"]["holdout_excluded"] is True
    assert report["scan_window"]["end_index"] == edge_scan.scan_window(n)[1]
    assert report["coverage"]["XAUUSD"]["trades"] == 240
    assert report["family"]["evaluable"]
    assert report["period"][0] < report["period"][1]
    assert report["manifest"]["symbols"] == ["XAUUSD"]


# --------------------------------------------------------------------- trial
def _report() -> dict:
    return {
        "generated": "2026-12-09 12:00",
        "timeframe": "M15",
        "symbols": ["XAUUSD"],
        "period": ["2026-06-25 09:15:00", "2026-09-25 00:15:00"],
        "costs": {"commission_per_lot_round_turn": 7.0},
        "scan_window": {"start_index": 300, "end_index": 970,
                        "holdout_excluded": True},
        "preregistration": {"min_trades_per_cell": 100, "alpha": 0.05},
        "coverage": {"XAUUSD": {"trades": 240}},
        "verdict": "CANDIDATE — confirm on a new untouched period",
        "family": {
            "evaluable": True, "cells_tested": 2, "r_trades": 240,
            "candidate": True,
            "best_cell": {
                "cell": "asia|low_vol", "r_trades": 120, "avg_r": 0.2,
                "pnl": 24000.0, "nominal_p": 0.01, "bonferroni_p": 0.02,
                "mean_interval": {"low": 0.05},
            },
            "reality_check": {"p_value": 0.04, "statistic": 3.0},
            "deflated_sharpe": {"dsr": 0.97},
            "gates": [{"name": "reality_check", "passed": True}],
        },
        "manifest": {
            "code": {"source_sha256": "abc"},
            "data": {"XAUUSD": {"sha256": "def"}},
        },
    }


def test_trial_from_scan_report_is_schema_valid_and_maps_the_decision():
    trial = edge_scan.trial_from_scan_report(
        _report(), created_at="2026-12-09T12:00:00Z")
    assert trials.validate_trial(trial) == []
    assert trial["decision"] == "pass"
    assert trial["family"] == edge_scan.FAMILY
    assert trial["hypothesis"] == edge_scan.HYPOTHESIS
    assert trial["metrics"]["reality_check_p"] == 0.04
    assert trial["gate"]["candidate"] is True
    assert trial["seeds"] == [edge_scan.SEED]


def test_record_scan_report_revises_the_same_run(tmp_path):
    path = tmp_path / "trials.jsonl"
    first = edge_scan.record_scan_report(
        _report(), path=str(path), created_at="2026-12-09T12:00:00Z")
    second = edge_scan.record_scan_report(
        _report(), path=str(path), created_at="2026-12-09T12:00:00Z")
    assert first["revision"] == 1
    assert second["revision"] == 2
    assert len(trials.load_trials(path=str(path))) == 1


def test_inconclusive_report_maps_to_inconclusive_trial():
    report = _report()
    report["family"] = {"evaluable": False, "candidate": False, "gates": []}
    report["verdict"] = "INCONCLUSIVE — too few trades"
    trial = edge_scan.trial_from_scan_report(
        report, created_at="2026-12-09T12:00:00Z")
    assert trial["decision"] == "inconclusive"
