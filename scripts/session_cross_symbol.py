"""Cross-symbol check of the two session filters that survived XAUUSD splits.

If a session rule is real it should not be gold-only.  Each symbol is replayed
on its development cache and on the 2026-10-27+ forward cache with identical
costs and controls.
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
ALL = {"asia", "london", "overlap", "newyork", "off"}
VARIANTS = {
    "baseline": None,
    "sess_no_ny": ALL - {"newyork"},
    "sess_ldn_ovl": {"london", "overlap"},
}


def run(cache, cfg, symbol: str, session_allow, start: int, end: int):
    names = list(cache["agents"])
    variant = copy.deepcopy(cfg)
    # pinned study baseline (config.json carries the candidate policy)
    variant.setdefault("agents", {}).update(
        {"atr_tp_mult": 3.0, "consensus_threshold": 0.3})
    a = variant["agents"]
    weights = {n: float(a.get(f"weight_{n}", 1.0)) for n in names}
    res = bt.replay(
        cache["df"], bt.symbol_settings(symbol), variant,
        cache["votes"], cache["confs"], names, weights,
        float(a["consensus_threshold"]),
        dead_market_ratio=float(variant["risk"].get(
            "dead_market_atr_ratio", 0.62)),
        start=start, end=end, symbol=symbol,
        timeframe=str(cache.get("timeframe") or "M15"),
        commission_per_lot=COSTS["commission_per_lot"],
        slippage_points=COSTS["slippage_points"],
        spread_floor_points=COSTS["spread_floor_points"],
        bars_history=bt.DEFAULT_BARS_HISTORY, session_allow=session_allow)
    return bt.metrics(res["trades"], res["curve"],
                      timeframe=str(cache.get("timeframe") or "M15"),
                      start_equity=res.get("start_equity"))


def main() -> int:
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    out = {}
    symbols = ["XAUUSD", "EURUSD", "GBPUSD", "USDJPY"]
    windows = [("dev", None), ("holdout", "fwd")]
    print(f'{"symbol":7s} {"window":8s} {"variant":13s} {"n":>5s} {"win%":>6s} '
          f'{"pnl":>10s} {"pf":>5s} {"R":>8s}')
    for symbol in symbols:
        out[symbol] = {}
        for label, tag in windows:
            cache = bt.load_signals(symbol, "M15", tag)
            stamps = pd.to_datetime(cache["df"]["time"])
            if label == "dev":
                start, end = bt.DEFAULT_BARS_HISTORY, len(stamps)
            else:
                split = int(stamps.searchsorted(pd.Timestamp("2026-10-27")))
                start, end = split, len(stamps)
            if end - start < 200:
                print(f"{symbol:7s} {label:8s} skipped (too few bars)")
                continue
            out[symbol][label] = {}
            for name, allow in VARIANTS.items():
                m = run(cache, cfg, symbol, allow, start, end)
                out[symbol][label][name] = {
                    "trades": m["trades"], "win_rate_pct": m["win_rate_pct"],
                    "pnl": m["pnl"], "profit_factor": m["profit_factor"],
                    "expectancy_r": m["expectancy_r"]}
                print(f'{symbol:7s} {label:8s} {name:13s} '
                      f'{m["trades"]:5d} {m["win_rate_pct"]:6.1f} '
                      f'{m["pnl"]:10.0f} {m["profit_factor"]:5.2f} '
                      f'{m["expectancy_r"]:+8.3f}')
    with open(os.path.join(ROOT, "state", "session_cross_symbol.json"), "w",
              encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print("\nreport -> state/session_cross_symbol.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
