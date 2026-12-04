"""Unit tests for the real-tick spread audit (no MetaTrader required)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.tick_spread_audit import (
    _chunks,
    aggregate_ticks,
    bar_server_epochs,
    merge_bar_stats,
    server_offset_seconds,
    spread_values,
)


def _ticks(rows) -> np.ndarray:
    return np.array(rows, dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8")])


def test_aggregate_ticks_computes_per_bar_spread_stats():
    ticks = _ticks([
        (0, 100.00, 100.10),      # 10 pts
        (30, 100.00, 100.20),     # 20 pts
        (60, 100.00, 100.15),     # 15 pts
        (900, 100.00, 100.05),    # 5 pts, next bar
    ])
    stats = aggregate_ticks(ticks, point=0.01).set_index("server_bar")

    assert stats.loc[0, "tick_count"] == 3
    assert stats.loc[0, "spread_median"] == pytest.approx(15.0)
    assert stats.loc[0, "spread_mean"] == pytest.approx(15.0)
    assert stats.loc[0, "spread_p90"] == pytest.approx(19.0)
    assert stats.loc[0, "spread_max"] == pytest.approx(20.0)
    assert stats.loc[0, "spread_tw"] == pytest.approx(15.0)
    assert stats.loc[0, "spread_first"] == pytest.approx(10.0)
    assert stats.loc[0, "spread_last"] == pytest.approx(15.0)
    assert stats.loc[900, "tick_count"] == 1
    assert stats.loc[900, "spread_median"] == pytest.approx(5.0)


def test_aggregate_ticks_ignores_crossed_and_zero_quotes():
    ticks = _ticks([
        (0, 0.0, 0.0),
        (1, 100.00, 99.99),
        (2, 100.00, 100.10),
    ])
    stats = aggregate_ticks(ticks, point=0.01)
    assert len(stats) == 1
    assert int(stats.iloc[0]["tick_count"]) == 1
    assert float(stats.iloc[0]["spread_median"]) == pytest.approx(10.0)


def test_aggregate_ticks_empty_input_returns_empty_frame():
    stats = aggregate_ticks(_ticks([]), point=0.01)
    assert stats.empty
    assert "spread_median" in stats.columns


def test_bar_server_epochs_honours_the_dst_boundary():
    bars = pd.DataFrame({"time": pd.to_datetime([
        "2026-09-28 07:00:00",   # EEST: server 10:00
        "2026-10-26 08:00:00",   # EET:  server 10:00
    ])})
    expected = [
        int(pd.Timestamp("2026-09-28 10:00:00").tz_localize("UTC").timestamp()),
        int(pd.Timestamp("2026-10-26 10:00:00").tz_localize("UTC").timestamp()),
    ]
    assert list(bar_server_epochs(bars)) == expected
    assert server_offset_seconds(pd.Timestamp("2026-09-28 07:00")) == 3 * 3600
    assert server_offset_seconds(pd.Timestamp("2026-10-26 08:00")) == 2 * 3600


def test_merge_bar_stats_maps_server_slot_to_utc_bar():
    bars = pd.DataFrame({
        "time": pd.to_datetime([
            "2026-09-28 07:00:00", "2026-09-28 07:15:00",
        ]),
        "spread": [9.0, 8.0],
    })
    server = int(bar_server_epochs(bars)[0])
    stats = pd.DataFrame([{
        "server_bar": server, "tick_count": 42,
        "spread_median": 12.0, "spread_mean": 12.0,
        "spread_p90": 18.0, "spread_p99": 25.0,
        "spread_max": 30.0, "spread_tw": 11.5,
    }])
    merged = merge_bar_stats(bars, stats)
    assert int(merged.loc[0, "tick_count"]) == 42
    assert float(merged.loc[0, "spread_median"]) == pytest.approx(12.0)
    assert int(merged.loc[1, "tick_count"]) == 0
    assert np.isnan(merged.loc[1, "spread_median"])


def test_chunks_never_split_a_bar_even_for_tiny_requests():
    start = pd.Timestamp("2026-09-28 00:00")
    chunks = _chunks(start, start + pd.Timedelta(hours=1), hours=0.1)
    assert len(chunks) == 4
    assert all((b - a) == pd.Timedelta(minutes=15) for a, b in chunks)


def test_spread_values_with_empty_stats_keeps_recorded_spread():
    bars = pd.DataFrame({
        "time": pd.to_datetime(["2026-09-28 07:00:00"]),
        "spread": [9.0],
    })
    empty = pd.DataFrame(columns=["server_bar", "spread_median"])
    assert list(spread_values(bars, empty, "spread_median", 10.0)) == [9.0]


def test_spread_values_replaces_covered_bars_and_applies_floor():
    bars = pd.DataFrame({
        "time": pd.to_datetime([
            "2026-09-28 07:00:00", "2026-09-28 07:15:00",
        ]),
        "spread": [5.0, 7.0],
    })
    server = int(bar_server_epochs(bars)[0])
    stats = pd.DataFrame([{
        "server_bar": server, "tick_count": 10,
        "spread_median": 12.0, "spread_mean": 12.0,
        "spread_p90": 25.0, "spread_p99": 30.0,
        "spread_max": 40.0, "spread_tw": 11.0,
    }])
    values = spread_values(bars, stats, "spread_median", floor_points=10.0)
    assert list(values) == [12.0, 10.0]
    assert list(spread_values(bars, stats, "recorded", floor_points=10.0)) == [5.0, 7.0]
