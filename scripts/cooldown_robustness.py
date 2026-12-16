"""Robustness checks for the 4h entry cooldown seen in filter_study.py.

Answers three questions before the value can touch the live config:
  * does the result survive shifting the replay start (entry phase)?
  * is it positive in most months, or driven by one lucky month?
  * is it a disguised time-of-day filter (session mix)?
"""
from __future__ import annotations

import copy
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from research import backtest as bt  # noqa: E402

COSTS = {"spread_floor_points": 20.0, "commission_per_lot": 7.0,
         "slippage_points": 2.0}


def run(cache, cfg, gap_seconds: int, start: int, end: int):
    v = copy.deepcopy(cfg)
    v["risk"]["min_gap_seconds_between_same_symbol_trades"] = gap_seconds
    # pinned study baseline (config.json carries the candidate policy)
    v.setdefault("agents", {}).update(
        {"atr_tp_mult": 3.0, "consensus_threshold": 0.3})
    a = v["agents"]
    names = list(cache["agents"])
    weights = {n: float(a.get(f"weight_{n}", 1.0)) for n in names}
    res = bt.replay(
        cache["df"], bt.symbol_settings("XAUUSD"), v,
        cache["votes"], cache["confs"], names, weights,
        float(a["consensus_threshold"]),
        dead_market_ratio=float(v["risk"].get("dead_market_atr_ratio", 0.62)),
        start=start, end=end, symbol="XAUUSD",
        timeframe=str(cache.get("timeframe") or "M15"),
        commission_per_lot=COSTS["commission_per_lot"],
        slippage_points=COSTS["slippage_points"],
        spread_floor_points=COSTS["spread_floor_points"],
        bars_history=bt.DEFAULT_BARS_HISTORY)
    m = bt.metrics(res["trades"], res["curve"],
                   timeframe=str(cache.get("timeframe") or "M15"),
                   start_equity=res.get("start_equity"))
    return m, res["trades"]


def main() -> int:
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    dev = bt.load_signals("XAUUSD", "M15", None)
    fwd = bt.load_signals("XAUUSD", "M15", "fwd")
    hold_start = int(pd.to_datetime(fwd["df"]["time"])
                     .searchsorted(pd.Timestamp("2026-10-27")))
    hold_end = len(fwd["df"])

    out = {"phase": {}, "monthly": {}}

    print("=== start-offset sensitivity (dev) ===")
    print(f'{"start":>6s} {"baseR":>8s} {"basePnL":>10s} {"cd4R":>8s} {"cd4PnL":>10s} {"cd4N":>6s}')
    for offset in range(300, 341, 4):
        bm, _ = run(dev, cfg, 300, offset, len(dev["df"]))
        cm, _ = run(dev, cfg, 14400, offset, len(dev["df"]))
        out["phase"][str(offset)] = {"baseline": bm, "cd4": cm}
        print(f'{offset:6d} {bm["expectancy_r"]:+8.3f} {bm["pnl"]:10.0f} '
              f'{cm["expectancy_r"]:+8.3f} {cm["pnl"]:10.0f} {cm["trades"]:6d}')

    print("\n=== monthly PnL: baseline vs cd4 ===")
    for label, cache, gap in (("dev", dev, 300), ("holdout", fwd, 300)):
        start = bt.DEFAULT_BARS_HISTORY if label == "dev" else hold_start
        _, base_trades = run(cache, cfg, 300, start, hold_end)
        _, cd4_trades = run(cache, cfg, 14400, start, hold_end)
        for tag, trades in (("baseline", base_trades), ("cd4", cd4_trades)):
            df = pd.DataFrame(trades)
            df["month"] = pd.to_datetime(df["entry_time"]).dt.strftime("%Y-%m")
            g = df.groupby("month")["pnl"].agg(["size", "sum"])
            out["monthly"].setdefault(label, {})[tag] = g.round(2).to_dict("index")
        d = out["monthly"][label]
        months = sorted(set(d["baseline"]) | set(d["cd4"]))
        print(f'--- {label} ---')
        print(f'{"month":8s} {"base n":>6s} {"base $":>10s} {"cd4 n":>6s} {"cd4 $":>10s}')
        for mon in months:
            b = d["baseline"].get(mon, {"size": 0, "sum": 0.0})
            c = d["cd4"].get(mon, {"size": 0, "sum": 0.0})
            print(f'{mon:8s} {b["size"]:6d} {b["sum"]:10.0f} '
                  f'{c["size"]:6d} {c["sum"]:10.0f}')

    print("\n=== session mix / PnL (dev, cd4) ===")
    _, cd4_trades = run(dev, cfg, 14400, bt.DEFAULT_BARS_HISTORY,
                        len(dev["df"]))
    df = pd.DataFrame(cd4_trades)
    g = df.groupby("session")["pnl"].agg(["size", "sum",
                                          lambda s: (s > 0).mean() * 100])
    g.columns = ["n", "pnl", "win_pct"]
    print(g.round(1))
    out["cd4_sessions"] = g.round(2).to_dict("index")

    with open(os.path.join(ROOT, "state", "cooldown_robustness.json"), "w",
              encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str)
    print("\nreport -> state/cooldown_robustness.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
