"""Structural audit of the five-voice consensus on a spent OHLC sample.

This script is deliberately not a P&L replay. It reports how often the
runner's own ``agents.quant`` consensus passes, how concentrated the yes vote
is, whether one voice alone clears the threshold, and how often the blended
confidence includes flat voices. It never reads ``trial1`` or any state cache:
the default input is the committed, already-spent XAUUSD M15 sample.

Usage:
    python scripts/voice_quality_audit.py
    python scripts/voice_quality_audit.py --json --out state/voice_quality_audit.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import quant  # noqa: E402
from leanboard.consensus_quality import diagnose_consensus  # noqa: E402
from leanboard.consensus_stability import summarize_direction_sequence  # noqa: E402
from leanboard.data import DEFAULT_AGENTS  # noqa: E402

DEFAULT_CSV = ROOT / "docs" / "reports" / "xauusd_m15_12000_2026-11-12.csv"
MIN_BARS = 240


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_frame(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    df = pd.read_csv(path)
    needed = {"time", "open", "high", "low", "close"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing columns: {sorted(missing)}")
    frame = df.copy()
    for col in ("open", "high", "low", "close"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["time"] = pd.to_datetime(
        pd.to_numeric(frame["time"], errors="coerce"), unit="s", utc=True)
    frame = frame.dropna(subset=["time", "open", "high", "low", "close"])
    frame = frame.drop_duplicates(subset=["time"]).set_index("time").sort_index()
    if frame.empty:
        raise ValueError("CSV has no usable OHLC rows")
    return frame


def config_for_audit(threshold: float | None = None) -> dict[str, Any]:
    conf = dict(DEFAULT_AGENTS)
    if threshold is not None:
        conf["consensus_threshold"] = float(threshold)
    return conf


def collect_records(
    frame: pd.DataFrame,
    conf: dict[str, Any],
    *,
    step: int = 8,
    min_bars: int = MIN_BARS,
) -> list[dict[str, Any]]:
    """Run the runner's agents causally on sampled bars of a spent sample."""
    if step < 1:
        raise ValueError("step must be at least 1")
    enriched = quant.enrich(frame, conf)
    if len(enriched) <= min_bars:
        raise ValueError(f"need more than {min_bars} bars for the audit")
    threshold = float(conf["consensus_threshold"])
    records: list[dict[str, Any]] = []
    for idx in range(min_bars, len(enriched), step):
        window = enriched.iloc[: idx + 1]
        signals = [agent.analyze(window, conf) for agent in quant.AGENTS]
        quality = diagnose_consensus(signals, threshold)
        records.append({
            "time": float(window.index[-1].timestamp()),
            "structure": quality["structure"],
            "passed": quality["passed"],
            "direction": quality["direction"],
            "strength": quality["strength"],
            "active_count": quality["active_count"],
            "flat_count": quality["flat_count"],
            "agree_count": quality["agree_count"],
            "oppose_count": quality["oppose_count"],
            "active_majority": quality["active_majority"],
            "opposition_present": quality["opposition_present"],
            "single_voice_clears": quality["single_voice_clears"],
            "clearer_voices": list(quality["clearer_voices"]),
            "leave_one_out_holds": quality["leave_one_out_holds"],
            "critical_voices": list(quality["critical_voices"]),
            "agree_share_of_active_weight": quality["agree_share_of_active_weight"],
            "blended_confidence": quality["blended_confidence"],
            "active_confidence": quality["active_confidence"],
            "confidence_gap": quality["confidence_gap"],
            "flat_confidence_contribution": quality["flat_confidence_contribution"],
            "flags": list(quality["flags"]),
        })
    return records


def collect_directions(
    frame: pd.DataFrame,
    conf: dict[str, Any],
    *,
    min_bars: int = MIN_BARS,
) -> list[int]:
    """Recompute every consecutive closed-bar consensus direction causally."""
    if min_bars < 1:
        raise ValueError("min_bars must be at least 1")
    enriched = quant.enrich(frame, conf)
    if len(enriched) <= min_bars:
        raise ValueError(f"need more than {min_bars} bars for the stability pass")
    threshold = float(conf["consensus_threshold"])
    directions: list[int] = []
    for idx in range(min_bars, len(enriched)):
        window = enriched.iloc[: idx + 1]
        signals = [agent.analyze(window, conf) for agent in quant.AGENTS]
        consensus = quant.build_consensus(signals, threshold)
        directions.append(int(consensus.direction))
    return directions


