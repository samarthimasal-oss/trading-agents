"""Unit tests for the non-frozen trend-filtered ETF momentum lab."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from scripts import lab_xsmom_trend


def _panel(days=900, trends=None):
    dates = pd.bdate_range("2010-01-01", periods=days)
    base = {
        "SPY": 100.0, "IWM": 60.0, "EFA": 50.0, "EEM": 40.0, "TLT": 90.0,
        "IEF": 85.0, "GLD": 120.0, "DBC": 25.0, "VNQ": 55.0,
    }
    trends = trends or {symbol: 0.0004 for symbol in base}
    data = {}
    for symbol, price in base.items():
        closes = price * (1.0 + trends[symbol]) ** np.arange(days)
        data[symbol] = pd.DataFrame(
            {"open": closes.copy(), "close": closes.copy()}, index=dates)
    return data


def test_above_trend_requires_full_window_and_compares_to_sma():
    dates = pd.bdate_range("2020-01-01", periods=260)
    series = pd.Series(np.linspace(100.0, 200.0, 260), index=dates)
    assert lab_xsmom_trend.above_trend(series, 198, window=200) is None
    assert lab_xsmom_trend.above_trend(series, 199, window=200) is True
    falling = pd.Series(np.r_[np.linspace(100.0, 200.0, 201),
                              np.linspace(199.0, 120.0, 59)], index=dates)
    assert lab_xsmom_trend.above_trend(falling, 259, window=200) is False
    with pytest.raises(ValueError):
        lab_xsmom_trend.above_trend(series, 10, window=1)


def test_select_weights_applies_both_momentum_and_trend_filter():
    close = pd.DataFrame(index=range(301), columns=["A", "B", "C", "D"], dtype=float)
    for symbol in close.columns:
        close[symbol] = 100.0
    # A: positive 12-1 momentum and above trend.
    close["A"] = np.linspace(100.0, 140.0, 301)
    # B: strong positive 12-1 momentum but recent collapse puts it below SMA.
    path = np.r_[np.linspace(100.0, 300.0, 200), np.linspace(300.0, 140.0, 101)]
    close["B"] = path
    # C: below its 200-day SMA and negative momentum.
    close["C"] = np.linspace(100.0, 60.0, 301)
    # D: positive momentum, modest uptrend.
    close["D"] = np.linspace(100.0, 115.0, 301)

    weights = lab_xsmom_trend.select_weights(close, 300, top_n=3)
    assert weights["A"] > 0.0
    assert weights["D"] > 0.0
    assert weights["B"] == 0.0
    assert weights["C"] == 0.0


def test_select_weights_returns_cash_when_momentum_is_negative():
    close = pd.DataFrame(index=range(301), columns=["A", "B"], dtype=float)
    for symbol in close.columns:
        close[symbol] = np.linspace(100.0, 50.0, 301)
    weights = lab_xsmom_trend.select_weights(close, 300, top_n=3)
    assert weights == {"A": 0.0, "B": 0.0}


def test_weights_do_not_depend_on_prices_after_the_signal_date():
    panel = _panel()
    base = lab_xsmom_trend.simulate(panel, mode="xsmom_trend", cost_bps=5.0)
    first = base.iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 5.0
        changed[symbol] = frame
    modified = lab_xsmom_trend.simulate(changed, mode="xsmom_trend", cost_bps=5.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in lab_xsmom_trend.SYMBOLS:
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_cost_multiplier_scales_turnover_and_reduces_net_return():
    panel = _panel()
    base = lab_xsmom_trend.simulate(panel, mode="xsmom_trend", cost_bps=5.0)
    doubled = lab_xsmom_trend.simulate(panel, mode="xsmom_trend", cost_bps=10.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert (doubled["net"] <= base["net"] + 1e-15).all()


def test_buy_hold_is_equal_notional():
    panel = _panel()
    base = lab_xsmom_trend.simulate(panel, mode="buy_hold", cost_bps=5.0)
    assert base["gross_w"].iloc[-1] == pytest.approx(1.0)
    for symbol in lab_xsmom_trend.SYMBOLS:
        assert base[f"{symbol}_w"].iloc[-1] == pytest.approx(
            1.0 / len(lab_xsmom_trend.SYMBOLS))
    assert base["turnover"].sum() > 0


def test_simulation_does_not_report_warmup():
    panel = _panel(days=500)
    monthly = lab_xsmom_trend.simulate(panel, mode="xsmom_trend", cost_bps=5.0)
    dates = pd.bdate_range("2010-01-01", periods=500)
    assert monthly["sig"].min() >= dates[lab_xsmom_trend.LOOKBACK]


def test_simulation_holds_cash_when_all_assets_are_in_downtrend():
    panel = _panel(trends={symbol: -0.0004 for symbol in lab_xsmom_trend.SYMBOLS})
    monthly = lab_xsmom_trend.simulate(panel, mode="xsmom_trend", cost_bps=5.0)
    assert (monthly["active"] == 0).all()
    assert (monthly["gross"] == 0.0).all()
    assert (monthly["net"] == 0.0).all()


def test_performance_metrics_and_bootstrap_are_shared_with_xsmom():
    returns = [0.01, -0.02, 0.015]
    stats = lab_xsmom_trend.performance(returns)
    assert stats["n"] == 3
    mean = np.mean(returns)
    sd = np.std(returns, ddof=1)
    assert stats["sharpe"] == pytest.approx(mean / sd * math.sqrt(12.0), abs=1e-3)
    constant = np.full(120, 0.01)
    result = lab_xsmom_trend.bootstrap_mean_ci(constant, block=6, resamples=500, seed=7)
    assert result["ci_low_month_pct"] == pytest.approx(1.0)
    assert result["ci_high_month_pct"] == pytest.approx(1.0)


def test_evaluate_returns_required_gate_structure():
    panel = _panel(days=900)
    summary = lab_xsmom_trend.evaluate(
        panel, label="synthetic",
        windows={"all": ("2010-01-01", "2014-01-01")}, min_months=10)
    assert summary["months"] >= 10
    assert summary["all_gates_passed"] in {True, False}
    for gate in ("min_months", "positive_cagr", "sharpe_ge_0_50",
                 "t_stat_ge_2", "bootstrap_ci_low_gt_0", "max_drawdown_le_20",
                 "positive_subperiods_ge_2", "cost_x2_positive",
                 "beats_buy_hold_sharpe", "drawdown_better_than_buy_hold"):
        assert gate in summary["gates"]
    assert "buy_hold_same_window" in summary
    assert summary["buy_hold_same_window"]["n"] == summary["metrics"]["n"]
    assert summary["costs"]["avg_trend_blocked"] >= 0.0
