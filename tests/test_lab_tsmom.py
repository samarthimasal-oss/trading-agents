"""Unit tests for the non-frozen daily time-series momentum lab."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from scripts import lab_tsmom


def _panel(days=150, trends=None, opens=None):
    dates = pd.bdate_range("2020-01-01", periods=days)
    base = {"XAUUSD": 1500.0, "EURUSD": 1.20, "GBPUSD": 1.30, "USDJPY": 110.0}
    trends = trends or {symbol: 0.001 for symbol in base}
    data = {}
    for symbol, price in base.items():
        closes = price * (1.0 + trends[symbol]) ** np.arange(days)
        if opens is None:
            open_series = closes.copy()
        else:
            open_series = opens[symbol]
        data[symbol] = pd.DataFrame(
            {"open": open_series, "close": closes}, index=dates)
    return data


def test_asset_return_handles_usdjpy_inverse_quote():
    assert lab_tsmom.asset_return("XAUUSD", 100.0, 110.0) == pytest.approx(0.10)
    assert lab_tsmom.asset_return("USDJPY", 150.0, 145.0) == pytest.approx(1 - 150 / 145)
    assert lab_tsmom.asset_return("USDJPY", 150.0, 155.0) == pytest.approx(1 - 150 / 155)


def test_one_way_cost_uses_half_spread_and_half_commission():
    # XAUUSD at 2000: ((10 + 2) * 0.01)/2000 + 3.5/(100*2000)
    expected_xau = 12 * 0.01 / 2000 + 3.5 / (100 * 2000)
    assert lab_tsmom.one_way_cost("XAUUSD", 2000.0) == pytest.approx(expected_xau)
    # USDJPY at 150: ((4 + 2) * 0.001)/150 + 3.5/100000
    expected_jpy = 6 * 0.001 / 150 + 3.5 / 100000
    assert lab_tsmom.one_way_cost("USDJPY", 150.0) == pytest.approx(expected_jpy)
    assert lab_tsmom.one_way_cost("XAUUSD", 2000.0, cost_mult=2.0) == pytest.approx(2 * expected_xau)


def test_swap_cost_week_is_positive_debit_for_long_and_short():
    long_cost = lab_tsmom.swap_cost_week("XAUUSD", 1.0, 2000.0)
    short_cost = lab_tsmom.swap_cost_week("XAUUSD", -1.0, 2000.0)
    assert long_cost == pytest.approx(12.6 * 0.01 / 2000 * 7)
    assert short_cost == pytest.approx(4.6 * 0.01 / 2000 * 7)
    assert long_cost > 0 and short_cost > 0


def test_weekly_anchors_are_last_common_date_of_each_iso_week():
    dates = pd.DatetimeIndex(pd.to_datetime([
        "2024-01-01", "2024-01-02", "2024-01-05",
        "2024-01-08", "2024-01-10", "2024-01-12",
    ]))
    assert lab_tsmom.weekly_anchors(dates) == [2, 5]


def test_prepare_panel_aligns_common_dates_and_drops_invalid_rows():
    dates_a = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"])
    dates_b = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    a = pd.DataFrame({"open": [1.0, 2.0, 3.0], "close": [1.1, 2.1, 3.1]}, index=dates_a)
    b = pd.DataFrame({"open": [4.0, 5.0, 6.0], "close": [4.1, 5.1, 6.1]}, index=dates_b)
    close, open_, common = lab_tsmom.prepare_panel({"EURUSD": a, "GBPUSD": b})
    assert list(common) == list(pd.to_datetime(["2024-01-02", "2024-01-03"]))
    assert list(close.columns) == ["EURUSD", "GBPUSD"]
    assert close.loc[pd.Timestamp("2024-01-02"), "EURUSD"] == pytest.approx(2.1)
    assert open_.loc[pd.Timestamp("2024-01-03"), "GBPUSD"] == pytest.approx(5.0)


def test_parse_yahoo_chart_shifts_fx_and_gold_timestamps_to_trading_dates():
    def stamp(dt):
        return int(pd.Timestamp(dt, tz="UTC").timestamp())

    payload = {
        "chart": {"result": [{
            "timestamp": [
                stamp("2024-07-07 23:00:00"),  # Sunday -> Monday London
                stamp("2024-07-08 23:00:00"),  # Monday -> Tuesday London
                stamp("2024-01-08 00:00:00"),  # winter Monday London
            ],
            "indicators": {"quote": [{
                "open": [1.0, 1.1, 1.2],
                "close": [1.05, 1.15, 1.25],
            }]},
        }]}
    }
    fx = lab_tsmom.parse_yahoo_chart(payload, shift="london")
    assert list(fx.index) == list(pd.to_datetime([
        "2024-01-08", "2024-07-08", "2024-07-09"]))

    gold_payload = {
        "chart": {"result": [{
            "timestamp": [stamp("2024-07-08 04:00:00"), stamp("2024-01-08 05:00:00")],
            "indicators": {"quote": [{
                "open": [2300.0, 2050.0],
                "close": [2310.0, 2060.0],
            }]},
        }]}
    }
    gold = lab_tsmom.parse_yahoo_chart(gold_payload, shift="ny")
    assert list(gold.index) == list(pd.to_datetime(["2024-01-08", "2024-07-08"]))
    assert gold.loc[pd.Timestamp("2024-07-08"), "close"] == pytest.approx(2310.0)


def test_equal_weight_long_only_selects_only_positive_momentum_assets():
    trends = {"XAUUSD": 0.001, "EURUSD": 0.001, "GBPUSD": -0.001, "USDJPY": -0.001}
    weekly = lab_tsmom.simulate(_panel(trends=trends), lookbacks=(63,),
                                mode="equal_weight")
    last = weekly.iloc[-1]
    assert last["XAUUSD_w"] == pytest.approx(0.5)
    assert last["EURUSD_w"] == pytest.approx(0.5)
    assert last["GBPUSD_w"] == 0.0
    assert last["USDJPY_w"] == 0.0
    assert last["gross_w"] == pytest.approx(1.0)
    assert last["active"] == 2
    # The lookback warm-up is not reported as a weekly observation.
    all_dates = pd.bdate_range("2020-01-01", periods=150)
    assert weekly["sig"].min() >= all_dates[63]
    assert weekly.iloc[0]["active"] > 0


def test_weights_do_not_depend_on_prices_after_the_signal_date():
    panel = _panel(trends={symbol: 0.001 for symbol in lab_tsmom.SYMBOLS})
    base = lab_tsmom.simulate(panel, lookbacks=(63,), mode="equal_weight")
    first_active = base[base["active"] > 0].iloc[0]
    sig_date = first_active["sig"]
    changed = {}
    for symbol, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 5.0
        changed[symbol] = frame
    modified = lab_tsmom.simulate(changed, lookbacks=(63,), mode="equal_weight")
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in lab_tsmom.SYMBOLS:
        assert row[f"{symbol}_w"] == pytest.approx(first_active[f"{symbol}_w"])
    # Changing future closes is visible to later signals, so the later book
    # is allowed to differ; only the week ending at sig_date must match.
    assert len(modified) == len(base)


def test_buy_hold_is_equal_notional_and_cost_multiplier_scales_turnover():
    panel = _panel(trends={symbol: 0.001 for symbol in lab_tsmom.SYMBOLS})
    base = lab_tsmom.simulate(panel, mode="buy_hold", cost_mult=1.0)
    doubled = lab_tsmom.simulate(panel, mode="buy_hold", cost_mult=2.0)
    assert base["gross_w"].iloc[-1] == pytest.approx(1.0)
    for symbol in lab_tsmom.SYMBOLS:
        assert base[f"{symbol}_w"].iloc[-1] == pytest.approx(0.25)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert np.all(doubled["net"] <= base["net"] + 1e-15)


def test_performance_metrics_match_manual_calculation():
    returns = [0.01, -0.02, 0.015]
    stats = lab_tsmom.performance(returns)
    assert stats["n"] == 3
    mean = np.mean(returns)
    sd = np.std(returns, ddof=1)
    assert stats["mean_week_pct"] == pytest.approx(mean * 100, abs=1e-4)
    assert stats["vol_ann_pct"] == pytest.approx(sd * math.sqrt(52) * 100, abs=0.01)
    assert stats["sharpe"] == pytest.approx(mean / sd * math.sqrt(52), abs=1e-3)
    assert stats["max_drawdown_pct"] == pytest.approx(-2.0, abs=0.05)
    assert stats["win_rate_pct"] == pytest.approx(66.7, abs=0.1)


def test_bootstrap_is_deterministic_and_brackets_the_mean():
    constant = np.full(120, 0.01)
    result = lab_tsmom.bootstrap_mean_ci(constant, block=10, resamples=500, seed=7)
    assert result["ci_low_week_pct"] == pytest.approx(1.0)
    assert result["ci_high_week_pct"] == pytest.approx(1.0)
    varied = np.random.default_rng(1).normal(0.002, 0.02, size=120)
    one = lab_tsmom.bootstrap_mean_ci(varied, block=10, resamples=500, seed=42)
    two = lab_tsmom.bootstrap_mean_ci(varied, block=10, resamples=500, seed=42)
    assert one == two
    assert one["ci_low_week_pct"] < one["mean_week_pct"] < one["ci_high_week_pct"]


def test_evaluate_returns_required_gate_structure():
    panel = _panel(days=160, trends={symbol: 0.001 for symbol in lab_tsmom.SYMBOLS})
    summary = lab_tsmom.evaluate(
        panel, label="synthetic", windows={"all": ("2020-01-01", "2021-01-01")},
        min_weeks=10)
    assert summary["weeks"] >= 10
    assert summary["all_gates_passed"] in {True, False}
    for gate in ("min_weeks", "positive_cagr", "sharpe_ge_0_40",
                 "bootstrap_ci_low_gt_0", "max_drawdown_le_20",
                 "positive_subperiods_ge_2", "cost_x2_positive",
                 "beats_buy_hold_sharpe"):
        assert gate in summary["gates"]
    assert "buy_hold_same_window" in summary
    assert summary["buy_hold_same_window"]["n"] == summary["metrics"]["n"]
