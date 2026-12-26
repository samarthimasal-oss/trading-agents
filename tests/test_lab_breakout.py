"""Unit tests for the non-frozen commodity breakout-retest lab."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from scripts import lab_breakout as lab


def _flat_panel(days=420, symbols=("A", "B"), start="2020-01-01"):
    dates = pd.bdate_range(start, periods=days)
    data = {}
    for symbol in symbols:
        data[symbol] = pd.DataFrame(
            {"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0},
            index=dates,
        )
    return data, dates


def _breakout_panel():
    """Flat panel with one causal breakout, retest, rally and stop-out."""
    data, dates = _flat_panel(days=420)
    anchors = lab.weekly_anchors(dates)
    sig_pos = next(k for k, idx in enumerate(anchors) if idx >= 210)
    sig_i = anchors[sig_pos]
    next_sig_i = anchors[sig_pos + 1]
    sig2_i = anchors[sig_pos + 2]
    next_sig2_i = anchors[sig_pos + 3]
    frame = data["A"]
    # Breakout week: close 110 > prior 100-day high (100) and > SMA200.
    frame.iloc[sig_i] = [105.0, 110.0, 105.0, 110.0]
    # Retest week: low touches the breakout level, close holds above it.
    for i in range(sig_i + 1, next_sig_i + 1):
        frame.iloc[i] = [108.0, 110.0, 100.0, 108.0]
    # Rally week after entry at next_sig_i + 1 open.
    for i in range(next_sig_i + 1, sig2_i + 1):
        frame.iloc[i] = [108.0, 120.0, 108.0, 120.0]
    # Crash week: close below the trailing stop and 50-day low.
    for i in range(sig2_i + 1, next_sig2_i + 1):
        frame.iloc[i] = [80.0, 85.0, 80.0, 80.0]
    return data, dates, {
        "sig_i": sig_i,
        "next_sig_i": next_sig_i,
        "sig2_i": sig2_i,
        "next_sig2_i": next_sig2_i,
    }


def test_parse_yahoo_etf_adjusts_ohlc_and_drops_weekend():
    stamps = [
        int(datetime(2020, 1, 2, tzinfo=timezone.utc).timestamp()),
        int(datetime(2020, 1, 3, tzinfo=timezone.utc).timestamp()),
        int(datetime(2020, 1, 4, tzinfo=timezone.utc).timestamp()),
    ]
    payload = {
        "chart": {
            "result": [{
                "timestamp": stamps,
                "indicators": {
                    "quote": [{
                        "open": [10.0, 11.0, 12.0],
                        "high": [12.0, 13.0, 14.0],
                        "low": [9.0, 10.0, 11.0],
                        "close": [11.0, 12.0, 13.0],
                    }],
                    "adjclose": [{"adjclose": [22.0, 24.0, 26.0]}],
                },
            }]
        }
    }
    frame = lab.parse_yahoo_etf(payload)
    assert len(frame) == 2
    assert list(frame.index) == [pd.Timestamp("2020-01-02"), pd.Timestamp("2020-01-03")]
    first = frame.iloc[0]
    assert first["open"] == pytest.approx(20.0)
    assert first["high"] == pytest.approx(24.0)
    assert first["low"] == pytest.approx(18.0)
    assert first["close"] == pytest.approx(22.0)


def test_weekly_anchors_are_last_common_day_of_iso_week():
    dates = pd.bdate_range("2020-01-01", periods=10)
    assert lab.weekly_anchors(dates) == [2, 7, 9]


def test_indicators_do_not_use_future_prices():
    dates = pd.bdate_range("2020-01-01", periods=320)
    close = pd.Series(100.0 + np.arange(320) * 0.1, index=dates)
    high = close + 1.0
    low = close - 1.0
    base_atr = lab.atr(high, low, close)
    base_high = lab.donchian_high(high)
    base_low = lab.donchian_low(low)
    base_sma = lab.sma(close, 200)
    changed_close = close.copy()
    changed_high = high.copy()
    changed_low = low.copy()
    changed_close.iloc[250:] *= 5.0
    changed_high.iloc[250:] *= 5.0
    changed_low.iloc[250:] *= 5.0
    assert lab.atr(changed_high, changed_low, changed_close).iloc[200] == pytest.approx(base_atr.iloc[200])
    assert lab.donchian_high(changed_high).iloc[200] == pytest.approx(base_high.iloc[200])
    assert lab.donchian_low(changed_low).iloc[200] == pytest.approx(base_low.iloc[200])
    assert lab.sma(changed_close, 200).iloc[200] == pytest.approx(base_sma.iloc[200])


def test_breakout_retest_entry_and_atr_stop_exit():
    data, dates, idx = _breakout_panel()
    weekly = lab.simulate(data, mode="primary", cost_bps=10.0)
    entry_rows = weekly[weekly["entries"] > 0]
    assert len(entry_rows) == 1
    row = entry_rows.iloc[0]
    assert row["sig"] == dates[idx["next_sig_i"]]
    assert row["entry"] == dates[idx["next_sig_i"] + 1]
    assert row["A_w"] > 0.0
    assert row["B_w"] == 0.0
    assert row["active"] == 1
    exit_rows = weekly[weekly["exits"] > 0]
    assert len(exit_rows) >= 1
    assert exit_rows.iloc[0]["sig"] >= dates[idx["sig2_i"]]
    after = weekly[weekly["sig"] > exit_rows.iloc[0]["sig"]]
    assert (after["active"] == 0).all()


def test_breakout_without_retest_expires_and_stays_cash():
    data, dates = _flat_panel(days=420)
    anchors = lab.weekly_anchors(dates)
    sig_pos = next(k for k, idx in enumerate(anchors) if idx >= 210)
    sig_i = anchors[sig_pos]
    frame = data["A"]
    frame.iloc[sig_i] = [105.0, 110.0, 105.0, 110.0]
    # Price stays well above the breakout level for 15 trading days: no retest.
    for i in range(sig_i + 1, sig_i + 16):
        frame.iloc[i] = [115.0, 115.0, 112.0, 115.0]
    # Then falls below the 200-day SMA, so no fresh setup is created.
    for i in range(sig_i + 16, len(dates)):
        frame.iloc[i] = [90.0, 90.0, 90.0, 90.0]
    weekly = lab.simulate(data, mode="primary", cost_bps=10.0)
    assert int(weekly["entries"].sum()) == 0
    assert int(weekly["active"].max()) == 0


def test_flat_market_stays_cash_and_evaluate_has_six_gates():
    data, _ = _flat_panel(days=320)
    weekly = lab.simulate(data, mode="primary", cost_bps=10.0)
    assert len(weekly) > 0
    assert (weekly["active"] == 0).all()
    assert (weekly["gross_w"] == 0.0).all()
    assert np.allclose(weekly["gross"], 0.0)
    assert np.allclose(weekly["turnover"], 0.0)
    summary = lab.evaluate(
        data, label="flat", min_weeks=1,
        windows={"all": ("2020-01-01", "2021-01-01")})
    assert summary["costs"]["cash_weeks"] == summary["weeks"]
    assert list(summary["gates"]) == [
        "min_weeks", "positive_cagr", "sharpe_ge_0_50",
        "max_drawdown_le_20", "cost_x2_positive", "beats_benchmark_sharpe",
    ]
    assert summary["all_gates_passed"] in {True, False}


def test_weights_do_not_depend_on_prices_after_signal_date():
    data, _, _ = _breakout_panel()
    base = lab.simulate(data, mode="primary", cost_bps=10.0)
    first = base[base["active"] > 0].iloc[0]
    sig_date = first["sig"]
    changed = {}
    for symbol, frame in data.items():
        frame = frame.copy()
        frame.loc[frame.index > sig_date, ["open", "high", "low", "close"]] *= 7.0
        changed[symbol] = frame
    modified = lab.simulate(changed, mode="primary", cost_bps=10.0)
    row = modified[modified["sig"] == sig_date].iloc[0]
    for symbol in ("A", "B"):
        assert row[f"{symbol}_w"] == pytest.approx(first[f"{symbol}_w"])
    assert len(modified) == len(base)


def test_cost_multiplier_scales_turnover_and_reduces_net_return():
    data, _, _ = _breakout_panel()
    base = lab.simulate(data, mode="primary", cost_bps=10.0)
    doubled = lab.simulate(data, mode="primary", cost_bps=20.0)
    assert np.allclose(doubled["turnover"], 2.0 * base["turnover"])
    assert (doubled["net"] <= base["net"] + 1e-15).all()


def test_benchmark_is_equal_weight_fully_invested_and_aligned():
    data, _, _ = _breakout_panel()
    benchmark = lab.simulate(data, mode="benchmark", cost_bps=10.0)
    last = benchmark.iloc[-1]
    assert last["active"] == 2
    assert last["gross_w"] == pytest.approx(1.0)
    assert last["A_w"] == pytest.approx(0.5)
    assert last["B_w"] == pytest.approx(0.5)
    summary = lab.evaluate(
        data, label="synthetic", min_weeks=10,
        windows={"all": ("2020-01-01", "2022-01-01")})
    assert summary["benchmark_same_window"]["n"] == summary["metrics"]["n"]
    assert summary["all_gates_passed"] in {True, False}


def test_warmup_and_start_date_are_not_counted():
    data, dates, _ = _breakout_panel()
    weekly = lab.simulate(data, mode="primary", cost_bps=10.0,
                          start_date="2020-01-01")
    assert len(weekly) > 0
    assert weekly["sig"].min() >= dates[lab.WARMUP]
    assert (weekly["entry"] >= pd.Timestamp("2020-01-01")).all()
