"""Unit tests for the non-frozen relative-value pairs mean-reversion lab."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts import lab_pairs as lab


def _returns(days: int, pattern: str = "alt", *, drift: float = 0.0005,
             amp: float = 0.005) -> np.ndarray:
    t = np.arange(days)
    if pattern == "alt":
        wave = np.where(t % 2 == 0, 1.0, -1.0)
    elif pattern == "blocks":
        wave = np.where((t // 2) % 2 == 0, 1.0, -1.0)
    elif pattern == "flat":
        wave = np.zeros(days)
    else:
        raise ValueError(pattern)
    return drift + amp * wave


def _panel_with_pair(days: int = 420, *, jump: float = 0.04,
                     second_pair: bool = False):
    dates = pd.bdate_range("2020-01-02", periods=days)
    anchors = lab.weekly_anchors(dates)
    sig_i = min(anchors, key=lambda idx: abs(idx - 300))
    t = anchors.index(sig_i)
    assert t + 1 < len(anchors)
    entry_i = sig_i + 1
    exit_i = anchors[t + 1] + 1
    assert entry_i < days and exit_i < days

    base_a = 100.0 * np.cumprod(1.0 + _returns(days, "alt"))
    base_b = 50.0 * np.cumprod(1.0 + _returns(days, "alt"))
    a = base_a.copy()
    a[sig_i:entry_i + 1] *= 1.0 + jump
    frames = {
        "AAA": pd.DataFrame({"open": a, "close": a}, index=dates),
        "BBB": pd.DataFrame({"open": base_b, "close": base_b}, index=dates),
    }
    if second_pair:
        base_c = 75.0 * np.cumprod(1.0 + _returns(days, "blocks"))
        base_d = 25.0 * np.cumprod(1.0 + _returns(days, "blocks"))
        c = base_c.copy()
        c[sig_i:entry_i + 1] *= 1.0 - jump
        frames["CCC"] = pd.DataFrame({"open": c, "close": c}, index=dates)
        frames["DDD"] = pd.DataFrame({"open": base_d, "close": base_d}, index=dates)
    return frames, dates, sig_i, entry_i, exit_i


def test_weekly_anchors_last_common_day_of_iso_week():
    dates = pd.DatetimeIndex([
        "2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07",
        "2020-01-10", "2020-01-13", "2020-01-17", "2020-01-21",
    ])
    anchors = lab.weekly_anchors(dates)
    assert anchors == [1, 4, 6, 7]


def test_formation_returns_and_warmup():
    dates = pd.bdate_range("2020-01-01", periods=80)
    close = pd.DataFrame({
        "AAA": 100.0 * np.cumprod(np.full(80, 1.001)),
        "BBB": 50.0 * np.cumprod(np.full(80, 1.002)),
    }, index=dates)
    returns = lab.formation_returns(close, 60, window=60)
    assert returns is not None
    assert len(returns) == 60
    assert list(returns.columns) == ["AAA", "BBB"]
    assert returns["AAA"].iloc[0] == pytest.approx(0.001)
    assert returns["BBB"].iloc[0] == pytest.approx(0.002)
    assert lab.formation_returns(close, 59, window=60) is None
    assert lab.formation_returns(close, 10, window=60) is None


def test_pair_correlations_sorted_and_excludes_constant():
    dates = pd.bdate_range("2020-01-01", periods=70)
    wave = _returns(70, "alt")
    frame = pd.DataFrame({
        "AAA": wave,
        "BBB": wave,
        "CCC": np.zeros(70),
    }, index=dates)
    pairs = lab.pair_correlations(frame)
    assert len(pairs) == 1
    a, b, corr = pairs[0]
    assert (a, b) == ("AAA", "BBB")
    assert corr == pytest.approx(1.0)


def test_pair_zscore_detects_relative_spike_and_constant_ratio():
    dates = pd.bdate_range("2020-01-01", periods=80)
    base = 100.0 * np.cumprod(1.0 + _returns(80, "alt"))
    a = base.copy()
    a[70] *= 1.10
    close = pd.DataFrame({
        "AAA": a,
        "BBB": 50.0 * np.cumprod(1.0 + _returns(80, "alt")),
    }, index=dates)
    z = lab.pair_zscore(close, "AAA", "BBB", 70, z_window=20)
    assert z is not None and z > 2.0
    flat = pd.DataFrame({
        "AAA": np.full(80, 100.0),
        "BBB": np.full(80, 50.0),
    }, index=dates)
    assert lab.pair_zscore(flat, "AAA", "BBB", 70, z_window=20) is None
    assert lab.pair_zscore(close, "AAA", "BBB", 2, z_window=20) is None


def test_select_pairs_filters_correlation_and_tie_breaks_alphabetically():
    dates = pd.bdate_range("2020-01-01", periods=120)
    wave = _returns(120, "alt")
    close = pd.DataFrame({
        "AAA": 100.0 * np.cumprod(1.0 + wave),
        "BBB": 100.0 * np.cumprod(1.0 + wave),
        "CCC": 100.0 * np.cumprod(1.0 + wave),
        "DDD": 100.0 * np.cumprod(1.0 + wave),
    }, index=dates)
    details, info = lab.select_pairs(
        close, 90, formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=2, enter_z=2.0)
    assert info["eligible_pairs"] == 6
    assert info["qualifying_pairs"] == 6
    assert info["selected_pairs"] == 2
    assert [(item["a"], item["b"]) for item in details] == [
        ("AAA", "BBB"), ("AAA", "CCC"),
    ]
    assert all(item["active"] is False for item in details)
    details_low, info_low = lab.select_pairs(
        close, 90, formation_window=60, z_window=20, min_corr=1.01,
        top_pairs=2, enter_z=2.0)
    assert details_low == []
    assert info_low["qualifying_pairs"] == 0
    assert info_low["selected_pairs"] == 0


def test_select_weights_long_short_signs_gross_and_dollar_neutral():
    frames, dates, sig_i, _, _ = _panel_with_pair(second_pair=False)
    close = pd.DataFrame({symbol: frame["close"] for symbol, frame in frames.items()},
                         index=dates)
    weights, info = lab.select_weights(
        close, sig_i, formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=1, enter_z=2.0)
    assert info["active_pairs"] == 1
    assert weights["AAA"] < 0.0
    assert weights["BBB"] > 0.0
    assert weights["AAA"] == pytest.approx(-0.5)
    assert weights["BBB"] == pytest.approx(0.5)
    assert info["gross_w"] == pytest.approx(1.0)
    assert info["net_w"] == pytest.approx(0.0)
    assert info["long_w"] == pytest.approx(0.5)
    assert info["short_w"] == pytest.approx(0.5)


def test_select_weights_two_active_pairs_equal_gross_opposite_directions():
    frames, dates, sig_i, _, _ = _panel_with_pair(second_pair=True)
    close = pd.DataFrame({symbol: frame["close"] for symbol, frame in frames.items()},
                         index=dates)
    weights, info = lab.select_weights(
        close, sig_i, formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=2, enter_z=2.0)
    assert info["active_pairs"] == 2
    assert weights["AAA"] == pytest.approx(-0.25)
    assert weights["BBB"] == pytest.approx(0.25)
    assert weights["CCC"] == pytest.approx(0.25)
    assert weights["DDD"] == pytest.approx(-0.25)
    assert info["gross_w"] == pytest.approx(1.0)
    assert info["net_w"] == pytest.approx(0.0)
    assert info["long_w"] == pytest.approx(0.5)
    assert info["short_w"] == pytest.approx(0.5)


def test_select_weights_cash_when_no_signal():
    dates = pd.bdate_range("2020-01-01", periods=120)
    wave = _returns(120, "alt")
    close = pd.DataFrame({
        "AAA": 100.0 * np.cumprod(1.0 + wave),
        "BBB": 50.0 * np.cumprod(1.0 + wave),
    }, index=dates)
    weights, info = lab.select_weights(
        close, 90, formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=1, enter_z=2.0)
    assert info["selected_pairs"] == 1
    assert info["active_pairs"] == 0
    assert weights == {"AAA": 0.0, "BBB": 0.0}
    assert info["gross_w"] == 0.0


def test_simulate_executes_next_open_and_charges_turnover_and_borrow():
    frames, dates, sig_i, entry_i, exit_i = _panel_with_pair(second_pair=False)
    weekly = lab.simulate(
        frames, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    row = weekly[weekly["sig"] == dates[sig_i]].iloc[0]
    assert row["entry"] == dates[entry_i]
    assert row["exit"] == dates[exit_i]
    assert row["AAA_w"] == pytest.approx(-0.5)
    assert row["BBB_w"] == pytest.approx(0.5)
    assert row["gross_w"] == pytest.approx(1.0)
    assert row["long_w"] == pytest.approx(0.5)
    assert row["short_w"] == pytest.approx(0.5)
    assert row["net_w"] == pytest.approx(0.0)
    assert row["active"] == 2
    assert row["active_pairs"] == 1
    assert row["borrow"] > 0.0
    assert row["cost"] == pytest.approx(row["turnover"] + row["borrow"])
    assert row["net"] == pytest.approx(row["gross"] - row["cost"])
    assert (weekly["net"] <= weekly["gross"] + 1e-15).all()
    assert row["AAA_r"] < -0.03
    assert row["gross"] > 0.0


def test_cost_multiplier_scales_turnover_borrow_and_cost():
    frames, dates, _, _, _ = _panel_with_pair(second_pair=False)
    base = lab.simulate(
        frames, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    doubled = lab.simulate(
        frames, mode="primary", cost_bps=20.0, borrow_bps=100.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert np.allclose(doubled["borrow"], 2.0 * base["borrow"])
    assert np.allclose(doubled["cost"], 2.0 * base["cost"])
    assert (doubled["net"] <= base["net"] + 1e-15).all()


def test_weights_do_not_depend_on_prices_after_signal_date():
    frames, dates, sig_i, _, _ = _panel_with_pair(second_pair=False)
    base = lab.simulate(
        frames, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    base_row = base[base["sig"] == dates[sig_i]].iloc[0]
    changed = {}
    for symbol, frame in frames.items():
        copy = frame.copy()
        copy.loc[copy.index > dates[sig_i], ["open", "close"]] *= 7.0
        changed[symbol] = copy
    modified = lab.simulate(
        changed, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    mod_row = modified[modified["sig"] == dates[sig_i]].iloc[0]
    assert mod_row["AAA_w"] == pytest.approx(base_row["AAA_w"])
    assert mod_row["BBB_w"] == pytest.approx(base_row["BBB_w"])
    assert len(modified) == len(base)


def test_benchmark_is_equal_weight_long_only_and_aligned():
    frames, dates, _, _, _ = _panel_with_pair(second_pair=False)
    benchmark = lab.simulate(
        frames, mode="benchmark", cost_bps=10.0, borrow_bps=0.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    row = benchmark.iloc[0]
    assert row["AAA_w"] == pytest.approx(0.5)
    assert row["BBB_w"] == pytest.approx(0.5)
    assert row["gross_w"] == pytest.approx(1.0)
    assert row["short_w"] == 0.0
    assert row["borrow"] == 0.0
    summary = lab.evaluate(
        frames, label="synthetic", min_weeks=10, start_date=dates[0],
        formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=1, enter_z=2.0,
        windows={"all": ("2020-01-01", "2024-01-01")})
    assert summary["benchmark_same_window"]["n"] == summary["metrics"]["n"]
    assert summary["cost_x2"]["n"] == summary["metrics"]["n"]
    assert summary["all_gates_passed"] in {True, False}


def test_flat_panel_stays_cash_and_evaluate_has_six_gates():
    dates = pd.bdate_range("2020-01-01", periods=420)
    frames = {
        symbol: pd.DataFrame({"open": np.full(420, 100.0),
                              "close": np.full(420, 100.0)}, index=dates)
        for symbol in ("AAA", "BBB")
    }
    weekly = lab.simulate(
        frames, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=dates[0], formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    assert len(weekly) > 0
    assert (weekly["active"] == 0).all()
    assert (weekly["gross_w"] == 0.0).all()
    assert np.allclose(weekly["gross"], 0.0)
    assert np.allclose(weekly["cost"], 0.0)
    summary = lab.evaluate(
        frames, label="flat", min_weeks=1, start_date=dates[0],
        formation_window=60, z_window=20, min_corr=0.50,
        top_pairs=1, enter_z=2.0,
        windows={"all": ("2020-01-01", "2023-01-01")})
    assert summary["costs"]["cash_weeks"] == summary["weeks"]
    assert list(summary["gates"]) == [
        "min_weeks", "positive_cagr", "sharpe_ge_0_50",
        "max_drawdown_le_20", "cost_x2_positive", "beats_benchmark_sharpe",
    ]
    assert summary["all_gates_passed"] in {True, False}


def test_warmup_and_start_date_are_not_counted():
    frames, dates, _, _, _ = _panel_with_pair(second_pair=False)
    start = dates[250]
    weekly = lab.simulate(
        frames, mode="primary", cost_bps=10.0, borrow_bps=50.0,
        start_date=start, formation_window=60, z_window=20,
        min_corr=0.50, top_pairs=1, enter_z=2.0)
    assert len(weekly) > 0
    assert weekly["sig"].min().to_pydatetime() >= dates[60].to_pydatetime()
    assert (weekly["entry"] >= start).all()