def _mean(values: list[float]) -> float | None:
    clean = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 4)


def _pct(part: int, whole: int) -> float | None:
    return round(part / whole * 100.0, 2) if whole else None


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    passed = [row for row in records if row["passed"]]
    passed_count = len(passed)
    structures = Counter(row["structure"] for row in records)
    clearer = Counter(
        voice for row in passed for voice in row["clearer_voices"]
    )
    critical = Counter(
        voice for row in passed for voice in row["critical_voices"]
    )
    single_voice = sum(1 for row in passed if row["single_voice_clears"])
    active_majority = sum(1 for row in passed if row["active_majority"])
    opposition = sum(1 for row in passed if row["opposition_present"])
    fragile = sum(1 for row in passed if row["leave_one_out_holds"] is False)
    aligned = sum(1 for row in passed if row["structure"] == "aligned")
    return {
        "sampled": total,
        "passed": passed_count,
        "below_threshold": sum(1 for row in records if row["structure"] == "below_threshold"),
        "all_flat": sum(1 for row in records if row["structure"] == "flat"),
        "structures": dict(sorted(structures.items())),
        "rates_pct": {
            "pass_rate": _pct(passed_count, total),
            "single_voice_clears_of_passed": _pct(single_voice, passed_count),
            "single_voice_clears_of_all_samples": _pct(single_voice, total),
            "active_majority_of_passed": _pct(active_majority, passed_count),
            "opposition_of_passed": _pct(opposition, passed_count),
            "fragile_leave_one_out_of_passed": _pct(fragile, passed_count),
            "aligned_of_passed": _pct(aligned, passed_count),
            "flat_voice_present_of_passed": _pct(
                sum(1 for row in passed if row["flat_count"] > 0), passed_count),
        },
        "averages": {
            "active_voices_all": _mean([row["active_count"] for row in records]),
            "flat_voices_all": _mean([row["flat_count"] for row in records]),
            "active_voices_passed": _mean([row["active_count"] for row in passed]),
            "flat_voices_passed": _mean([row["flat_count"] for row in passed]),
            "agree_share_active_weight_passed": _mean([
                row["agree_share_of_active_weight"] for row in passed
            ]),
            "blended_confidence_passed": _mean([
                row["blended_confidence"] for row in passed
            ]),
            "active_confidence_passed": _mean([
                row["active_confidence"] for row in passed
            ]),
            "confidence_gap_passed": _mean([
                row["confidence_gap"] for row in passed
            ]),
            "flat_confidence_contribution_passed": _mean([
                row["flat_confidence_contribution"] for row in passed
            ]),
        },
        "single_voice_clearer_counts": dict(sorted(clearer.items())),
        "critical_voice_counts": dict(sorted(critical.items())),
    }


