"""Unit tests for the non-frozen low-volatility sector rotation lab."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from scripts import lab_lowvol


def _panel(days=900, seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2010-01-01", periods=days)
    symbols = lab_lowvol.SYMBOLS
    vols = [0.002, 0.004, 0.006, 0.010, 0.012, 0.014, 0.016, 0.018, 0.020]
    data = {}
    for symbol, sigma in zip(symbols, vols):
        returns = 0.0002 + sigma * rng.normal(size=days)
        closes = 100.0 * np.cumprod(1.0 + returns)
        data[symbol] = pd.DataFrame(
            {"open": closes.copy(), "close": closes.copy()}, index=dates)
    return data


def test_realized_vol_is_annualized_trailing_std():
    dates = pd.bdate_range("2020-01-01", periods=300)
    returns = np.random.default_rng(3).normal(0.0, 0.01, size=300)
    closes = 100.0 * np.cumprod(1.0 + returns)
    frame = pd.DataFrame({"close": closes}, index=dates)
    rv = lab_lowvol.realized_vol(frame, window=252)
    expected = frame["close"].pct_change().rolling(252).std().iloc[-1] * math.sqrt(252)
    assert rv["close"].iloc[-1] == pytest.approx(expected)
    assert rv["close"].iloc[:252].isna().all()


def test_select_weights_picks_lowest_volatility_sectors():
    rv = pd.DataFrame(index=range(10), columns=list("ABCDE"), dtype=float)
    for symbol, value in {"A": 0.30, "B": 0.05, "C": 0.20, "D": 0.10, "E": 0.15}.items():
        rv[symbol] = value
    weights = lab_lowvol.select_weights(rv, 9, top_n=3)
    assert weights["B"] == pytest.approx(1.0 / 3.0)
    assert weights["D"] == pytest.approx(1.0 / 3.0)
    assert weights["E"] == pytest.approx(1.0 / 3.0)
    assert weights["A"] == 0.0
    assert weights["C"] == 0.0


def test_simulation_holds_the_three_lowest_volatility_sectors():
    panel = _panel()
    monthly = lab_lowvol.simulate(panel, mode="lowvol", cost_bps=5.0)
    last = monthly.iloc[-1]
    assert last["active"] == 3
    assert last["gross_w"] == pytest.approx(1.0)
    low = set(lab_lowvol.SYMBOLS[:3])
    for symbol in lab_lowvol.SYMBOLS:
        if symbol in low:
            assert last[f"{symbol}_w"] == pytest.approx(1.0 / 3.0)
        else:
            assert last[f"{symbol}_w"] == 0.0


def test_weights_do_not_depend_on_prices_after_the_signal_date():
    panel = _panel()
    base = lab_lowvol.simulate(panel, mode="lowvol", cost_bps=5.0)
    first = base.iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 5.0
        changed[symbol] = frame
    modified = lab_lowvol.simulate(changed, mode="lowvol", cost_bps=5.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in lab_lowvol.SYMBOLS:
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_cost_multiplier_scales_turnover_and_reduces_net_return():
    panel = _panel()
    base = lab_lowvol.simulate(panel, mode="lowvol", cost_bps=5.0)
    doubled = lab_lowvol.simulate(panel, mode="lowvol", cost_bps=10.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert np.all(doubled["net"] <= base["net"] + 1e-15)


def test_buy_hold_is_equal_notional():
    panel = _panel()
    base = lab_lowvol.simulate(panel, mode="buy_hold", cost_bps=5.0)
    assert base["gross_w"].iloc[-1] == pytest.approx(1.0)
    for symbol in lab_lowvol.SYMBOLS:
        assert base[f"{symbol}_w"].iloc[-1] == pytest.approx(1.0 / len(lab_lowvol.SYMBOLS))
    assert base["turnover"].sum() > 0


def test_simulation_does_not_report_volatility_warmup():
    panel = _panel(days=500)
    monthly = lab_lowvol.simulate(panel, mode="lowvol", cost_bps=5.0)
    dates = pd.bdate_range("2010-01-01", periods=500)
    assert monthly["sig"].min() >= dates[lab_lowvol.VOL_WINDOW]
    assert (monthly["active"] == 3).all()


def test_performance_metrics_match_manual_calculation():
    returns = [0.01, -0.02, 0.015]
    stats = lab_lowvol.performance(returns)
    assert stats["n"] == 3
    mean = np.mean(returns)
    sd = np.std(returns, ddof=1)
    assert stats["mean_month_pct"] == pytest.approx(mean * 100.0, abs=1e-4)
    assert stats["vol_ann_pct"] == pytest.approx(sd * math.sqrt(12.0) * 100.0, abs=0.01)
    assert stats["sharpe"] == pytest.approx(mean / sd * math.sqrt(12.0), abs=1e-3)
    assert stats["max_drawdown_pct"] == pytest.approx(-2.0, abs=0.05)
    assert stats["win_rate_pct"] == pytest.approx(66.7, abs=0.1)


def test_bootstrap_is_deterministic_and_brackets_the_mean():
    constant = np.full(120, 0.01)
    result = lab_lowvol.bootstrap_mean_ci(constant, block=6, resamples=500, seed=7)
    assert result["ci_low_month_pct"] == pytest.approx(1.0)
    assert result["ci_high_month_pct"] == pytest.approx(1.0)
    varied = np.random.default_rng(1).normal(0.002, 0.02, size=120)
    one = lab_lowvol.bootstrap_mean_ci(varied, block=6, resamples=500, seed=42)
    two = lab_lowvol.bootstrap_mean_ci(varied, block=6, resamples=500, seed=42)
    assert one == two
    assert one["ci_low_month_pct"] < one["mean_month_pct"] < one["ci_high_month_pct"]


def test_evaluate_returns_required_gate_structure():
    panel = _panel(days=900)
    summary = lab_lowvol.evaluate(
        panel, label="synthetic",
        windows={"all": ("2010-01-01", "2014-01-01")}, min_months=10)
    assert summary["months"] >= 10
    assert summary["all_gates_passed"] in {True, False}
    for gate in ("min_months", "positive_cagr", "sharpe_ge_0_50",
                 "t_stat_ge_2", "bootstrap_ci_low_gt_0",
                 "max_drawdown_le_30", "positive_subperiods_ge_2",
                 "cost_x2_positive", "beats_buy_hold_sharpe",
                 "drawdown_better_than_buy_hold"):
        assert gate in summary["gates"]
    assert "buy_hold_same_window" in summary
    assert summary["buy_hold_same_window"]["n"] == summary["metrics"]["n"]
