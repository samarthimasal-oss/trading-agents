"""Pre-registered session/regime edge scan with a Reality Check correction.

This is a research-only screen.  It replays the live quant baseline on the
train+validation bars of the tuning split (the existing holdout is excluded),
buckets every trade by the UTC session and ATR-volatility regime at its
decision bar, and asks whether any pre-registered ``session x regime`` cell has
a positive per-trade net R that survives White's Reality Check across the whole
family.

The family, minimum sample, bootstrap settings, seed and gates below were fixed
before the scan was run.  Changing any of them is a new trial, not an edit of
this one.  A cell that survives is a **candidate for a new untouched-period
test**, never a promotion: the live strategy and config are unchanged.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import asdict
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from market.features import session_label                        # noqa: E402
from research import backtest as bt                              # noqa: E402
from research import manifest as repro                           # noqa: E402
from research import trials as trial_registry                    # noqa: E402
from research import tune                                        # noqa: E402
from research import validation                                  # noqa: E402
from research.measure_upgrade import floor_for                   # noqa: E402

ROOT = bt.ROOT
STATE = bt.STATE

FAMILY = "session_regime_edge"
HYPOTHESIS = (
    "Across the four live symbols, pooled net R expectancy differs by UTC "
    "session and ATR-volatility regime, and at least one pre-registered cell "
    "has positive expectancy after costs that survives a White Reality Check "
    "across the full family."
)

# Fixed before the first run.  Keep these ordered: the report and the registry
# depend on them, and changing one is a new trial.
SESSIONS = ("asia", "london", "overlap", "newyork", "off")
REGIME_BUCKETS = (
    ("low_vol", -math.inf, 0.85),
    ("normal_vol", 0.85, 1.15),
    ("high_vol", 1.15, math.inf),
)
MIN_CELL_TRADES = 100
MIN_FAMILY_TRADES = 200
RC_ALPHA = 0.05
N_BOOTSTRAP = 2000
BLOCK_SIZE = 10
SEED = 42

CELL_KEYS = tuple((session, regime[0]) for session in SESSIONS
                  for regime in REGIME_BUCKETS)


# --------------------------------------------------------------- labels
def regime_bucket(ratio) -> str:
    """ATR / rolling-median bucket, using only buckets fixed above."""
    try:
        value = float(ratio)
    except (TypeError, ValueError):
        return "unknown"
    if not math.isfinite(value):
        return "unknown"
    for name, low, high in REGIME_BUCKETS:
        if low <= value < high:
            return name
    return "unknown"


def bar_hours(frame: pd.DataFrame) -> np.ndarray:
    """UTC hour of every bar, parsed once for the whole scan."""
    if "time" not in frame.columns or len(frame) == 0:
        return np.zeros(len(frame), dtype=int)
    stamps = pd.to_datetime(frame["time"], utc=True)
    return stamps.dt.hour.to_numpy(dtype=int)


def annotate_trades(trades: Sequence[dict], frame: pd.DataFrame, *,
                    symbol: str) -> list[dict]:
    """Attach symbol, session, regime and cell to each replay trade.

    Session and regime are read at the **decision bar** (``entry_bar - 1``),
    which is when the live gate and the consensus saw the market.  The fill
    happens on the next open.
    """
    hours = bar_hours(frame)
    atrs = (frame["atr"].to_numpy(dtype=float)
            if "atr" in frame.columns else None)
    out: list[dict] = []
    for trade in trades or []:
        row = dict(trade)
        entry_bar = int(row.get("entry_bar") or 0)
        index = min(max(0, entry_bar - 1), max(0, len(frame) - 1))
        session = session_label(int(hours[index])) if len(hours) else "off"
        ratio = (bt.median_atr_ratio(atrs, index)
                 if atrs is not None and len(atrs) else None)
        row.update({
            "symbol": str(symbol).upper(),
            "session": session,
            "regime": regime_bucket(ratio),
            "atr_ratio": (round(float(ratio), 4)
                          if ratio is not None and math.isfinite(float(ratio))
                          else None),
            "cell": f"{session}|{regime_bucket(ratio)}",
        })
        out.append(row)
    return out


# --------------------------------------------------------------- metrics
def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _mean(values) -> float | None:
    clean = [float(value) for value in values if _finite(value)]
    return sum(clean) / len(clean) if clean else None


def _side_block(trades: Sequence[dict], side: int) -> dict:
    rows = [trade for trade in trades
            if int(trade.get("side") or 0) == side]
    rs = [float(t["r_multiple"]) for t in rows
          if _finite(t.get("r_multiple"))]
    wins = [value for value in rs if value > 0]
    pnl = sum(float(t.get("pnl") or 0.0) for t in rows
              if _finite(t.get("pnl")))
    return {
        "trades": len(rows),
        "wins": len(wins),
        "win_rate_pct": round(len(wins) / len(rs) * 100.0, 1) if rs else 0.0,
        "avg_r": round(_mean(rs), 4) if rs else None,
        "pnl": round(pnl, 2),
    }


def cell_metrics(trades: Sequence[dict]) -> dict:
    """Net-R summary of one cell.  R is already net of costs."""
    rows = list(trades or [])
    rs = [float(t["r_multiple"]) for t in rows
          if _finite(t.get("r_multiple"))]
    pnls = [float(t.get("pnl")) for t in rows if _finite(t.get("pnl"))]
    wins = [value for value in rs if value > 0]
    losses = [value for value in rs if value <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    sd = float(np.std(rs, ddof=1)) if len(rs) > 1 else None
    low, high = validation.wilson_interval(len(wins), len(rs))
    mean_r = sum(rs) / len(rs) if rs else None
    return {
        "trades": len(rows),
        "r_trades": len(rs),
        "wins": len(wins),
        "win_rate_pct": round(len(wins) / len(rs) * 100.0, 1) if rs else 0.0,
        "wilson_win_rate": [
            round(low, 4) if low is not None else None,
            round(high, 4) if high is not None else None,
        ],
        "pnl": round(sum(pnls), 2) if pnls else 0.0,
        "avg_r": round(mean_r, 4) if mean_r is not None else None,
        "sd_r": round(sd, 4) if sd is not None else None,
        "sharpe": (round(mean_r / sd, 4)
                   if mean_r is not None and sd and sd > 0 else None),
        "profit_factor_r": (round(gross_win / gross_loss, 2)
                            if gross_loss > 0
                            else (99.0 if gross_win > 0 else 0.0)),
        "avg_win_r": round(_mean(wins), 4) if wins else None,
        "avg_loss_r": round(_mean(losses), 4) if losses else None,
        "long": _side_block(rows, 1),
        "short": _side_block(rows, -1),
    }


def nominal_p(values) -> float | None:
    """One-sided normal p for mean > 0 (not multiple-testing adjusted)."""
    moments = validation.return_moments(values)
    n = int(moments.get("n") or 0)
    mean, sd = moments.get("mean"), moments.get("sd")
    if (n < 3 or mean is None or sd is None or sd <= 0
            or moments.get("sharpe") is None):
        return None
    z = float(mean) / (float(sd) / math.sqrt(n))
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _group(trades: Sequence[dict], key: Callable[[dict], str]) -> dict:
    groups: dict[str, list[dict]] = {}
    for trade in trades:
        groups.setdefault(str(key(trade)), []).append(trade)
    return groups


# ------------------------------------------------------------- reality check
def _exit_sort_key(trade: dict) -> tuple:
    return (str(trade.get("exit_time") or ""),
            str(trade.get("symbol") or ""),
            int(trade.get("exit_bar") or 0))


def reality_matrix(trades: Sequence[dict], keys: Sequence[tuple]) -> tuple:
    """Rows=cells, columns=trades in exit order; NaN outside the cell.

    Each tested trade belongs to exactly one pre-registered cell, so every
    column has one finite value.  The common timeline lets White's Reality
    Check compare every cell's per-trade mean on the same block bootstrap.
    """
    keys = [(str(session), str(regime)) for session, regime in keys]
    index = {key: position for position, key in enumerate(keys)}
    usable = [trade for trade in trades
              if (str(trade.get("session")), str(trade.get("regime"))) in index
              and _finite(trade.get("r_multiple"))]
    usable.sort(key=_exit_sort_key)
    matrix = np.full((len(keys), len(usable)), np.nan, dtype=float)
    for column, trade in enumerate(usable):
        position = index[(str(trade["session"]), str(trade["regime"]))]
        matrix[position, column] = float(trade["r_multiple"])
    return matrix, usable


# --------------------------------------------------------------- analysis
def analyze(
    trades: Sequence[dict],
    *,
    min_trades: int = MIN_CELL_TRADES,
    min_family_trades: int = MIN_FAMILY_TRADES,
    n_bootstrap: int = N_BOOTSTRAP,
    block_size: int = BLOCK_SIZE,
    seed: int = SEED,
    alpha: float = RC_ALPHA,
) -> dict:
    """Bucket trades and run the pre-registered family test."""
    keyed: list[dict] = []
    unknown = 0
    for trade in trades or []:
        key = (str(trade.get("session")), str(trade.get("regime")))
        if key in CELL_KEYS:
            keyed.append(trade)
        else:
            unknown += 1

    grouped: dict[tuple, list[dict]] = {}
    for trade in keyed:
        grouped.setdefault((str(trade["session"]), str(trade["regime"])),
                           []).append(trade)

    cells: list[dict] = []
    for session, regime in CELL_KEYS:
        rows = grouped.get((session, regime), [])
        if not rows:
            continue
        summary = cell_metrics(rows)
        summary.update({
            "session": session,
            "regime": regime,
            "cell": f"{session}|{regime}",
            "eligible": summary["r_trades"] >= int(min_trades),
        })
        cells.append(summary)

    marginals = {
        "session": {name: cell_metrics(rows)
                    for name, rows in _group(keyed, lambda t: t["session"]).items()},
        "regime": {name: cell_metrics(rows)
                   for name, rows in _group(keyed, lambda t: t["regime"]).items()},
        "symbol": {name: cell_metrics(rows)
                   for name, rows in _group(keyed, lambda t: t["symbol"]).items()},
    }

    eligible = [cell for cell in cells if cell["eligible"]]
    family_r_trades = sum(cell["r_trades"] for cell in eligible)
    base = {
        "cells": cells,
        "marginals": marginals,
        "eligible_cells": [cell["cell"] for cell in eligible],
        "excluded_unknown": unknown,
        "family": {
            "evaluable": False,
            "cells_tested": len(eligible),
            "r_trades": family_r_trades,
            "min_trades_per_cell": int(min_trades),
            "min_family_trades": int(min_family_trades),
            "alpha": float(alpha),
            "candidate": False,
            "gates": [],
            "reality_check": None,
            "best_cell": None,
            "deflated_sharpe": None,
        },
        "verdict": "",
    }
    if len(eligible) < 2 or family_r_trades < int(min_family_trades):
        base["verdict"] = (
            "INCONCLUSIVE — fewer than two eligible cells or fewer than "
            f"{int(min_family_trades)} family observations")
        base["family"]["reason"] = base["verdict"]
        return base

    keys = [(cell["session"], cell["regime"]) for cell in eligible]
    matrix, usable = reality_matrix(keyed, keys)
    rc = validation.reality_check(
        matrix, block_size=int(block_size), n_bootstrap=int(n_bootstrap),
        seed=int(seed))
    best_index = rc.get("best_model")
    best = eligible[int(best_index)] if best_index is not None else max(
        eligible, key=lambda cell: float(cell["avg_r"] or 0.0))

    for cell in eligible:
        values = [float(t["r_multiple"]) for t in grouped[
            (cell["session"], cell["regime"])] if _finite(t.get("r_multiple"))]
        cell["mean_interval"] = validation.bootstrap_mean_interval(
            values, n_bootstrap=min(1000, int(n_bootstrap)),
            confidence=0.95, block_size=int(block_size), seed=int(seed))
        p_value = nominal_p(values) if values else None
        cell["nominal_p"] = round(p_value, 6) if p_value is not None else None
        cell["bonferroni_p"] = (
            min(1.0, cell["nominal_p"] * len(eligible))
            if cell["nominal_p"] is not None else None)
        cell["cell_key"] = cell["cell"]

    trial_sharpes = [cell["sharpe"] for cell in eligible
                     if cell.get("sharpe") is not None]
    best_values = [float(t["r_multiple"]) for t in grouped[
        (best["session"], best["regime"])] if _finite(t.get("r_multiple"))]
    dsr = validation.deflated_sharpe_ratio(
        best_values, n_trials=len(eligible), trial_sharpes=trial_sharpes)

    interval = best.get("mean_interval") or {}
    gates = [
        {"name": "cell_min_trades",
         "passed": best["r_trades"] >= int(min_trades),
         "detail": f"{best['r_trades']} net-R trades >= {int(min_trades)}"},
        {"name": "positive_expectancy",
         "passed": (best.get("avg_r") or 0.0) > 0.0,
         "detail": f"mean {best.get('avg_r')}R > 0"},
        {"name": "interval_excludes_zero",
         "passed": (interval.get("low") or -1.0) > 0.0,
         "detail": f"95% bootstrap low {interval.get('low')} > 0"},
        {"name": "reality_check",
         "passed": rc.get("p_value") is not None
                   and float(rc["p_value"]) <= float(alpha),
         "detail": f"RC p={rc.get('p_value')} <= {float(alpha)}"},
    ]
    candidate = all(gate["passed"] for gate in gates)
    base["family"].update({
        "evaluable": True,
        "reality_check": rc,
        "best_cell": best,
        "deflated_sharpe": dsr,
        "gates": gates,
        "candidate": bool(candidate),
        "trades_used": len(usable),
        "parameters": {
            "n_bootstrap": int(n_bootstrap),
            "block_size": int(block_size),
            "seed": int(seed),
        },
    })
    base["verdict"] = (
        "CANDIDATE — confirm on a new untouched period before any live change"
        if candidate else "NO EDGE SURVIVES MULTIPLE TESTING")
    return base


# --------------------------------------------------------------- execution
def scan_window(n_bars: int) -> tuple:
    """The tuning split's train+validation window; holdout excluded."""
    split = tune.build_study_split(int(n_bars))
    return split.train_start, split.holdout_start, split


