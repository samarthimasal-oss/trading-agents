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


def _fmt_p(value):
    if value is None:
        return "-"
    return "<0.0001" if value < 0.0001 else f"{value:.4f}"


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
    dfa = metrics.get("hurst_dfa") or {}
    ou = metrics.get("ou") or {}
    lb = metrics.get("ljung_box") or {}
    ac = metrics.get("autocorrelation") or {}
    vr_items = {item["q"]: item for item in metrics.get("variance_ratio", [])}
    vr = {q: item["ratio"] for q, item in vr_items.items()}
    bootstrap = metrics.get("bootstrap") or {}
    vr2_ci = (bootstrap.get("ci95") or {}).get("variance_ratio_q2")
    split = metrics.get("split_half") or {}
    same = split.get("same_side_of_null") or {}
    dynamics = metrics.get("volatility_dynamics") or {}
    arch = {item["lags"]: item for item in dynamics.get("arch_lm") or []}
    jarque_bera = metrics.get("jarque_bera") or {}
    tail = metrics.get("tail_risk") or {}
    scaling = metrics.get("volatility_scaling") or {}
    scaled_arch = {item["lags"]: item for item in scaling.get("arch_lm") or []}
    extreme = metrics.get("extreme_tail_risk") or {}

    def flag(value):
        return "?" if value is None else ("Y" if value else "N")

    split_flags = "/".join(flag(same.get(key)) for key in
                           ("hurst", "variance_ratio_q2", "autocorrelation_lag1"))
    return {
        "dataset": payload["dataset"],
        "source": payload["source"],
        "available": True,
        "observations": payload["observations"],
        "period": payload["period"],
        "hurst": hurst.get("value"),
        "hurst_dfa": dfa.get("value"),
        "vr2": vr.get(2),
        "vr2_p_robust": (vr_items.get(2) or {}).get("p_value_robust"),
        "vr2_ci95": vr2_ci,
        "split_same": split_flags if split else None,
        "vr4": vr.get(4),
        "autocorr_lag1": ac.get("lag1"),
        "autocorr_ci95": metrics.get("autocorrelation_ci95"),
        "ljung_box_p": lb.get("p_value"),
        "ou_half_life_bars": ou.get("half_life_bars"),
        "efficiency_ratio": metrics.get("efficiency_ratio"),
        "permutation_entropy": metrics.get("permutation_entropy"),
        "volatility_per_bar_pct": metrics.get("volatility_per_bar_pct"),
        "garman_klass_volatility_pct": metrics.get("garman_klass_volatility_pct"),
        "arch_lm_p5": (arch.get(5) or {}).get("p_value"),
        "arch_lm_p10": (arch.get(10) or {}).get("p_value"),
        "squared_autocorr_lag1": (dynamics.get("squared_autocorrelation") or {}).get("lag1"),
        "jarque_bera_p": jarque_bera.get("p_value"),
        "var_95_pct": tail.get("var_95_pct"),
        "expected_shortfall_95_pct": tail.get("expected_shortfall_95_pct"),
        "latest_ewma_volatility_pct": scaling.get("latest_ewma_volatility_pct"),
        "scaled_arch_lm_p5": (scaled_arch.get(5) or {}).get("p_value"),
        "scaled_squared_autocorr_lag1": scaling.get("squared_autocorrelation_lag1"),
        "scaled_excess_kurtosis": scaling.get("excess_kurtosis"),
        "loss_hill_tail_index": extreme.get("loss_hill_tail_index"),
        "gain_hill_tail_index": extreme.get("gain_hill_tail_index"),
        "evt_var_99_pct": extreme.get("evt_var_99_pct"),
        "evt_expected_shortfall_99_pct": extreme.get("evt_expected_shortfall_99_pct"),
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

    header = (f"{'dataset':<20} {'bars':>5} {'H':>6} {'DFA':>6} {'VR2':>6} "
              f"{'VR2 p_rob':>9} {'VR2 95% CI':>17} {'split':>7} "
              f"{'OU HL':>8} {'ER':>6} {'PE':>6} {'ARCHp5':>7} {'JBp':>7} "
              f"{'ES95%':>6} {'zARCHp5':>8} {'HillL':>6} {'EVT99%':>7} "
              f"{'structure':<12}")
    print(header)
    print("-" * len(header))
    for payload in payloads:
        item = row(payload)
        if not item["available"]:
            print(f"{item['dataset'] or '-':<20} unavailable: {item['reason']}")
            continue
        ci = item["vr2_ci95"]
        ci_text = "-" if not ci else f"[{_fmt(ci[0], 4)}, {_fmt(ci[1], 4)}]"
        print(f"{item['dataset']:<20} {item['observations']:>5} "
              f"{_fmt(item['hurst']):>6} {_fmt(item['hurst_dfa']):>6} "
              f"{_fmt(item['vr2']):>6} "
              f"{_fmt_p(item['vr2_p_robust']):>9} {ci_text:>17} "
              f"{item['split_same'] or '-':>7} "
              f"{_fmt(item['ou_half_life_bars'], 1):>8} "
              f"{_fmt(item['efficiency_ratio']):>6} "
              f"{_fmt(item['permutation_entropy']):>6} "
              f"{_fmt_p(item['arch_lm_p5']):>7} "
              f"{_fmt_p(item['jarque_bera_p']):>7} "
              f"{_fmt(item['expected_shortfall_95_pct']):>6} "
              f"{_fmt_p(item['scaled_arch_lm_p5']):>8} "
              f"{_fmt(item['loss_hill_tail_index']):>6} "
              f"{_fmt(item['evt_var_99_pct']):>7} "
              f"{item['structure']:<12}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
