"""True forward test of the unchanged live configuration.

Every earlier study — including the cost-aware tuning and the session/regime
scan — replayed bars that had already been used for research.  The 1,918-bar
holdout from the tuning split is spent, so it cannot confirm anything again.

This module replays the **unchanged live configuration** on M15 bars strictly
after the last bar of the frozen 7,980-bar research caches (``CUTOFF_UTC``),
with the same conservative execution and the labelled cost defaults.  The
window was not used to choose the configuration, the weights, the threshold or
the gates, so this is a genuine out-of-sample test rather than another pass
over the tuning data.

The gates, sample floor, bootstrap settings and seed below were fixed before
the forward data was fetched.  A pass is a *review candidate*: it does not
change ``config.json`` and does not promote the strategy on its own.  A fail is
decisive for the current configuration.  Research only — the live runner never
imports this module.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research import backtest as bt                              # noqa: E402
from research import manifest as repro                           # noqa: E402
from research import trials as trial_registry                    # noqa: E402
from research import tune                                        # noqa: E402
from research import validation                                  # noqa: E402
from research.measure_upgrade import floor_for                   # noqa: E402

ROOT = bt.ROOT
STATE = bt.STATE

FAMILY = "forward_live_config"
HYPOTHESIS = (
    "The unchanged live quant configuration has positive net expectancy on "
    "M15 bars strictly after 2026-10-26 19:15 UTC, the last bar of the "
    "frozen 7,980-bar research caches, after commission, slippage and spread."
)

# Fixed before the forward bars were fetched.  Changing any of these is a new
# trial, not an edit of this one.
CUTOFF_UTC = "2026-10-26 19:15:00"
CACHE_TAG = "fwd"
DEFAULT_DAYS = 55
MIN_TRADES = 200
MIN_WINDOW_BARS = 300
PRIMARY_SYMBOL = "XAUUSD"
ALPHA = 0.05
N_BOOTSTRAP = 2000
BLOCK_SIZE = 10
SEED = 42


# ------------------------------------------------------------------ helpers
def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _timestamp(value) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    return stamp.tz_localize(None) if stamp.tzinfo is not None else stamp


def first_forward_index(frame: pd.DataFrame,
                        cutoff: str = CUTOFF_UTC) -> int | None:
    """Index of the first bar strictly after ``cutoff`` (None when absent)."""
    if frame is None or len(frame) == 0 or "time" not in frame.columns:
        return None
    times = pd.to_datetime(frame["time"]).map(_timestamp)
    after = times[times > _timestamp(cutoff)]
    return int(after.index[0]) if len(after) else None


def _exit_key(trade: dict) -> tuple:
    return (str(trade.get("exit_time") or ""),
            str(trade.get("symbol") or ""),
            int(trade.get("exit_bar") or 0))


def _side_block(trades: Sequence[dict], side: int) -> dict:
    rows = [trade for trade in trades
            if int(trade.get("side") or 0) == side]
    rs = [float(t["r_multiple"]) for t in rows
          if _finite(t.get("r_multiple"))]
    wins = [value for value in rs if value > 0]
    return {
        "trades": len(rows),
        "win_rate_pct": (round(len(wins) / len(rs) * 100.0, 1)
                         if rs else 0.0),
        "avg_r": (round(sum(rs) / len(rs), 4) if rs else None),
        "pnl": round(sum(float(t.get("pnl") or 0.0) for t in rows
                         if _finite(t.get("pnl"))), 2),
    }


def aggregate_metrics(trades: Sequence[dict]) -> dict:
    """Net-R and USD summary over one or more symbols' trades.

    Trades are put in exit order, so the drawdown is the peak-to-trough of the
    closed-trade PnL sequence (not an intrabar equity curve).
    """
    rows = sorted(trades or [], key=_exit_key)
    rs = [float(t["r_multiple"]) for t in rows
          if _finite(t.get("r_multiple"))]
    pnls = [float(t["pnl"]) for t in rows if _finite(t.get("pnl"))]
    wins = [value for value in rs if value > 0]
    losses = [value for value in rs if value <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    mean_r = sum(rs) / len(rs) if rs else None
    sd = float(np.std(rs, ddof=1)) if len(rs) > 1 else None
    cumulative = np.cumsum(pnls) if pnls else np.zeros(0)
    drawdown = (float(np.max(np.maximum.accumulate(cumulative) - cumulative))
                if len(cumulative) else 0.0)
    return {
        "trades": len(rows),
        "r_trades": len(rs),
        "wins": len(wins),
        "win_rate_pct": round(len(wins) / len(rs) * 100.0, 1) if rs else 0.0,
        "net_r": round(sum(rs), 3) if rs else 0.0,
        "avg_r": round(mean_r, 4) if mean_r is not None else None,
        "sd_r": round(sd, 4) if sd is not None else None,
        "sharpe_per_trade": (round(mean_r / sd, 4)
                             if mean_r is not None and sd and sd > 0 else None),
        "profit_factor_r": (round(gross_win / gross_loss, 2)
                            if gross_loss > 0
                            else (99.0 if gross_win > 0 else 0.0)),
        "pnl": round(sum(pnls), 2) if pnls else 0.0,
        "expectancy_usd": (round(sum(pnls) / len(pnls), 2)
                           if pnls else 0.0),
        "max_drawdown_usd": round(drawdown, 2),
        "long": _side_block(rows, 1),
        "short": _side_block(rows, -1),
    }


def nominal_p(values: Sequence[float]) -> float | None:
    """One-sided normal p for mean > 0 (single pre-registered test)."""
    moments = validation.return_moments(values)
    n = int(moments.get("n") or 0)
    mean, sd = moments.get("mean"), moments.get("sd")
    if (n < 3 or mean is None or sd is None or sd <= 0
            or moments.get("sharpe") is None):
        return None
    z = float(mean) / (float(sd) / math.sqrt(n))
    return 0.5 * math.erfc(z / math.sqrt(2.0))


# ---------------------------------------------------------------- analysis
def analyze(trades: Sequence[dict], *, bars: int,
            min_trades: int = MIN_TRADES,
            min_window_bars: int = MIN_WINDOW_BARS,
            n_bootstrap: int = N_BOOTSTRAP,
            block_size: int = BLOCK_SIZE,
            seed: int = SEED,
            alpha: float = ALPHA,
            primary_symbol: str = PRIMARY_SYMBOL) -> dict:
    """Apply the pre-registered forward gates to the replayed trades."""
    rows = [trade for trade in trades or []
            if _finite(trade.get("r_multiple"))]
    aggregate = aggregate_metrics(rows)
    rs = [float(trade["r_multiple"]) for trade in rows]
    interval = (validation.bootstrap_mean_interval(
        rs, n_bootstrap=int(n_bootstrap), confidence=0.95,
        block_size=int(block_size), seed=int(seed))
        if len(rs) >= 3 else {})
    p_value = nominal_p(rs)
    primary_r = sum(float(trade["r_multiple"]) for trade in rows
                    if str(trade.get("symbol") or "").upper()
                    == str(primary_symbol).upper())
    primary_trades = sum(1 for trade in rows
                         if str(trade.get("symbol") or "").upper()
                         == str(primary_symbol).upper())
    by_symbol = {
        symbol: aggregate_metrics([trade for trade in rows
                                   if str(trade.get("symbol") or "").upper()
                                   == symbol])
        for symbol in sorted({str(trade.get("symbol") or "").upper()
                              for trade in rows})
    }
    evaluable = (aggregate["r_trades"] >= int(min_trades)
                 and int(bars) >= int(min_window_bars))

    gates = [
        {"name": "window_bars", "passed": int(bars) >= int(min_window_bars),
         "detail": f"{int(bars)} forward bars >= {int(min_window_bars)}"},
        {"name": "min_trades", "passed": aggregate["r_trades"] >= int(min_trades),
         "detail": f"{aggregate['r_trades']} net-R trades >= {int(min_trades)}"},
        {"name": "positive_net_r", "passed": aggregate["net_r"] > 0.0,
         "detail": f"net {aggregate['net_r']}R > 0"},
        {"name": "profit_factor_r", "passed": aggregate["profit_factor_r"] > 1.0,
         "detail": f"PF(R) {aggregate['profit_factor_r']} > 1.0"},
        {"name": "interval_excludes_zero",
         "passed": (interval.get("low") or -1.0) > 0.0,
         "detail": f"95% bootstrap low {interval.get('low')} > 0"},
        {"name": "primary_symbol_positive",
         "passed": primary_trades > 0 and primary_r > 0.0,
         "detail": f"{primary_symbol} net {round(primary_r, 3)}R over "
                   f"{primary_trades} trades > 0"},
    ]
    candidate = bool(evaluable and all(gate["passed"] for gate in gates))
    if not evaluable:
        verdict = ("INCONCLUSIVE — forward window or sample below the "
                   "pre-registered floor")
    elif candidate:
        verdict = ("FORWARD PASS — review candidate only; confirm on a "
                   "further untouched period, no automatic promotion")
    else:
        verdict = "FORWARD FAIL — NO CHANGE"
    return {
        "evaluable": bool(evaluable),
        "aggregate": aggregate,
        "by_symbol": by_symbol,
        "primary_symbol": {
            "symbol": str(primary_symbol).upper(),
            "trades": primary_trades,
            "net_r": round(primary_r, 3),
        },
        "mean_interval": interval,
        "nominal_p": round(p_value, 6) if p_value is not None else None,
        "gates": gates,
        "candidate": candidate,
        "verdict": verdict,
    }


# --------------------------------------------------------------- execution
def collect_forward(
    caches: Mapping[str, dict],
    cfg: dict,
    symbols: Sequence[str],
    timeframe: str,
    *,
    cutoff: str,
    costs: dict,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Replay the live baseline from the first bar after ``cutoff``."""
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
        start = first_forward_index(frame, cutoff)
        if start is None or len(frame) - start < MIN_WINDOW_BARS:
            coverage[symbol] = {"bars": 0, "trades": 0, "pnl": 0.0,
                                "error": "no bars after the cutoff"}
            continue
        result = replay_fn(
            frame, settings_fn(symbol), cfg, cache["votes"], cache["confs"],
            list(cache["agents"]), weights, threshold,
            dead_market_ratio=dead_market,
            start=int(start), end=len(frame), symbol=symbol,
            timeframe=timeframe,
            commission_per_lot=float(
                costs.get("commission_per_lot_round_turn") or 0.0),
            slippage_points=float(costs.get("slippage_points") or 0.0),
            spread_floor_points=floor_for(costs, symbol),
            start_equity=float(costs.get("start_equity") or bt.DEFAULT_EQUITY),
        )
        trades = [dict(trade, symbol=str(symbol).upper())
                  for trade in (result.get("trades") or [])]
        all_trades.extend(trades)
        coverage[symbol] = {
            "bars": len(frame) - int(start),
            "start_index": int(start),
            "end_index": len(frame),
            "first": str(frame["time"].iloc[int(start)]),
            "last": str(frame["time"].iloc[len(frame) - 1]),
            "trades": len(trades),
            "pnl": round(sum(float(t.get("pnl") or 0.0)
                             for t in trades), 2),
        }
    return {"trades": all_trades, "coverage": coverage}