def _period(coverage: Mapping[str, dict]) -> list[str]:
    firsts = [str(row.get("first")) for row in coverage.values()
              if row.get("first")]
    lasts = [str(row.get("last")) for row in coverage.values()
             if row.get("last")]
    return [min(firsts), max(lasts)] if firsts and lasts else ["", ""]


def collect_trades(
    caches: Mapping[str, dict],
    cfg: dict,
    symbols: Sequence[str],
    timeframe: str,
    *,
    start: int,
    end: int,
    costs: dict,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Replay the live quant baseline and annotate its trades."""
    agents = cfg.get("agents") or {}
    risk = cfg.get("risk") or {}
    weights = dict(tune.live_weights(cfg))
    threshold = float(agents.get("consensus_threshold", 0.3))
    dead_market = float(risk.get("dead_market_atr_ratio", 0.62))
    all_trades: list[dict] = []
    coverage: dict[str, dict] = {}
    for symbol in symbols:
        cache = caches[symbol]
        frame = cache["df"]
        stop = min(int(end), len(frame))
        if stop <= int(start) + 1:
            coverage[symbol] = {"bars": 0, "trades": 0, "pnl": 0.0,
                                "error": "window too short"}
            continue
        result = replay_fn(
            frame, settings_fn(symbol), cfg, cache["votes"], cache["confs"],
            list(cache["agents"]), weights, threshold,
            dead_market_ratio=dead_market,
            start=int(start), end=stop, symbol=symbol, timeframe=timeframe,
            commission_per_lot=float(
                costs.get("commission_per_lot_round_turn") or 0.0),
            slippage_points=float(costs.get("slippage_points") or 0.0),
            spread_floor_points=floor_for(costs, symbol),
            start_equity=float(costs.get("start_equity") or bt.DEFAULT_EQUITY),
        )
        annotated = annotate_trades(result.get("trades") or [], frame,
                                    symbol=symbol)
        all_trades.extend(annotated)
        coverage[symbol] = {
            "bars": stop - int(start),
            "trades": len(annotated),
            "pnl": round(sum(float(t.get("pnl") or 0.0)
                             for t in annotated), 2),
            "first": str(frame["time"].iloc[int(start)]),
            "last": str(frame["time"].iloc[stop - 1]),
            "start_index": int(start),
            "end_index": stop,
        }
    return {"trades": all_trades, "coverage": coverage}


def run_scan(
    caches: Mapping[str, dict],
    cfg: dict,
    *,
    symbols: Sequence[str] | None = None,
    timeframe: str = "M15",
    costs: dict | None = None,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Run the whole pre-registered scan and return a dashboard-ready report."""
    symbols = [str(symbol).upper() for symbol in (symbols or sorted(caches))]
    n_bars = min(len(cache["df"]) for cache in caches.values())
    start, end, split = scan_window(n_bars)
    costs = costs or tune.resolve_costs(cfg)
    collected = collect_trades(
        caches, cfg, symbols, timeframe, start=start, end=end, costs=costs,
        replay_fn=replay_fn, settings_fn=settings_fn)
    analysis = analyze(collected["trades"])
    data = {
        symbol: repro.data_summary(
            caches[symbol]["df"],
            source_path=bt.bars_path(symbol, timeframe), root=ROOT)
        for symbol in symbols
    }
    inputs = {
        "symbol_settings": repro.file_summary(
            os.path.join(STATE, "bt_settings.json"), root=ROOT),
        **{f"{symbol}_signal_cache": repro.file_summary(
            bt.signals_path(symbol, timeframe), root=ROOT)
            for symbol in symbols},
    }
    manifest = repro.build_manifest(
        timeframe=timeframe, symbols=symbols, data=data, config=cfg, root=ROOT,
        costs=costs, split=asdict(split),
        parameters={
            "scan_start_index": int(start),
            "scan_end_index": int(end),
            "holdout_excluded": True,
            "quant_only": True,
            "family": FAMILY,
            "min_trades_per_cell": MIN_CELL_TRADES,
            "min_family_trades": MIN_FAMILY_TRADES,
            "rc_alpha": RC_ALPHA,
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
        },
        inputs=inputs)
    report = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "family": FAMILY,
        "hypothesis": HYPOTHESIS,
        "preregistration": {
            "family": FAMILY,
            "hypothesis": HYPOTHESIS,
            "sessions": list(SESSIONS),
            "regimes": [
                {"name": name,
                 "lower": None if low == -math.inf else low,
                 "upper": None if high == math.inf else high}
                for name, low, high in REGIME_BUCKETS],
            "cells": len(CELL_KEYS),
            "min_trades_per_cell": MIN_CELL_TRADES,
            "min_family_trades": MIN_FAMILY_TRADES,
            "alpha": RC_ALPHA,
            "correction": "White Reality Check, circular block bootstrap",
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
            "return_metric": ("net r_multiple after commission, slippage and "
                              "spread"),
            "window": ("train+validation of the tuning split; the existing "
                       "holdout is excluded"),
            "unit": "session x regime, pooled across symbols",
            "decision_rule": (
                "candidate only if the best eligible cell has >=100 net-R "
                "trades, positive mean R, a bootstrap interval above zero and "
                "Reality Check p <= 0.05"),
        },
        "timeframe": str(timeframe).upper(),
        "symbols": symbols,
        "scan_window": {
            "start_index": int(start),
            "end_index": int(end),
            "holdout_start_index": int(split.holdout_start),
            "bars": int(end - start),
            "holdout_excluded": True,
        },
        "period": _period(collected["coverage"]),
        "split": asdict(split),
        "costs": costs,
        "coverage": collected["coverage"],
        **analysis,
        "manifest": manifest,
    }
    return report


