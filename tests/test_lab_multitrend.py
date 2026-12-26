"""Unit tests for the non-frozen multi-asset long-short trend lab."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts import lab_multitrend as lab


def _panel(days=800, symbols=("UP", "DOWN")):
    dates = pd.bdate_range("2020-01-01", periods=days)
    data = {}
    for index, symbol in enumerate(symbols):
        if symbol == "UP":
            daily = 0.0004 + 0.00015 * np.where(np.arange(days) % 2 == 0, 1.0, -1.0)
        elif symbol == "DOWN":
            daily = -0.0004 + 0.00015 * np.where(np.arange(days) % 2 == 0, -1.0, 1.0)
        elif symbol == "FLAT":
            daily = np.zeros(days)
        elif symbol == "NOISY":
            daily = 0.00015 * np.where(np.arange(days) % 2 == 0, 1.0, -1.0)
        else:
            daily = 0.0002 * np.where(np.arange(days) % 2 == 0, 1.0, -1.0)
        close = 100.0 * np.cumprod(1.0 + daily)
        data[symbol] = pd.DataFrame(
            {"open": close, "close": close}, index=dates,
        )
    return data, dates


def test_lookback_return_and_trend_score():
    dates = pd.bdate_range("2020-01-01", periods=400)
    close = pd.Series(100.0 * np.cumprod(np.full(400, 1.001)), index=dates)
    assert lab.lookback_return(close, 300, 21) == pytest.approx(1.001 ** 21 - 1.0)
    assert lab.trend_score(close, 300) == pytest.approx(1.0)
    assert lab.lookback_return(close, 10, 21) is None
    assert lab.trend_score(close, 10) is None


def test_trend_score_handles_mixed_signs():
    dates = pd.bdate_range("2020-01-01", periods=300)
    values = np.ones(300) * 100.0
    # Fall over the first 200 days, then rise sharply over the last 60 days:
    # 252-day return is negative while 21-day and 63-day returns are positive.
    values[100:] = np.linspace(80.0, 60.0, 200)
    values[240:] = np.linspace(61.0, 120.0, 60)
    close = pd.Series(values, index=dates)
    # At sig_i=252: last 21 days are rising (positive), last 63 include the
    # recovery (positive), last 252 from 100 to ~90 is negative.
    score = lab.trend_score(close, 252)
    assert score == pytest.approx(1.0 / 3.0)


def test_select_weights_is_long_short_inverse_vol_and_gross_capped():
    data, dates = _panel()
    close = pd.DataFrame({symbol: frame["close"] for symbol, frame in data.items()})
    sig_i = 400
    weights, info = lab.select_weights(close, sig_i)
    assert weights["UP"] > 0
    assert weights["DOWN"] < 0
    assert info["long_count"] == 1
    assert info["short_count"] == 1
    assert sum(abs(value) for value in weights.values()) == pytest.approx(info["scale"])
    assert info["scale"] <= lab.MAX_LEVERAGE + 1e-12
    # A tight leverage cap must bind; a high cap must still respect target vol.
    capped, info_capped = lab.select_weights(close, sig_i, max_leverage=0.25)
    assert info_capped["scale"] <= 0.25 + 1e-12
    assert sum(abs(value) for value in capped.values()) == pytest.approx(info_capped["scale"])


def test_select_weights_excludes_zero_vol_assets_and_fails_closed():
    data, _ = _panel(symbols=("UP", "FLAT"))
    close = pd.DataFrame({symbol: frame["close"] for symbol, frame in data.items()})
    weights, info = lab.select_weights(close, 400)
    assert weights["FLAT"] == 0.0
    assert info["eligible"] == 1
    flat = {"FLAT": data["FLAT"]}
    flat_weights, flat_info = lab.select_weights(
        pd.DataFrame({"FLAT": data["FLAT"]["close"]}), 400)
    assert all(value == 0.0 for value in flat_weights.values())
    assert flat_info["eligible"] == 0
    assert flat_weights["FLAT"] == 0.0


def test_simulate_long_short_returns_costs_and_borrow():
    data, dates = _panel(symbols=("UP", "DOWN", "FLAT"))
    weekly = lab.simulate(data, mode="primary", cost_bps=10.0, borrow_bps=50.0)
    first = weekly.iloc[0]
    assert first["sig"] >= dates[lab.WARMUP]
    assert first["entry"] > first["sig"]
    assert first["UP_w"] > 0
    assert first["DOWN_w"] < 0
    assert first["FLAT_w"] == 0.0
    assert first["active"] == 2
    assert first["gross_w"] <= lab.MAX_LEVERAGE + 1e-12
    assert first["long_w"] > 0 and first["short_w"] > 0
    assert first["borrow"] > 0
    assert first["cost"] == pytest.approx(first["turnover"] + first["borrow"])
    assert first["net"] == pytest.approx(first["gross"] - first["cost"])
    assert (weekly["net"] <= weekly["gross"] + 1e-15).all()


def test_cost_multiplier_scales_turnover_and_borrow():
    data, _ = _panel(symbols=("UP", "DOWN"))
    base = lab.simulate(data, mode="primary", cost_bps=10.0, borrow_bps=50.0)
    doubled = lab.simulate(data, mode="primary", cost_bps=20.0, borrow_bps=100.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert np.allclose(doubled["borrow"], 2.0 * base["borrow"])
    assert np.allclose(doubled["cost"], 2.0 * base["cost"])
    assert (doubled["net"] <= base["net"] + 1e-15).all()


def test_weights_do_not_depend_on_prices_after_signal_date():
    data, _ = _panel(symbols=("UP", "DOWN"))
    base = lab.simulate(data, mode="primary", cost_bps=10.0)
    first = base.iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in data.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 7.0
        changed[symbol] = frame
    modified = lab.simulate(changed, mode="primary", cost_bps=10.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in ("UP", "DOWN"):
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_flat_market_stays_cash_and_evaluate_has_six_gates():
    data, _ = _panel(days=650, symbols=("FLAT",))
    monthly = lab.simulate(data, mode="primary", cost_bps=10.0, borrow_bps=50.0)
    assert len(monthly) > 0
    assert (monthly["active"] == 0).all()
    assert (monthly["gross_w"] == 0.0).all()
    assert np.allclose(monthly["gross"], 0.0)
    assert np.allclose(monthly["cost"], 0.0)
    summary = lab.evaluate(
        data, label="flat", min_months=1,
        windows={"all": ("2020-01-01", "2023-01-01")})
    assert summary["costs"]["cash_months"] == summary["months"]
    assert list(summary["gates"]) == [
        "min_months", "positive_cagr", "sharpe_ge_0_50",
        "max_drawdown_le_20", "cost_x2_positive", "beats_benchmark_sharpe",
    ]
    assert summary["all_gates_passed"] in {True, False}


def test_benchmark_is_equal_weight_long_only_and_aligned():
    data, _ = _panel(symbols=("UP", "DOWN"))
    benchmark = lab.simulate(data, mode="benchmark", cost_bps=10.0)
    last = benchmark.iloc[-1]
    assert last["active"] == 2
    assert last["gross_w"] == pytest.approx(1.0)
    assert last["UP_w"] == pytest.approx(0.5)
    assert last["DOWN_w"] == pytest.approx(0.5)
    assert last["short_w"] == 0.0
    assert last["borrow"] == 0.0
    summary = lab.evaluate(
        data, label="synthetic", min_months=10,
        windows={"all": ("2020-01-01", "2024-01-01")})
    assert summary["benchmark_same_window"]["n"] == summary["metrics"]["n"]
    assert summary["cost_x2"]["n"] == summary["metrics"]["n"]
    assert summary["all_gates_passed"] in {True, False}


def test_warmup_and_start_date_are_not_counted():
    data, dates = _panel(symbols=("UP", "DOWN"))
    monthly = lab.simulate(data, mode="primary", cost_bps=10.0,
                           start_date="2021-01-01")
    assert len(monthly) > 0
    assert monthly["sig"].min() >= dates[lab.WARMUP]
    assert (monthly["entry"] >= pd.Timestamp("2021-01-01")).all()
