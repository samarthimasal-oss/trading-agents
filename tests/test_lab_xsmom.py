"""Unit tests for the non-frozen cross-sectional ETF momentum lab."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from scripts import lab_xsmom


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


def test_parse_yahoo_etf_uses_adjusted_open_and_close_and_drops_weekends():
    def stamp(dt):
        return int(pd.Timestamp(dt, tz="UTC").timestamp())

    payload = {
        "chart": {"result": [{
            "timestamp": [
                stamp("2024-07-01 13:30:00"),
                stamp("2024-07-02 13:30:00"),
                stamp("2024-07-06 13:30:00"),  # Saturday
            ],
            "indicators": {
                "quote": [{
                    "open": [100.0, 200.0, 300.0],
                    "close": [110.0, 220.0, 330.0],
                }],
                "adjclose": [{"adjclose": [121.0, 242.0, 363.0]}],
            },
        }]}
    }
    frame = lab_xsmom.parse_yahoo_etf(payload)
    assert list(frame.index) == list(pd.to_datetime(["2024-07-01", "2024-07-02"]))
    assert frame.loc[pd.Timestamp("2024-07-01"), "open"] == pytest.approx(110.0)
    assert frame.loc[pd.Timestamp("2024-07-01"), "close"] == pytest.approx(121.0)
    assert frame.loc[pd.Timestamp("2024-07-02"), "open"] == pytest.approx(220.0)
    assert frame.loc[pd.Timestamp("2024-07-02"), "close"] == pytest.approx(242.0)


def test_monthly_anchors_are_last_common_date_of_each_month():
    dates = pd.DatetimeIndex(pd.to_datetime([
        "2024-01-30", "2024-01-31", "2024-02-01", "2024-02-29",
    ]))
    assert lab_xsmom.monthly_anchors(dates) == [1, 3]


def test_momentum_skips_most_recent_month():
    close = pd.Series(np.linspace(100.0, 400.0, 301))
    # sig_i=300 -> lookback at 48, skip at 279.
    close.iloc[48] = 100.0
    close.iloc[279] = 150.0
    assert lab_xsmom.momentum(close, 300) == pytest.approx(0.5)
    assert lab_xsmom.momentum(close, 251) is None


def test_select_weights_holds_top_n_positive_momentum_assets():
    close = pd.DataFrame(index=range(300), columns=["A", "B", "C", "D"], dtype=float)
    for symbol, value in {"A": 0.10, "B": 0.20, "C": -0.05, "D": 0.05}.items():
        close[symbol] = 100.0
        close.loc[48, symbol] = 100.0
        close.loc[279, symbol] = 100.0 * (1.0 + value)
    weights = lab_xsmom.select_weights(close, 300, top_n=3)
    assert weights["A"] == pytest.approx(1.0 / 3.0)
    assert weights["B"] == pytest.approx(1.0 / 3.0)
    assert weights["D"] == pytest.approx(1.0 / 3.0)
    assert weights["C"] == 0.0
    assert sum(weights.values()) == pytest.approx(1.0)

    top_two = lab_xsmom.select_weights(close, 300, top_n=2)
    assert top_two["B"] == pytest.approx(0.5)
    assert top_two["A"] == pytest.approx(0.5)
    assert top_two["D"] == 0.0


def test_select_weights_returns_cash_when_no_positive_momentum():
    close = pd.DataFrame(index=range(300), columns=["A", "B"], dtype=float)
    for symbol in close.columns:
        close[symbol] = 100.0
        close.loc[48, symbol] = 200.0
        close.loc[279, symbol] = 100.0
    weights = lab_xsmom.select_weights(close, 300, top_n=3)
    assert weights == {"A": 0.0, "B": 0.0}


def test_weights_do_not_depend_on_prices_after_the_signal_date():
    panel = _panel()
    base = lab_xsmom.simulate(panel, mode="xsmom", cost_bps=5.0)
    first = base.iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 5.0
        changed[symbol] = frame
    modified = lab_xsmom.simulate(changed, mode="xsmom", cost_bps=5.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in lab_xsmom.SYMBOLS:
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_cost_multiplier_scales_turnover_and_reduces_net_return():
    panel = _panel()
    base = lab_xsmom.simulate(panel, mode="xsmom", cost_bps=5.0)
    doubled = lab_xsmom.simulate(panel, mode="xsmom", cost_bps=10.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert np.all(doubled["net"] <= base["net"] + 1e-15)


def test_buy_hold_is_equal_notional():
    panel = _panel()
    base = lab_xsmom.simulate(panel, mode="buy_hold", cost_bps=5.0)
    assert base["gross_w"].iloc[-1] == pytest.approx(1.0)
    for symbol in lab_xsmom.SYMBOLS:
        assert base[f"{symbol}_w"].iloc[-1] == pytest.approx(1.0 / len(lab_xsmom.SYMBOLS))
    assert base["turnover"].sum() > 0


def test_simulation_holds_cash_when_all_momentum_is_negative():
    panel = _panel(trends={symbol: -0.0004 for symbol in lab_xsmom.SYMBOLS})
    monthly = lab_xsmom.simulate(panel, mode="xsmom", cost_bps=5.0)
    assert (monthly["active"] == 0).all()
    assert (monthly["gross"] == 0.0).all()
    assert (monthly["net"] == 0.0).all()


def test_simulation_does_not_report_lookback_warmup():
    panel = _panel(days=500)
    monthly = lab_xsmom.simulate(panel, mode="xsmom", cost_bps=5.0)
    dates = pd.bdate_range("2010-01-01", periods=500)
    assert monthly["sig"].min() >= dates[lab_xsmom.LOOKBACK]


def test_performance_metrics_match_manual_calculation():
    returns = [0.01, -0.02, 0.015]
    stats = lab_xsmom.performance(returns)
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
    result = lab_xsmom.bootstrap_mean_ci(constant, block=6, resamples=500, seed=7)
    assert result["ci_low_month_pct"] == pytest.approx(1.0)
    assert result["ci_high_month_pct"] == pytest.approx(1.0)
    varied = np.random.default_rng(1).normal(0.002, 0.02, size=120)
    one = lab_xsmom.bootstrap_mean_ci(varied, block=6, resamples=500, seed=42)
    two = lab_xsmom.bootstrap_mean_ci(varied, block=6, resamples=500, seed=42)
    assert one == two
    assert one["ci_low_month_pct"] < one["mean_month_pct"] < one["ci_high_month_pct"]


def test_evaluate_returns_required_gate_structure():
    panel = _panel(days=900)
    summary = lab_xsmom.evaluate(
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
    assert "spy_buy_hold_same_window" in summary
    assert summary["buy_hold_same_window"]["n"] == summary["metrics"]["n"]
