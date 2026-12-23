"""Read-only structural diagnostics for the five-voice consensus.

This module does not predict returns and does not claim an edge. It describes
how the runner's own consensus math was assembled from the latest signals:
weight concentration, active quorum, opposing votes, flat-voice confidence
inclusion, and whether one voice alone could clear the threshold.

The live decision is still made by ``agents.quant.build_consensus``; every
counterfactual here calls that same function on a trimmed signal list so the
audit cannot drift into a second strategy implementation.
"""
from __future__ import annotations

import math
from typing import Any

from agents import quant


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: Any, digits: int = 4) -> float | None:
    number = _finite(value)
    return round(number, digits) if number is not None else None


def _direction_label(direction: int) -> str:
    return "LONG" if direction > 0 else "SHORT" if direction < 0 else "FLAT"


def diagnose_consensus(signals: list[Any], threshold: float) -> dict[str, Any]:
    """Describe the structure of one five-voice consensus snapshot.

    ``signals`` are ``core.models.Signal`` objects (or compatible objects with
    ``name``, ``direction``, ``weight`` and ``confidence`` attributes).
    ``threshold`` is the configured absolute strength threshold in ``(0, 1)``.
    """
    signal_list = list(signals or [])
    threshold_value = _finite(threshold)
    threshold_value = max(0.0, threshold_value if threshold_value is not None else 0.0)
    consensus = quant.build_consensus(signal_list, threshold_value)
    direction = int(consensus.direction)
    passed = direction != 0
    strength = _finite(consensus.strength) or 0.0
    blended_confidence = 0.0

    rows = []
    for signal in signal_list:
        weight = _finite(getattr(signal, "weight", None)) or 0.0
        confidence = _finite(getattr(signal, "confidence", None)) or 0.0
        sig_direction = int(getattr(signal, "direction", 0) or 0)
        rows.append({
            "name": str(getattr(signal, "name", "") or "voice"),
            "direction": sig_direction,
            "weight": weight,
            "confidence": confidence,
            "contribution": weight * confidence * sig_direction,
            "signal": signal,
        })

    total_weight = sum(row["weight"] for row in rows)
    if total_weight > 0:
        blended_confidence = max(0.0, min(1.0, sum(
            row["confidence"] * row["weight"] for row in rows
        ) / total_weight))
    active_rows = [row for row in rows if row["direction"] != 0]
    flat_rows = [row for row in rows if row["direction"] == 0]
    long_rows = [row for row in rows if row["direction"] > 0]
    short_rows = [row for row in rows if row["direction"] < 0]
    active_weight = sum(row["weight"] for row in active_rows)
    flat_weight = sum(row["weight"] for row in flat_rows)
    long_weight = sum(row["weight"] for row in long_rows)
    short_weight = sum(row["weight"] for row in short_rows)

    raw_strength = sum(row["contribution"] for row in rows)
    agree_rows = [row for row in rows if passed and row["direction"] == direction]
    oppose_rows = [row for row in rows if passed and row["direction"] == -direction]
    agree_weight = sum(row["weight"] for row in agree_rows)
    oppose_weight = sum(row["weight"] for row in oppose_rows)

    active_count = len(active_rows)
    flat_count = len(flat_rows)
    agree_count = len(agree_rows)
    oppose_count = len(oppose_rows)
    active_majority = bool(passed and agree_count > active_count / 2.0)
    opposition_present = bool(passed and oppose_count > 0)
    aligned_active = bool(passed and active_count > 0 and oppose_count == 0)

    active_confidence = None
    if active_weight > 0:
        active_confidence = sum(
            row["confidence"] * row["weight"] for row in active_rows
        ) / active_weight
    flat_confidence_contribution = (
        sum(row["confidence"] * row["weight"] for row in flat_rows) / total_weight
        if total_weight > 0 else 0.0
    )
    confidence_gap = (
        blended_confidence - active_confidence
        if active_confidence is not None else None
    )

    # A single voice clears when that voice, passed alone to the runner's own
    # consensus function, produces the same directional decision.
    clearer_voices: list[str] = []
    if passed:
        for row in agree_rows:
            alone = quant.build_consensus([row["signal"]], threshold_value)
            if int(alone.direction) == direction:
                clearer_voices.append(row["name"])
    single_voice_clears = bool(clearer_voices)

    leave_one_out_holds: bool | None = None
    critical_voices: list[str] = []
    if passed:
        leave_one_out_holds = True
        for index, row in enumerate(rows):
            trimmed = [other["signal"] for j, other in enumerate(rows) if j != index]
            counterfactual = quant.build_consensus(trimmed, threshold_value)
            if int(counterfactual.direction) != direction:
                leave_one_out_holds = False
                critical_voices.append(row["name"])

    if not passed:
        structure = "flat" if active_count == 0 else "below_threshold"
        severity = "none"
        label = "ALL VOICES FLAT" if active_count == 0 else "BELOW THRESHOLD"
    elif single_voice_clears:
        structure = "single_voice"
        severity = "high"
        label = "ONE VOICE CLEARS THRESHOLD"
    elif not active_majority:
        structure = "minority"
        severity = "high"
        label = "WEIGHTED MINORITY"
    elif oppose_count > 0:
        structure = "split"
        severity = "medium"
        label = "SPLIT ACTIVE VOTES"
    elif leave_one_out_holds is False:
        structure = "fragile"
        severity = "medium"
        label = "FRAGILE QUORUM"
    else:
        structure = "aligned"
        severity = "low"
        label = "ALIGNED ACTIVE VOTES"

    flags: list[str] = []
    if active_count == 0:
        flags.append("all_flat")
    if passed and single_voice_clears:
        flags.append("single_voice_clears_threshold")
    if passed and not active_majority:
        flags.append("direction_lacks_active_majority")
    if passed and opposition_present:
        flags.append("opposing_voices_active")
    if passed and leave_one_out_holds is False:
        flags.append("fragile_leave_one_out")
    if flat_count > 0:
        flags.append("blended_confidence_includes_flat_voices")
    if not passed and active_count > 0:
        flags.append("below_threshold")

    caveats: list[str] = []
    if single_voice_clears:
        caveats.append(
            "One voice alone clears the +/-"
            f"{threshold_value:.2f} threshold: {', '.join(clearer_voices)}."
        )
    if passed and not active_majority:
        caveats.append(
            "The weighted direction is not backed by a majority of active voices."
        )
    if passed and opposition_present:
        caveats.append(
            f"{oppose_count} active voice(s) point against the weighted direction."
        )
    if passed and leave_one_out_holds is False and critical_voices:
        caveats.append(
            "Removing any of these voices would drop or flip consensus: "
            f"{', '.join(critical_voices)}."
        )
    if flat_count > 0:
        caveats.append(
            "Blended confidence averages flat voices too and is not a win probability."
        )
    caveats.append(
        "Voices share the same bars and indicators, so they are not independent bets."
    )
    caveats.append(
        "Structural audit only: these descriptions are not evidence of an edge after costs."
    )

    active_share = (
        _round(agree_weight / active_weight) if active_weight > 0 else None
    )
    total_share = (
        _round(agree_weight / total_weight) if total_weight > 0 else None
    )

    return {
        "available": True,
        "structure": structure,
        "label": label,
        "severity": severity,
        "direction": direction,
        "direction_label": _direction_label(direction),
        "passed": passed,
        "threshold": _round(threshold_value, 4),
        "raw_strength": _round(raw_strength, 4),
        "strength": _round(strength, 4),
        "active_count": active_count,
        "flat_count": flat_count,
        "long_count": len(long_rows),
        "short_count": len(short_rows),
        "agree_count": agree_count,
        "oppose_count": oppose_count,
        "total_weight": _round(total_weight, 4),
        "active_weight": _round(active_weight, 4),
        "flat_weight": _round(flat_weight, 4),
        "long_weight": _round(long_weight, 4),
        "short_weight": _round(short_weight, 4),
        "agree_weight": _round(agree_weight, 4),
        "oppose_weight": _round(oppose_weight, 4),
        "agree_share_of_active_weight": active_share,
        "agree_share_of_total_weight": total_share,
        "active_share_of_total_weight": (
            _round(active_weight / total_weight) if total_weight > 0 else None
        ),
        "active_majority": active_majority,
        "opposition_present": opposition_present,
        "aligned_active": aligned_active,
        "single_voice_clears": single_voice_clears,
        "clearer_voices": clearer_voices,
        "leave_one_out_holds": leave_one_out_holds,
        "critical_voices": critical_voices,
        "blended_confidence": _round(blended_confidence, 4),
        "active_confidence": _round(active_confidence, 4),
        "confidence_gap": _round(confidence_gap, 4),
        "flat_confidence_contribution": _round(flat_confidence_contribution, 4),
        "confidence_is_probability": False,
        "independent_votes": False,
        "flags": flags,
        "caveats": caveats,
    }


__all__ = ["diagnose_consensus"]