# ------------------------------------------------------------------- trial
def _decision(report: dict) -> str:
    family = report.get("family") or {}
    if not family.get("evaluable"):
        return "inconclusive"
    return "pass" if family.get("candidate") else "fail"


def trial_from_scan_report(report: dict, *, created_at: str | None = None) -> dict:
    """Build a schema-valid registry trial from an edge-scan report."""
    manifest = dict(report.get("manifest") or {})
    data = dict(manifest.get("data") or {})
    symbols = [str(symbol).upper()
               for symbol in (report.get("symbols") or data)]
    data_fingerprint = repro.sha256_value({
        symbol: (data.get(symbol) or {}).get("sha256") for symbol in symbols})
    code_digest = str((manifest.get("code") or {}).get("source_sha256") or "")
    family = report.get("family") or {}
    best = dict(family.get("best_cell") or {})
    rc = dict(family.get("reality_check") or {})
    coverage = report.get("coverage") or {}
    created = str(created_at or time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime()))
    run_digest = repro.sha256_value({
        "data": data_fingerprint,
        "code": code_digest,
        "generated": report.get("generated"),
        "best": best.get("cell"),
        "rc_p": rc.get("p_value"),
        "costs": report.get("costs"),
    })[:8]
    trial_id = (f"{trial_registry.make_trial_id(hypothesis=HYPOTHESIS, family=FAMILY, created_at=created)}"
                f"-{run_digest}")
    metrics = {
        "trades": int(sum(int(row.get("trades") or 0)
                          for row in coverage.values())),
        "cells_tested": int(family.get("cells_tested") or 0),
        "family_r_trades": int(family.get("r_trades") or 0),
        "best_cell": best.get("cell"),
        "best_trades": int(best.get("r_trades") or 0),
        "best_avg_r": best.get("avg_r"),
        "best_pnl": best.get("pnl"),
        "reality_check_p": rc.get("p_value"),
        "reality_check_statistic": rc.get("statistic"),
        "nominal_p": best.get("nominal_p"),
        "bonferroni_p": best.get("bonferroni_p"),
        "interval_low": (best.get("mean_interval") or {}).get("low"),
        "deflated_sharpe": (family.get("deflated_sharpe") or {}).get("dsr"),
    }
    gates = [
        {"name": gate.get("name"), "passed": bool(gate.get("passed"))}
        for gate in (family.get("gates") or [])
    ]
    return trial_registry.new_trial(
        trial_id=trial_id,
        created_at=created,
        hypothesis=HYPOTHESIS,
        family=FAMILY,
        symbols=symbols or ["XAUUSD"],
        timeframe=str(report.get("timeframe") or "M15"),
        period=list(report.get("period") or ["", ""]),
        data_fingerprint=data_fingerprint,
        code_digest=code_digest,
        config={
            "preregistration": report.get("preregistration"),
            "costs": report.get("costs"),
            "scan_window": report.get("scan_window"),
            "symbols": symbols,
        },
        seeds=[SEED],
        metrics=metrics,
        gate={
            "alpha": RC_ALPHA,
            "min_trades_per_cell": MIN_CELL_TRADES,
            "min_family_trades": MIN_FAMILY_TRADES,
            "candidate": bool(family.get("candidate")),
            "gates": gates,
        },
        decision=_decision(report),
        notes=(f"{report.get('verdict')}. Research evidence only; the live "
               f"strategy and config are unchanged."),
    )