def run_audit(
    csv_path: str | Path = DEFAULT_CSV,
    *,
    step: int = 8,
    threshold: float | None = None,
    min_bars: int = MIN_BARS,
    include_stability: bool = True,
) -> dict[str, Any]:
    path = Path(csv_path)
    frame = load_frame(path)
    conf = config_for_audit(threshold)
    records = collect_records(frame, conf, step=step, min_bars=min_bars)
    summary = summarize(records)
    if include_stability:
        directions = collect_directions(frame, conf, min_bars=min_bars)
        stability = {
            "available": True,
            "label": "consecutive_closed_bar_consensus_directions",
            "not_edge_evidence": True,
            "trial1_accessed": False,
            "bars_evaluated": len(directions),
            "first_bar_utc": frame.index[min_bars].isoformat(),
            "last_bar_utc": frame.index[-1].isoformat(),
            **summarize_direction_sequence(directions),
        }
    else:
        stability = {
            "available": False,
            "reason": "stability pass disabled",
            "not_edge_evidence": True,
            "trial1_accessed": False,
        }
    return {
        "label": "spent_xauusd_m15_voice_structure_audit",
        "not_edge_evidence": True,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": str(path),
        "source_sha256": file_sha256(path),
        "rule": {
            "agents": [agent.name for agent in quant.AGENTS],
            "threshold": float(conf["consensus_threshold"]),
            "weights": {
                "trend": conf["weight_trend"],
                "momentum": conf["weight_momentum"],
                "reversion": conf["weight_reversion"],
                "breakout": conf["weight_breakout"],
                "pullback": conf["weight_pullback"],
            },
            "sample_step_bars": step,
            "stability_step_bars": 1 if include_stability else None,
            "min_bars": min_bars,
            "entry_used": False,
            "pnl_used": False,
            "trial1_accessed": False,
        },
        "bars": int(len(frame)),
        "first_bar_utc": frame.index[0].isoformat(),
        "last_bar_utc": frame.index[-1].isoformat(),
        "first_sampled_utc": pd.Timestamp(records[0]["time"], unit="s", tz="UTC").isoformat() if records else None,
        "last_sampled_utc": pd.Timestamp(records[-1]["time"], unit="s", tz="UTC").isoformat() if records else None,
        "summary": summary,
        "stability": stability,
        "limitations": [
            "Measures signal assembly only; no trades, exits, costs or PnL are replayed.",
            "Spent sample, sampled every step bars: descriptive diagnostics, not out-of-sample evidence.",
            "Stability walks consecutive closed bars; churn is descriptive, not a trading simulation.",
            "Weights and threshold mirror the branch defaults; this is not a parameter search.",
            "trial1 is sealed and was never read.",
        ],
    }


def print_summary(payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    rates = summary["rates_pct"]
    averages = summary["averages"]
    print(f"{payload['label']} (structure only; not edge evidence)")
    print(f"  source={payload['source']} bars={payload['bars']} "
          f"sampled={summary['sampled']} step={payload['rule']['sample_step_bars']}")
    print(f"  threshold={payload['rule']['threshold']:.2f} "
          f"pass_rate={rates['pass_rate']}% structures={summary['structures']}")
    print(f"  passed={summary['passed']} "
          f"single_voice_clears={rates['single_voice_clears_of_passed']}% "
          f"active_majority={rates['active_majority_of_passed']}% "
          f"opposition={rates['opposition_of_passed']}% "
          f"fragile_loo={rates['fragile_leave_one_out_of_passed']}% "
          f"aligned={rates['aligned_of_passed']}%")
    print(f"  avg_active_voices_passed={averages['active_voices_passed']} "
          f"avg_flat_voices_passed={averages['flat_voices_passed']} "
          f"blended_conf={averages['blended_confidence_passed']} "
          f"active_conf={averages['active_confidence_passed']} "
          f"gap={averages['confidence_gap_passed']}")
    print(f"  single_voice_clearers={summary['single_voice_clearer_counts']}")
    stability = payload.get("stability") or {}
    if stability.get("available"):
        print(f"  stability(consecutive bars={stability['bars']}): "
              f"flips={stability['direction_flips']} "
              f"({stability['direction_flip_rate_pct']}%) "
              f"direct_reversals={stability['direct_long_short_reversals']} "
              f"pass_state_changes={stability['pass_state_changes']} "
              f"passed_runs={stability['passed_runs']} "
              f"single_bar_runs={stability['single_bar_passed_runs']} "
              f"median_run={stability['median_passed_run_bars']}")
    print("  limitation: no PnL/exit/cost replay; spent sample; no trial1 access.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Five-voice structural audit")
    parser.add_argument("--csv", default=str(DEFAULT_CSV),
                        help="spent OHLC CSV (never point at trial1)")
    parser.add_argument("--step", type=int, default=8,
                        help="sample every N bars after warm-up")
    parser.add_argument("--threshold", type=float, default=None,
                        help="override consensus threshold for a sensitivity check")
    parser.add_argument("--min-bars", type=int, default=MIN_BARS)
    parser.add_argument("--no-stability", action="store_true",
                        help="skip the consecutive-bar direction stability pass")
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = run_audit(
        args.csv, step=args.step, threshold=args.threshold,
        min_bars=args.min_bars, include_stability=not args.no_stability,
    )
    text = json.dumps(payload, indent=2, sort_keys=False, default=str)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}")
    if args.json and not args.out:
        print(text)
    elif not args.json:
        print_summary(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
