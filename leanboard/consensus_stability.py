"""Read-only persistence diagnostics for the five-voice consensus.

Persistence is descriptive: it reports how long the current consensus direction
has held and how often direction changed over recent closed bars.  It is not a
forecast, a win probability or evidence of an edge.  Every historical snapshot
is recomputed causally with the runner's own ``agents.quant`` agents on a slice
ending at that bar, so there is no look-ahead and no second strategy
implementation.
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any, Iterable

from agents import quant

DEFAULT_LOOKBACK_BARS = 24
DEFAULT_MAX_SCAN_BARS = 64


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: Any, digits: int = 2) -> float | None:
    number = _finite(value)
    return round(number, digits) if number is not None else None


def _normalize_direction(value: Any) -> int:
    number = _finite(value)
    if number is None or number == 0:
        return 0
    return 1 if number > 0 else -1


def _label(direction: int) -> str:
    return "LONG" if direction > 0 else "SHORT" if direction < 0 else "FLAT"


def summarize_direction_sequence(directions: Iterable[Any]) -> dict[str, Any]:
    """Summarize a sequence of consensus directions (LONG=1, FLAT=0, SHORT=-1)."""
    seq = [_normalize_direction(value) for value in directions]
    bars = len(seq)
    transitions = max(0, bars - 1)
    direction_flips = sum(
        1 for previous, current in zip(seq, seq[1:]) if previous != current
    )
    direct_reversals = sum(
        1 for previous, current in zip(seq, seq[1:])
        if previous != 0 and current != 0 and previous != current
    )
    pass_state_changes = sum(
        1 for previous, current in zip(seq, seq[1:])
        if (previous != 0) != (current != 0)
    )
    passed_bars = sum(1 for direction in seq if direction != 0)

    runs: list[tuple[int, int]] = []
    if seq:
        run_direction = seq[0]
        run_length = 1
        for direction in seq[1:]:
            if direction == run_direction:
                run_length += 1
            else:
                runs.append((run_direction, run_length))
                run_direction = direction
                run_length = 1
        runs.append((run_direction, run_length))

    passed_runs = [length for direction, length in runs if direction != 0]
    single_bar_runs = sum(1 for length in passed_runs if length == 1)
    current_direction = seq[-1] if seq else 0
    current_run_bars = 0
    for direction in reversed(seq):
        if direction != current_direction:
            break
        current_run_bars += 1

    by_direction: dict[str, float | None] = {}
    for label, direction in (("long", 1), ("short", -1), ("flat", 0)):
        lengths = [length for item_direction, length in runs
                   if item_direction == direction]
        by_direction[label] = (
            _round(sum(lengths) / len(lengths)) if lengths else None
        )

    return {
        "bars": bars,
        "transitions": transitions,
        "passed_bars": passed_bars,
        "passed_share_pct": (
            _round(passed_bars / bars * 100.0) if bars else None
        ),
        "direction_flips": direction_flips,
        "direction_flip_rate_pct": (
            _round(direction_flips / transitions * 100.0) if transitions else None
        ),
        "direct_long_short_reversals": direct_reversals,
        "pass_state_changes": pass_state_changes,
        "runs_total": len(runs),
        "passed_runs": len(passed_runs),
        "single_bar_passed_runs": single_bar_runs,
        "single_bar_passed_run_share_pct": (
            _round(single_bar_runs / len(passed_runs) * 100.0)
            if passed_runs else None
        ),
        "median_passed_run_bars": (
            _round(median(passed_runs)) if passed_runs else None
        ),
        "mean_passed_run_bars": (
            _round(sum(passed_runs) / len(passed_runs)) if passed_runs else None
        ),
        "max_passed_run_bars": max(passed_runs) if passed_runs else 0,
        "longest_direction_run_bars": (
            max((length for _, length in runs), default=0)
        ),
        "mean_run_bars_by_direction": by_direction,
        "current_direction": current_direction,
        "current_label": _label(current_direction),
        "current_run_bars": current_run_bars,
    }


def diagnose_persistence(
    frame: Any,
    agent_cfg: dict[str, Any],
    threshold: float,
    *,
    lookback: int = DEFAULT_LOOKBACK_BARS,
    max_scan: int = DEFAULT_MAX_SCAN_BARS,
) -> dict[str, Any]:
    """Recompute recent consensus directions causally and describe their churn.

    ``frame`` must be the already-enriched closed-bar frame (as produced by
    ``agents.quant.enrich``).  Only bars ending at or before each slice are
    visible to the agents at that bar.  The scan is capped at ``max_scan``
    closed bars so a live dashboard request stays cheap.
    """
    lookback = max(1, int(lookback))
    max_scan = max(lookback, int(max_scan))
    unavailable = {
        "available": False,
        "reason": None,
        "lookback_bars": lookback,
        "max_scan_bars": max_scan,
        "edge_evidence": False,
    }
    if frame is None or len(frame) < 2:
        unavailable["reason"] = "need at least two closed bars for persistence"
        return unavailable
    if not isinstance(agent_cfg, dict):
        unavailable["reason"] = "agent configuration unavailable"
        return unavailable
    threshold_value = _finite(threshold)
    if threshold_value is None or threshold_value < 0:
        unavailable["reason"] = "consensus threshold unavailable"
        return unavailable

    scan_start = max(0, len(frame) - max_scan)
    directions: list[int] = []
    for idx in range(scan_start, len(frame)):
        window = frame.iloc[: idx + 1]
        signals = [agent.analyze(window, agent_cfg) for agent in quant.AGENTS]
        consensus = quant.build_consensus(signals, threshold_value)
        directions.append(int(consensus.direction))

    recent = directions[-lookback:]
    transition_window = directions[-(lookback + 1):]
    summary = summarize_direction_sequence(transition_window)
    current_direction = directions[-1]
    current_run_bars = 0
    for direction in reversed(directions):
        if direction != current_direction:
            break
        current_run_bars += 1
    current_run_capped = bool(
        scan_start > 0 and current_run_bars == len(directions)
    )
    fresh_flip = bool(
        len(directions) >= 2 and directions[-1] != directions[-2]
    )
    pass_bars = sum(1 for direction in recent if direction != 0)
    pass_rate = (
        _round(pass_bars / len(recent) * 100.0) if recent else None
    )

    flags: list[str] = []
    if fresh_flip:
        flags.append("fresh_direction_flip")
    if current_direction != 0 and current_run_bars == 1:
        flags.append("first_bar_of_consensus_run")
    transitions = max(0, len(transition_window) - 1)
    if (
        transitions >= max(8, lookback // 2)
        and summary["direction_flips"] >= max(4, round(lookback * 0.25))
    ):
        flags.append("frequent_direction_flips")
    if pass_bars == 0:
        flags.append("no_consensus_in_lookback")
    if current_run_capped:
        flags.append("current_run_reached_scan_cap")

    return {
        "available": True,
        "reason": None,
        "lookback_bars": lookback,
        "max_scan_bars": max_scan,
        "scanned_bars": len(directions),
        "current_direction": current_direction,
        "current_label": _label(current_direction),
        "current_run_bars": current_run_bars,
        "current_run_capped": current_run_capped,
        "fresh_flip": fresh_flip,
        "direction_flips": summary["direction_flips"],
        "direction_flip_rate_pct": _round(
            summary["direction_flips"] / transitions * 100.0
        ) if transitions else None,
        "transitions": transitions,
        "direct_long_short_reversals": summary["direct_long_short_reversals"],
        "pass_state_changes": summary["pass_state_changes"],
        "passed_bars": pass_bars,
        "pass_rate_pct": pass_rate,
        "history": recent,
        "flags": flags,
        "edge_evidence": False,
        "caveat": (
            f"Recent-bar persistence only: describes the last {lookback} "
            "closed bars causally; it is not a forecast, win probability or "
            "edge evidence."
        ),
    }


__all__ = [
    "DEFAULT_LOOKBACK_BARS",
    "DEFAULT_MAX_SCAN_BARS",
    "diagnose_persistence",
    "summarize_direction_sequence",
]