def _period(coverage: Mapping[str, dict]) -> list[str]:
    firsts = [str(row.get("first")) for row in coverage.values()
              if row.get("first")]
    lasts = [str(row.get("last")) for row in coverage.values()
             if row.get("last")]
    return [min(firsts), max(lasts)] if firsts and lasts else ["", ""]


def run_forward(
    caches: Mapping[str, dict],
    cfg: dict,
    *,
    symbols: Sequence[str] | None = None,
    timeframe: str = "M15",
    cutoff: str = CUTOFF_UTC,
    costs: dict | None = None,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Run the pre-registered forward test and return a report."""
    symbols = [str(symbol).upper() for symbol in (symbols or sorted(caches))]
    costs = costs or tune.resolve_costs(cfg)
    collected = collect_forward(
        caches, cfg, symbols, timeframe, cutoff=cutoff, costs=costs,
        replay_fn=replay_fn, settings_fn=settings_fn)
    bars = min((int(row.get("bars") or 0) for row in collected["coverage"].values()),
               default=0)
    analysis = analyze(collected["trades"], bars=bars)
    tested = {
        symbol: repro.data_summary(
            caches[symbol]["df"].iloc[
                int(collected["coverage"][symbol].get("start_index", 0)):],
            source_path=bt.bars_path(symbol, timeframe, CACHE_TAG), root=ROOT)
        for symbol in symbols
        if collected["coverage"][symbol].get("bars", 0) > 0
    }
    inputs = {
        "symbol_settings": repro.file_summary(
            os.path.join(STATE, "bt_settings.json"), root=ROOT),
        **{f"{symbol}_forward_signal_cache": repro.file_summary(
            bt.signals_path(symbol, timeframe, CACHE_TAG), root=ROOT)
            for symbol in symbols},
        **{f"{symbol}_frozen_signal_cache": repro.file_summary(
            bt.signals_path(symbol, timeframe), root=ROOT)
            for symbol in symbols},
    }
    manifest = repro.build_manifest(
        timeframe=timeframe, symbols=symbols, data=tested, config=cfg,
        root=ROOT, costs=costs,
        split={"cutoff_utc": str(cutoff), "forward_only": True,
               "frozen_caches_excluded": True},
        parameters={
            "family": FAMILY,
            "cutoff_utc": str(cutoff),
            "forward_bars": int(bars),
            "min_trades": MIN_TRADES,
            "min_window_bars": MIN_WINDOW_BARS,
            "alpha": ALPHA,
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
            "primary_symbol": PRIMARY_SYMBOL,
            "quant_only": True,
        },
        inputs=inputs)
    report = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "family": FAMILY,
        "hypothesis": HYPOTHESIS,
        "preregistration": {
            "family": FAMILY,
            "hypothesis": HYPOTHESIS,
            "cutoff_utc": str(cutoff),
            "window": "bars strictly after the frozen 7,980-bar caches",
            "min_trades": MIN_TRADES,
            "min_window_bars": MIN_WINDOW_BARS,
            "alpha": ALPHA,
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
            "primary_symbol": PRIMARY_SYMBOL,
            "return_metric": ("net r_multiple after commission, slippage "
                              "and spread"),
            "decision_rule": (
                "pass only if the window has >=300 bars and >=200 net-R "
                "trades, net R > 0, PF(R) > 1, the 95% bootstrap low > 0 and "
                "XAUUSD net R > 0"),
        },
        "timeframe": str(timeframe).upper(),
        "symbols": symbols,
        "period": _period(collected["coverage"]),
        "bars": int(bars),
        "costs": costs,
        "coverage": collected["coverage"],
        **analysis,
        "manifest": manifest,
    }
    return report


# ------------------------------------------------------------------- trial
def _decision(report: dict) -> str:
    if not report.get("evaluable"):
        return "inconclusive"
    return "pass" if report.get("candidate") else "fail"


def trial_from_forward_report(report: dict, *,
                              created_at: str | None = None) -> dict:
    """Build a schema-valid registry trial from a forward report."""
    manifest = dict(report.get("manifest") or {})
    data = dict(manifest.get("data") or {})
    symbols = [str(symbol).upper()
               for symbol in (report.get("symbols") or data)]
    data_fingerprint = repro.sha256_value({
        symbol: (data.get(symbol) or {}).get("sha256")
        for symbol in symbols})
    code_digest = str((manifest.get("code") or {}).get("source_sha256") or "")
    aggregate = dict(report.get("aggregate") or {})
    interval = dict(report.get("mean_interval") or {})
    primary = dict(report.get("primary_symbol") or {})
    created = str(created_at or time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime()))
    run_digest = repro.sha256_value({
        "data": data_fingerprint,
        "code": code_digest,
        "generated": report.get("generated"),
        "cutoff": (report.get("preregistration") or {}).get("cutoff_utc"),
        "net_r": aggregate.get("net_r"),
        "costs": report.get("costs"),
    })[:8]
    trial_id = (f"{trial_registry.make_trial_id(hypothesis=HYPOTHESIS, family=FAMILY, created_at=created)}"
                f"-{run_digest}")
    return trial_registry.new_trial(
        trial_id=trial_id,
        created_at=created,
        hypothesis=HYPOTHESIS,
        family=FAMILY,
        symbols=symbols or [PRIMARY_SYMBOL],
        timeframe=str(report.get("timeframe") or "M15"),
        period=list(report.get("period") or ["", ""]),
        data_fingerprint=data_fingerprint,
        code_digest=code_digest,
        config={
            "preregistration": report.get("preregistration"),
            "costs": report.get("costs"),
            "bars": report.get("bars"),
            "symbols": symbols,
        },
        seeds=[SEED],
        metrics={
            "bars": int(report.get("bars") or 0),
            "trades": int(aggregate.get("trades") or 0),
            "r_trades": int(aggregate.get("r_trades") or 0),
            "net_r": aggregate.get("net_r"),
            "avg_r": aggregate.get("avg_r"),
            "profit_factor_r": aggregate.get("profit_factor_r"),
            "pnl": aggregate.get("pnl"),
            "interval_low": interval.get("low"),
            "nominal_p": report.get("nominal_p"),
            "primary_symbol_net_r": primary.get("net_r"),
            "primary_symbol_trades": primary.get("trades"),
            "by_symbol_net_r": {
                symbol: (row or {}).get("net_r")
                for symbol, row in (report.get("by_symbol") or {}).items()
            },
        },
        gate={
            "alpha": ALPHA,
            "min_trades": MIN_TRADES,
            "min_window_bars": MIN_WINDOW_BARS,
            "primary_symbol": PRIMARY_SYMBOL,
            "candidate": bool(report.get("candidate")),
            "gates": [{"name": gate.get("name"),
                       "passed": bool(gate.get("passed"))}
                      for gate in (report.get("gates") or [])],
        },
        decision=_decision(report),
        notes=(f"{report.get('verdict')}. Pre-registered forward test; the "
               f"live strategy and config are unchanged."),
    )


def record_forward_report(report: dict,
                          path: str = trial_registry.DEFAULT_PATH,
                          created_at: str | None = None) -> dict:
    """Append a forward result, or add a revision when the run id repeats."""
    trial = trial_from_forward_report(report, created_at=created_at)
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
def _print_report(report: dict) -> None:
    aggregate = report["aggregate"]
    print(f"\nforward window: {report['period'][0]} -> "
          f"{report['period'][1]} ({report['bars']} min bars/symbol)")
    print(f"trades: {aggregate['trades']} | net {aggregate['net_r']}R | "
          f"avg {aggregate['avg_r']}R | PF(R) "
          f"{aggregate['profit_factor_r']} | PnL ${aggregate['pnl']:+.2f} | "
          f"win {aggregate['win_rate_pct']}%")
    print(f"\n{'symbol':<8} {'trades':>6} {'net R':>9} {'avg R':>8} "
          f"{'PF(R)':>6} {'pnl':>11} {'DD $':>10}")
    for symbol, row in report["by_symbol"].items():
        print("%-8s %6d %+9.3f %8s %6.2f %+11.2f %10.2f" % (
            symbol, row["r_trades"], row["net_r"],
            row["avg_r"] if row["avg_r"] is not None else "n/a",
            row["profit_factor_r"], row["pnl"],
            row["max_drawdown_usd"]))
    interval = report.get("mean_interval") or {}
    print(f"\n95%% mean-R interval [{interval.get('low')}, "
          f"{interval.get('high')}], nominal p={report.get('nominal_p')}")
    print("\nPRE-REGISTERED GATES")
    for gate in report["gates"]:
        print("  [%s] %-25s %s" % (
            "PASS" if gate["passed"] else "FAIL",
            gate["name"], gate["detail"]))
    print("\nVERDICT:", report["verdict"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="True forward test of the unchanged live configuration "
                    "on bars after the frozen research caches")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS,
                        help="days fetched only when building a cache")
    parser.add_argument("--timeframe", type=str, default=None,
                        help="default: trading.timeframe from config")
    parser.add_argument("--symbols", type=str, default=None,
                        help="default: trading.symbols from config")
    parser.add_argument("--offline", action="store_true",
                        help="build a missing cache from the CSV, never MT5")
    parser.add_argument("--build-cache", action="store_true",
                        help="regenerate the forward bar and signal caches")
    parser.add_argument("--commission", type=float, default=None)
    parser.add_argument("--slippage-points", type=float, default=None)
    parser.add_argument("--spread-points", type=float, default=None)
    parser.add_argument("--start-equity", type=float, default=None)
    parser.add_argument("--register-trial", action="store_true",
                        help="append this forward test to the trial registry")
    parser.add_argument("--trial-path", type=str,
                        default=trial_registry.DEFAULT_PATH)
    parser.add_argument("--out", type=str,
                        default=os.path.join(STATE, "forward_test.json"))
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

    if args.build_cache:
        for symbol in symbols:
            bt.load_bars(symbol, args.days, timeframe=timeframe, force=True,
                         tag=CACHE_TAG)
        bt.dump_signals(symbols, args.days, timeframe=timeframe,
                        offline=args.offline, tag=CACHE_TAG)

    caches: dict[str, dict] = {}
    for symbol in symbols:
        try:
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe,
                                             tag=CACHE_TAG)
        except SystemExit:
            print(f"building forward signal cache for {symbol} {timeframe} "
                  f"(this runs every agent on every bar) ...", flush=True)
            bt.dump_signals([symbol], args.days, timeframe=timeframe,
                            offline=args.offline, tag=CACHE_TAG)
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe,
                                             tag=CACHE_TAG)

    costs = tune.resolve_costs(
        cfg, commission=args.commission,
        slippage_points=args.slippage_points,
        spread_points=args.spread_points,
        start_equity=args.start_equity)
    print(f"pre-registered family: {FAMILY}")
    print(f"cutoff: {CUTOFF_UTC} UTC (frozen caches end here; forward bars "
          f"only)")
    print(f"gates: >= {MIN_WINDOW_BARS} bars, >= {MIN_TRADES} net-R trades, "
          f"net R > 0, PF(R) > 1, 95% low > 0, {PRIMARY_SYMBOL} net R > 0; "
          f"alpha {ALPHA}")
    print("costs: commission $%.2f/lot round turn, slippage %.2f points, "
          "floors %s" % (
              float(costs["commission_per_lot_round_turn"]),
              float(costs["slippage_points"]),
              {symbol: floor_for(costs, symbol) for symbol in symbols}))

    report = run_forward(caches, cfg, symbols=symbols, timeframe=timeframe,
                         costs=costs)
    _print_report(report)

    os.makedirs(os.path.dirname(args.out) or STATE, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=1)
    print(f"\nforward test -> {args.out}")

    if args.register_trial:
        try:
            trial = record_forward_report(report, path=args.trial_path)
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
