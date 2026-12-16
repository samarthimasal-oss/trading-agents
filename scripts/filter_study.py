"""Cached-vote filter/management study for the legacy XAUUSD consensus path.

Read-only research tool.  It replays the cached agent votes over three
windows and varies exactly one control at a time so the cost/benefit of each
filter can be measured before anything reaches the live runner:

  * ``dev``      : state/bt_XAUUSD.csv        (2026-06-22 .. 2026-10-26)
  * ``holdout``  : state/bt_XAUUSD_fwd.csv    (2026-10-27 .. 2026-12-09)
  * ``h1_year``  : state/bt_XAUUSD_H1_h1.csv  (2025-12-03 .. 2026-12-09)

Usage:
    python scripts/filter_study.py            # full sweep
    python scripts/filter_study.py --quick    # dev only

Outputs a compact JSON summary to ``state/filter_study.json``.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from research import backtest as bt  # noqa: E402

OUT = os.path.join(ROOT, "state", "filter_study.json")
COSTS = {"spread_floor_points": 20.0, "commission_per_lot": 7.0,
         "slippage_points": 2.0}
# Pinned study baseline: config.json now carries the candidate policy, so the
# research scripts must not inherit it or the comparison stops being causal.
BASE_AGENTS = {"atr_tp_mult": 3.0, "consensus_threshold": 0.3}


def _cfg_hash(cfg: dict) -> str:
    blob = json.dumps(cfg, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


def _load_cache(tag: str | None, timeframe: str = "M15") -> dict:
    return bt.load_signals("XAUUSD", timeframe, tag)


def _window_end(cache: dict, iso: str) -> int:
    stamps = pd.to_datetime(cache["df"]["time"])
    idx = int(np.searchsorted(stamps.to_numpy(), np.datetime64(iso)))
    return max(1, min(idx, len(stamps)))


def _run(cache: dict, cfg: dict, overrides: dict, start: int, end: int,
         session_allow: set[str] | None,
         replay_opts: dict | None = None) -> dict:
    variant = copy.deepcopy(cfg)
    variant.setdefault("agents", {}).update(BASE_AGENTS)
    for section, values in overrides.items():
        variant.setdefault(section, {}).update(values)
    a, r = variant["agents"], variant["risk"]
    names = list(cache["agents"])
    weights = {n: float(a.get(f"weight_{n}", 1.0)) for n in names}
    info = bt.symbol_settings("XAUUSD")
    opts = replay_opts or {}
    res = bt.replay(
        cache["df"], info, variant, cache["votes"], cache["confs"],
        names, weights,
        float(a["consensus_threshold"]),
        dead_market_ratio=float(r.get("dead_market_atr_ratio", 0.62)),
        start=start, end=end,
        symbol="XAUUSD", timeframe=str(cache.get("timeframe") or "M15"),
        commission_per_lot=COSTS["commission_per_lot"],
        slippage_points=COSTS["slippage_points"],
        spread_floor_points=COSTS["spread_floor_points"],
        bars_history=bt.DEFAULT_BARS_HISTORY,
        session_allow=session_allow,
        max_trades_per_day=int(opts.get("max_trades_per_day", 0) or 0),
        loss_cooldown_seconds=float(
            opts.get("loss_cooldown_seconds", 0.0) or 0.0),
        opposite_close=bool(opts.get("opposite_close", True)))
    m = bt.metrics(res["trades"], res["curve"],
                   timeframe=str(cache.get("timeframe") or "M15"),
                   start_equity=res.get("start_equity"))
    exits: dict[str, int] = {}
    for trade in res["trades"]:
        exits[trade["exit_why"]] = exits.get(trade["exit_why"], 0) + 1
    return {
        "trades": m["trades"],
        "trades_per_day": m["trades_per_day"],
        "win_rate_pct": m["win_rate_pct"],
        "pnl": m["pnl"],
        "profit_factor": m["profit_factor"],
        "expectancy_usd": m["expectancy_usd"],
        "expectancy_r": m.get("expectancy_r"),
        "max_drawdown": m["max_drawdown"],
        "exits": exits,
    }


def _variants() -> list[dict]:
    """One control per row plus a few principled pairings."""
    base = {"name": "baseline", "overrides": {}, "session_allow": None}
    rows = [base]

    def add(name: str, overrides: dict, session_allow=None, replay=None):
        rows.append({"name": name, "overrides": overrides,
                     "session_allow": session_allow,
                     "replay": replay or {}})

    for thr in (0.20, 0.25, 0.35, 0.40, 0.50):
        add(f"thr_{int(thr * 100):03d}", {"agents": {"consensus_threshold": thr}})
    for dead in (0.50, 0.75, 1.00):
        add(f"dead_{int(dead * 100):03d}",
            {"risk": {"dead_market_atr_ratio": dead}})

    add("no_partial", {"risk": {"partial_close_enabled": False}})
    add("partial_150", {"risk": {"partial_close_at_r": 1.5}})
    add("partial_200", {"risk": {"partial_close_at_r": 2.0}})
    add("tstop_180", {"risk": {"time_stop_minutes": 180}})
    add("tstop_360", {"risk": {"time_stop_minutes": 360}})
    add("tight_trail", {"risk": {"breakeven_atr": 0.5,
                                 "trailing_atr": 0.75}})
    add("loose_trail", {"risk": {"breakeven_atr": 1.5,
                                 "trailing_atr": 1.5}})
    add("tp4", {"agents": {"atr_tp_mult": 4.0}})
    add("tp6", {"agents": {"atr_tp_mult": 6.0}})
    add("sl2_tp4", {"agents": {"atr_sl_mult": 2.0, "atr_tp_mult": 4.0}})
    add("cooldown_1h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 3600}})
    add("cooldown_2h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 7200}})
    add("cooldown_3h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 10800}})
    add("cooldown_4h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 14400}})
    add("cooldown_6h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 21600}})
    add("cooldown_8h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 28800}})
    add("cooldown_12h", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 43200}})

    all_sessions = {"asia", "london", "overlap", "newyork", "off"}
    add("sess_no_ny", {}, all_sessions - {"newyork"})
    add("sess_ldn_ovl", {}, {"london", "overlap"})
    add("sess_no_asia", {}, all_sessions - {"asia"})
    add("cd4_no_ny", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 14400}},
        all_sessions - {"newyork"})
    add("cd4_tp4", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 14400},
        "agents": {"atr_tp_mult": 4.0}})
    add("cd4_partial150", {"risk": {
        "min_gap_seconds_between_same_symbol_trades": 14400,
        "partial_close_at_r": 1.5}})

    for cap in (2, 3, 4, 6):
        add(f"maxday_{cap}", {}, replay={"max_trades_per_day": cap})
    add("losscd_2h", {}, replay={"loss_cooldown_seconds": 7200})
    add("losscd_4h", {}, replay={"loss_cooldown_seconds": 14400})
    add("losscd_8h", {}, replay={"loss_cooldown_seconds": 28800})

    ldn_ovl = {"london", "overlap"}
    add("no_opposite", {}, replay={"opposite_close": False})
    add("no_opp_tp4", {"agents": {"atr_tp_mult": 4.0}},
        replay={"opposite_close": False})
    add("no_opp_ldn_ovl", {}, ldn_ovl, replay={"opposite_close": False})
    add("no_opp_no_partial", {"risk": {"partial_close_enabled": False}},
        replay={"opposite_close": False})
    add("ldn_ovl_tp4", {"agents": {"atr_tp_mult": 4.0}}, ldn_ovl)
    add("ldn_ovl_tstop180", {"risk": {"time_stop_minutes": 180}}, ldn_ovl)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="dev window only")
    args = ap.parse_args()

    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    started = time.strftime("%Y-%m-%d %H:%M:%S")

    datasets: list[dict] = []
    dev = _load_cache(None, "M15")
    datasets.append({"name": "dev", "cache": dev, "start": bt.DEFAULT_BARS_HISTORY,
                     "end": len(dev["df"])})
    if not args.quick:
        fwd = _load_cache("fwd", "M15")
        split = _window_end(fwd, "2026-10-27T00:00:00")
        datasets.append({"name": "holdout", "cache": fwd,
                         "start": split, "end": len(fwd["df"])})
        h1 = _load_cache("h1", "H1")
        datasets.append({"name": "h1_year", "cache": h1,
                         "start": bt.DEFAULT_BARS_HISTORY,
                         "end": len(h1["df"])})

    report = {"generated": started, "config_hash": _cfg_hash(cfg),
              "costs": COSTS, "bars_history": bt.DEFAULT_BARS_HISTORY,
              "datasets": {d["name"]: {"bars": len(d["cache"]["df"]),
                                       "start": d["start"], "end": d["end"]}
                           for d in datasets},
              "results": {}}

    for row in _variants():
        name = row["name"]
        report["results"][name] = {}
        for ds in datasets:
            t0 = time.time()
            try:
                m = _run(ds["cache"], cfg, row["overrides"], ds["start"],
                         ds["end"], row["session_allow"], row.get("replay"))
            except Exception as exc:  # noqa: BLE001 - research harness
                m = {"error": f"{type(exc).__name__}: {exc}"}
            m["seconds"] = round(time.time() - t0, 1)
            report["results"][name][ds["name"]] = m
        dev_m = report["results"][name]["dev"]
        print(f"{name:16s} dev: n={dev_m.get('trades', 0):5d} "
              f"win={dev_m.get('win_rate_pct', 0):5.1f}% "
              f"pnl={dev_m.get('pnl', 0):10.1f} "
              f"pf={dev_m.get('profit_factor', 0):4.2f} "
              f"R={dev_m.get('expectancy_r', 0):+.3f}", flush=True)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print(f"\nreport -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
