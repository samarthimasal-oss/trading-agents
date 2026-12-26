"""Unit tests for the non-frozen country-ETF trend lab."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from scripts import lab_country_trend as lab


def _panel(days=1100, seed=11, start="2018-01-01"):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=days)
    data = {}
    for index, symbol in enumerate(lab.SYMBOLS):
        sigma = 0.003 + 0.0005 * (index % 4)
        returns = 0.0003 + sigma * rng.normal(size=days)
        closes = 100.0 * np.cumprod(1.0 + returns)
        opens = closes * (1.0 + 0.0001 * rng.normal(size=days))
        data[symbol] = pd.DataFrame({"open": opens, "close": closes}, index=dates)
    return data


def _rising_panel(days=320):
    dates = pd.bdate_range("2018-01-01", periods=days)
    data = {}
    for index, symbol in enumerate(lab.SYMBOLS):
        slope = 0.0005 + 0.0002 * index
        closes = 100.0 * np.exp(slope * np.arange(days))
        data[symbol] = pd.DataFrame({"open": closes, "close": closes}, index=dates)
    return data


def test_select_weights_requires_positive_momentum_and_trend():
    days = 300
    dates = pd.bdate_range("2018-01-01", periods=days)
    data = {}
    for symbol in lab.SYMBOLS:
        data[symbol] = 100.0 * np.exp(0.0012 * np.arange(days))
    # EWA falls steadily: negative momentum.
    data["EWA"] = 100.0 * np.exp(-0.0010 * np.arange(days))
    # EWC rose for most of the window, then dropped below its 200-day SMA
    # while 12-1 momentum (which skips the last 21 bars) stays positive.
    rise = 100.0 * np.exp(0.4 * np.arange(261) / 260.0)
    drop = rise[-1] * (0.98 ** np.arange(1, days - len(rise) + 1))
    data["EWC"] = np.concatenate([rise, drop])
    close = pd.DataFrame(data, index=dates)
    sig_i = 270
    weights, info = lab.select_weights(close, sig_i)
    assert info["eligible"] == len(lab.SYMBOLS) - 2
    assert weights["EWA"] == 0.0
    assert weights["EWC"] == 0.0
    active = [symbol for symbol in lab.SYMBOLS if symbol not in {"EWA", "EWC"}]
    assert all(weights[symbol] > 0.0 for symbol in active)
    assert sum(weights.values()) == pytest.approx(info["scale"])
    assert info["scale"] <= lab.MAX_LEVERAGE
    base = info["scale"] / len(active)
    assert all(weights[symbol] == pytest.approx(base) for symbol in active)


def test_portfolio_volatility_uses_equal_weight_returns():
    rng = np.random.default_rng(5)
    days = 100
    dates = pd.bdate_range("2020-01-01", periods=days)
    returns = rng.normal(0.0005, 0.01, size=(days, 2))
    close = pd.DataFrame(
        {"A": 100.0 * np.cumprod(1.0 + returns[:, 0]),
         "B": 100.0 * np.cumprod(1.0 + returns[:, 1])},
        index=dates,
    )
    selected = ["A", "B"]
    sig_i = days - 1
    got = lab.portfolio_realized_vol(close, selected, sig_i, vol_window=63)
    window = close[selected].pct_change().iloc[sig_i - 63 + 1:sig_i + 1]
    expected = float(window.mean(axis=1).std(ddof=1) * math.sqrt(252.0))
    assert got == pytest.approx(expected)


def test_vol_scaling_reduces_exposure_and_caps_at_one():
    days = 300
    dates = pd.bdate_range("2018-01-01", periods=days)
    # Low-volatility rising series: scale should be capped at 1.0.
    low = 100.0 * np.cumprod(np.where(np.arange(days) % 2 == 0, 1.0010, 1.0008))
    low_panel = {symbol: pd.DataFrame({"open": low, "close": low}, index=dates)
                 for symbol in lab.SYMBOLS}
    close_low = pd.DataFrame({symbol: frame["close"] for symbol, frame in low_panel.items()})
    weights_low, info_low = lab.select_weights(close_low, 280)
    assert info_low["scale"] == pytest.approx(1.0)
    assert sum(weights_low.values()) == pytest.approx(1.0)

    # High-volatility series with positive drift: scale should be below 1.0.
    high = 100.0 * np.cumprod(np.where(np.arange(days) % 2 == 0, 1.012, 0.991))
    close_high = pd.DataFrame({symbol: high for symbol in lab.SYMBOLS}, index=dates)
    weights_high, info_high = lab.select_weights(close_high, 280)
    assert info_high["ex_ante_vol_ann"] > lab.TARGET_VOL
    assert info_high["scale"] == pytest.approx(
        lab.TARGET_VOL / info_high["ex_ante_vol_ann"])
    assert info_high["scale"] < 1.0
    assert sum(weights_high.values()) == pytest.approx(info_high["scale"])
    assert all(value > 0.0 for value in weights_high.values())
    assert info_high["scale"] < info_low["scale"]


def test_weights_do_not_depend_on_prices_after_the_signal_date():
    panel = _panel(days=700)
    base = lab.simulate(panel, mode="primary", cost_bps=10.0)
    first = base.iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "close"]] *= 7.0
        changed[symbol] = frame
    modified = lab.simulate(changed, mode="primary", cost_bps=10.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in lab.SYMBOLS:
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_cash_when_no_etf_is_eligible():
    days = 320
    dates = pd.bdate_range("2018-01-01", periods=days)
    falling = 100.0 * np.exp(-0.002 * np.arange(days))
    panel = {symbol: pd.DataFrame({"open": falling, "close": falling}, index=dates)
             for symbol in lab.SYMBOLS}
    monthly = lab.simulate(panel, mode="primary", cost_bps=10.0)
    assert len(monthly) > 0
    assert (monthly["active"] == 0).all()
    assert (monthly["gross_w"] == 0.0).all()
    assert np.allclose(monthly["gross"], 0.0)
    assert np.allclose(monthly["turnover"], 0.0)
    summary = lab.evaluate(panel, label="falling", min_months=1,
                           windows={"all": ("2018-01-01", "2020-01-01")})
    assert summary["costs"]["cash_months"] == summary["months"]


def test_cost_multiplier_scales_turnover_and_reduces_net_return():
    panel = _panel(days=700)
    base = lab.simulate(panel, mode="primary", cost_bps=10.0)
    doubled = lab.simulate(panel, mode="primary", cost_bps=20.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert (doubled["net"] <= base["net"] + 1e-15).all()


def test_benchmark_is_equal_weight_fully_invested_and_aligned():
    panel = _panel(days=800)
    benchmark = lab.simulate(panel, mode="benchmark", cost_bps=10.0)
    last = benchmark.iloc[-1]
    assert last["active"] == len(lab.SYMBOLS)
    assert last["gross_w"] == pytest.approx(1.0)
    for symbol in lab.SYMBOLS:
        assert last[f"{symbol}_w"] == pytest.approx(1.0 / len(lab.SYMBOLS))
    summary = lab.evaluate(panel, label="synthetic", min_months=10,
                           windows={"all": ("2018-01-01", "2022-01-01")})
    assert summary["benchmark_same_window"]["n"] == summary["metrics"]["n"]
    assert summary["all_gates_passed"] in {True, False}
    for gate in ("min_months", "positive_cagr", "sharpe_ge_0_50",
                 "t_stat_ge_2", "bootstrap_ci_low_gt_0",
                 "max_drawdown_le_20", "positive_subperiods_ge_2",
                 "cost_x2_positive", "beats_benchmark_sharpe",
                 "drawdown_better_than_benchmark"):
        assert gate in summary["gates"]


def test_warmup_and_start_date_are_not_counted():
    panel = _panel(days=700, start="2018-01-02")
    monthly = lab.simulate(panel, mode="primary", cost_bps=10.0,
                           start_date="2019-01-01")
    assert len(monthly) > 0
    assert (monthly["entry"] >= pd.Timestamp("2019-01-01")).all()
    dates = pd.bdate_range("2018-01-02", periods=700)
    assert monthly["sig"].min() >= dates[lab.WARMUP]


def test_momentum_uses_12_1_bars_and_above_trend_is_strict():
    dates = pd.bdate_range("2020-01-01", periods=300)
    closes = pd.Series(100.0 * np.exp(0.0008 * np.arange(300)), index=dates)
    sig_i = 270
    expected = closes.iloc[sig_i - lab.SKIP] / closes.iloc[sig_i - lab.LOOKBACK] - 1.0
    assert lab.momentum(closes, sig_i) == pytest.approx(expected)
    assert lab.above_trend(closes, sig_i) is True
    flat = pd.Series(np.full(300, 100.0), index=dates)
    assert lab.above_trend(flat, sig_i) is False
