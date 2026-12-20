"""Read-only mathematical diagnostics over spent research caches.

Usage:
    python scripts/math_diagnostics.py                       # XAUUSD windows
    python scripts/math_diagnostics.py --all                 # every allow-listed cache
    python scripts/math_diagnostics.py --dataset xauusd_h1_year --json

The service only reads allow-listed spent caches in ``state/``; it never reads
the pending ``trial1`` cache, replays trades or treats the output as edge
evidence.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.services.math_service import (  # noqa: E402
    DATASETS_BY_KEY,
    DEFAULT_DATASET,
    MathDiagnosticsService,
)


def _fmt(value, digits=3):
    if value is None:
        return "-"
    return f"{value:.{digits}f}"


def primary_datasets() -> list[str]:
    return [key for key in DATASETS_BY_KEY
            if key.startswith("xauusd_")]


def row(payload: dict) -> dict:
    if not payload.get("available"):
        return {
            "dataset": payload.get("dataset"),
            "source": payload.get("source"),
            "available": False,
            "reason": payload.get("reason"),
        }
    metrics = payload["metrics"]
    hurst = metrics.get("hurst") or {}
    ou = metrics.get("ou") or {}
    lb = metrics.get("ljung_box") or {}
    ac = metrics.get("autocorrelation") or {}
    vr = {item["q"]: item["ratio"] for item in metrics.get("variance_ratio", [])}
    return {
        "dataset": payload["dataset"],
        "source": payload["source"],
        "available": True,
        "observations": payload["observations"],
        "period": payload["period"],
        "hurst": hurst.get("value"),
        "vr2": vr.get(2),
        "vr4": vr.get(4),
        "autocorr_lag1": ac.get("lag1"),
        "autocorr_ci95": metrics.get("autocorrelation_ci95"),
        "ljung_box_p": lb.get("p_value"),
        "ou_half_life_bars": ou.get("half_life_bars"),
        "efficiency_ratio": metrics.get("efficiency_ratio"),
        "permutation_entropy": metrics.get("permutation_entropy"),
        "volatility_per_bar_pct": metrics.get("volatility_per_bar_pct"),
        "structure": payload["structure"]["code"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=None,
                        help=f"allow-listed spent cache key (default: {DEFAULT_DATASET})")
    parser.add_argument("--all", action="store_true",
                        help="run every allow-listed spent cache")
    parser.add_argument("--json", action="store_true",
                        help="print the full JSON payload")
    args = parser.parse_args(argv)

    service = MathDiagnosticsService(ROOT)
    if args.dataset:
        keys = [args.dataset]
    elif args.all:
        keys = list(DATASETS_BY_KEY)
    else:
        keys = primary_datasets()

    payloads = [service.diagnostics(key) for key in keys]
    if args.json:
        print(json.dumps(payloads[0] if len(payloads) == 1 else payloads,
                         indent=2, sort_keys=True))
        return 0

    header = (f"{'dataset':<20} {'bars':>5} {'H':>6} {'VR2':>6} "
              f"{'AC1':>7} {'LB p':>7} {'OU HL':>8} {'ER':>6} "
              f"{'PE':>6} {'structure':<14}")
    print(header)
    print("-" * len(header))
    for payload in payloads:
        item = row(payload)
        if not item["available"]:
            print(f"{item['dataset'] or '-':<20} unavailable: {item['reason']}")
            continue
        print(f"{item['dataset']:<20} {item['observations']:>5} "
              f"{_fmt(item['hurst']):>6} {_fmt(item['vr2']):>6} "
              f"{_fmt(item['autocorr_lag1'], 4):>7} "
              f"{_fmt(item['ljung_box_p'], 4):>7} "
              f"{_fmt(item['ou_half_life_bars'], 1):>8} "
              f"{_fmt(item['efficiency_ratio']):>6} "
              f"{_fmt(item['permutation_entropy']):>6} "
              f"{item['structure']:<14}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
