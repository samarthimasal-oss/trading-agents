"""Tests for the read-only consensus persistence diagnostics."""
from __future__ import annotations

import pandas as pd
import pytest

from agents import quant
from leanboard.consensus_stability import (
    diagnose_persistence,
    summarize_direction_sequence,
)
from leanboard.data import DEFAULT_AGENTS


def _enriched_frame(count: int = 320, *, slope: float = 0.5) -> pd.DataFrame:
    rows = []
    price = 3500.0
    for index in range(count):
        open_ = price
        close = price + slope
        rows.append({
            "time": pd.Timestamp(1_790_000_000 + index * 900, unit="s", tz="UTC"),
            "open": open_,
            "high": max(open_, close) + 0.25,
            "low": min(open_, close) - 0.25,
            "close": close,
            "tick_volume": 1000.0 + index,
        })
        price = close
    frame = pd.DataFrame(rows).set_index("time")
    return quant.enrich(frame, dict(DEFAULT_AGENTS))


def test_summarize_direction_sequence_tracks_runs_and_flips():
    summary = summarize_direction_sequence([1, 1, 1, 0, -1, -1, 1])
    assert summary["bars"] == 7
    assert summary["transitions"] == 6
    assert summary["passed_bars"] == 6
    assert summary["passed_share_pct"] == pytest.approx(85.71)
    assert summary["direction_flips"] == 3
    assert summary["direction_flip_rate_pct"] == pytest.approx(50.0)
    assert summary["direct_long_short_reversals"] == 1
    assert summary["pass_state_changes"] == 2
    assert summary["runs_total"] == 4
    assert summary["passed_runs"] == 3
    assert summary["single_bar_passed_runs"] == 1
    assert summary["single_bar_passed_run_share_pct"] == pytest.approx(33.33)
    assert summary["median_passed_run_bars"] == 2.0
    assert summary["mean_passed_run_bars"] == 2.0
    assert summary["max_passed_run_bars"] == 3
    assert summary["longest_direction_run_bars"] == 3
    assert summary["mean_run_bars_by_direction"] == {
        "long": 2.0, "short": 2.0, "flat": 1.0,
    }
    assert summary["current_direction"] == 1
    assert summary["current_label"] == "LONG"
    assert summary["current_run_bars"] == 1


def test_summarize_direction_sequence_handles_empty_input():
    summary = summarize_direction_sequence([])
    assert summary["bars"] == 0
    assert summary["direction_flips"] == 0
    assert summary["direction_flip_rate_pct"] is None
    assert summary["median_passed_run_bars"] is None
    assert summary["current_direction"] == 0
    assert summary["current_label"] == "FLAT"


def test_diagnose_persistence_is_causal_and_matches_latest_consensus():
    frame = _enriched_frame()
    conf = dict(DEFAULT_AGENTS)
    threshold = float(conf["consensus_threshold"])
    persistence = diagnose_persistence(
        frame, conf, threshold, lookback=8, max_scan=16,
    )
    assert persistence["available"] is True
    assert persistence["edge_evidence"] is False
    assert persistence["scanned_bars"] == 16
    assert len(persistence["history"]) == 8
    expected_signals = [agent.analyze(frame, conf) for agent in quant.AGENTS]
    expected = quant.build_consensus(expected_signals, threshold)
    assert persistence["current_direction"] == int(expected.direction)
    assert persistence["history"][-1] == int(expected.direction)
    assert persistence["current_run_bars"] >= 1
    assert persistence["current_run_capped"] is True
    assert "current_run_reached_scan_cap" in persistence["flags"]
    assert "not a forecast" in persistence["caveat"]


def test_diagnose_persistence_reports_no_consensus_in_window():
    frame = _enriched_frame()
    conf = {**DEFAULT_AGENTS, "consensus_threshold": 1.0}
    persistence = diagnose_persistence(
        frame, conf, 1.0, lookback=12, max_scan=24,
    )
    assert persistence["available"] is True
    assert persistence["current_direction"] == 0
    assert persistence["pass_rate_pct"] == 0.0
    assert persistence["passed_bars"] == 0
    assert "no_consensus_in_lookback" in persistence["flags"]
    assert all(value == 0 for value in persistence["history"])


def test_diagnose_persistence_fails_honestly_when_unavailable():
    short = diagnose_persistence(pd.DataFrame(), dict(DEFAULT_AGENTS), 0.3)
    assert short["available"] is False
    assert "closed bars" in short["reason"]
    bad_conf = diagnose_persistence(_enriched_frame(), None, 0.3)
    assert bad_conf["available"] is False
    bad_threshold = diagnose_persistence(
        _enriched_frame(), dict(DEFAULT_AGENTS), float("nan"),
    )
    assert bad_threshold["available"] is False