def record_scan_report(report: dict, *, path: str = trial_registry.DEFAULT_PATH,
                       created_at: str | None = None) -> dict:
    """Append a scan result, or add a revision when the run id repeats."""
    trial = trial_from_scan_report(report, created_at=created_at)
    existing = {row.get("trial_id")
                for row in trial_registry.load_trials(path=path)}
    if trial["trial_id"] not in existing:
        return trial_registry.register_trial(trial, path=path)
    return trial_registry.update_trial(
        trial["trial_id"],
        {"metrics": trial["metrics"], "gate": trial["gate"],
         "config": trial["config"], "notes": trial["notes"]},
        path=path, decision=trial["decision"])


# ---------------------------------------------------------------------- CLI
def _print_cells(cells: Sequence[dict]) -> None:
    print(f"\n{'cell':<22} {'trades':>6} {'R n':>5} {'wins':>5} "
          f"{'win%':>6} {'avg R':>8} {'pnl':>11} {'PF(R)':>6}")
    for cell in sorted(cells, key=lambda row: (
            float(row.get("avg_r") if row.get("avg_r") is not None else -99),
            row["session"], row["regime"]), reverse=True):
        print("%-22s %6d %5d %5d %6.1f %8s %+11.1f %6.2f%s" % (
            cell["cell"], cell["trades"], cell["r_trades"], cell["wins"],
            cell["win_rate_pct"],
            ("%+.3f" % cell["avg_r"]) if cell["avg_r"] is not None else "n/a",
            cell["pnl"], cell["profit_factor_r"],
            "" if cell["eligible"] else "  (below min sample)"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pre-registered session/regime edge scan with a Reality "
                    "Check correction")
    parser.add_argument("--days", type=int, default=120,
                        help="days used only when a signal cache is missing")
    parser.add_argument("--timeframe", type=str, default=None,
                        help="default: trading.timeframe from config")
    parser.add_argument("--symbols", type=str, default=None,
                        help="default: trading.symbols from config")
    parser.add_argument("--offline", action="store_true",
                        help="build a missing cache from the CSV, never MT5")
    parser.add_argument("--commission", type=float, default=None)
    parser.add_argument("--slippage-points", type=float, default=None)
    parser.add_argument("--spread-points", type=float, default=None)
    parser.add_argument("--start-equity", type=float, default=None)
    parser.add_argument("--register-trial", action="store_true",
                        help="append this scan to the research trial registry")
    parser.add_argument("--trial-path", type=str,
                        default=trial_registry.DEFAULT_PATH)
    parser.add_argument("--out", type=str,
                        default=os.path.join(STATE, "edge_scan.json"))
    args = parser.parse_args(argv)

    config_path = os.path.join(ROOT, "config.json")
    with open(config_path, encoding="utf-8") as handle:
        cfg = json.load(handle)
    timeframe = str(args.timeframe or cfg["trading"].get("timeframe")
                    or "M15").upper()
    symbols = ([symbol.strip().upper()
                for symbol in args.symbols.split(",") if symbol.strip()]
               if args.symbols else
               [str(symbol).upper() for symbol in cfg["trading"]["symbols"]])

    caches: dict[str, dict] = {}
    for symbol in symbols:
        try:
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe)
        except SystemExit:
            print(f"building signal cache for {symbol} {timeframe} ...",
                  flush=True)
            bt.dump_signals([symbol], args.days, timeframe=timeframe,
                            offline=args.offline)
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe)

    costs = tune.resolve_costs(
        cfg, commission=args.commission,
        slippage_points=args.slippage_points,
        spread_points=args.spread_points,
        start_equity=args.start_equity)
    n_bars = min(len(cache["df"]) for cache in caches.values())
    start, end, split = scan_window(n_bars)
    print(f"pre-registered family: {len(SESSIONS)} sessions x "
          f"{len(REGIME_BUCKETS)} regimes = {len(CELL_KEYS)} cells, pooled "
          f"across {len(symbols)} symbols")
    print(f"scan window: bars {start} -> {end} (holdout starts at "
          f"{split.holdout_start}; excluded)")
    print("cells need >= %d net-R trades; family alpha %.2f; %d bootstraps, "
          "block %d, seed %d" % (
              MIN_CELL_TRADES, RC_ALPHA, N_BOOTSTRAP, BLOCK_SIZE, SEED))
    print("costs: commission $%.2f/lot round turn, slippage %.2f points, "
          "floors %s" % (
              float(costs["commission_per_lot_round_turn"]),
              float(costs["slippage_points"]),
              {symbol: floor_for(costs, symbol) for symbol in symbols}))

    report = run_scan(caches, cfg, symbols=symbols, timeframe=timeframe,
                      costs=costs)
    _print_cells(report["cells"])

    family = report["family"]
    if not family.get("evaluable"):
        print("\n" + report["verdict"])
    else:
        rc = family["reality_check"]
        best = family["best_cell"]
        interval = best.get("mean_interval") or {}
        print("\nReality Check: p=%s over %d cells and %d net-R trades "
              "(%d bootstraps, block %d)" % (
                  rc.get("p_value"), family["cells_tested"],
                  family["r_trades"], N_BOOTSTRAP, BLOCK_SIZE))
        print("best eligible cell: %s — %d net-R trades, mean %sR, "
              "$%+.2f, 95%% interval [%s, %s]" % (
                  best["cell"], best["r_trades"], best.get("avg_r"),
                  float(best.get("pnl") or 0.0), interval.get("low"),
                  interval.get("high")))
        print("nominal p=%s, Bonferroni p=%s, DSR=%s" % (
            best.get("nominal_p"), best.get("bonferroni_p"),
            (family.get("deflated_sharpe") or {}).get("dsr")))
        print("\nPRE-REGISTERED GATES")
        for gate in family["gates"]:
            print("  [%s] %-26s %s" % (
                "PASS" if gate["passed"] else "FAIL",
                gate["name"], gate["detail"]))
    print("\nVERDICT:", report["verdict"])

    os.makedirs(os.path.dirname(args.out) or STATE, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=1)
    print(f"\nscan -> {args.out}")

    if args.register_trial:
        try:
            trial = record_scan_report(report, path=args.trial_path)
        except (OSError, ValueError) as exc:
            print(f"\nTRIAL NOT RECORDED: {exc}")
        else:
            report["trial"] = {
                "trial_id": trial["trial_id"],
                "revision": int(trial["revision"]),
                "decision": trial["decision"],
                "registry": args.trial_path,
            }
            with open(args.out, "w", encoding="utf-8") as handle:
                json.dump(report, handle, indent=1)
            print(f"\nTRIAL: {trial['trial_id']} "
                  f"({trial['decision']}, revision {trial['revision']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
