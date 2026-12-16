"""Final check of the paper-trial candidate: London+overlap sessions, 4-ATR TP.

Replays the pinned study baseline (3-ATR target, all sessions) against the
candidate on the development window, the untouched 2026-10-27+ holdout and
the one-year H1 window.  Reports bootstrap confidence intervals for the
per-trade R difference so the decision doc does not overstate the evidence.
"""
from __future__ import annotations

import copy
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from research import backtest as bt  # noqa: E402

COSTS = {"spread_floor_points": 20.0, "commission_per_lot": 7.0,
         "slippage_points": 2.0}
BASE_AGENTS = {"atr_tp_mult": 3.0, "consensus_threshold": 0.3}
CAND_AGENTS = {"atr_tp_mult": 4.0, "consensus_threshold": 0.3}
LDN_OVL = {"london", "overlap"}
SEED = 42


def replay(cache, cfg, agents: dict, session_allow, start: int, end: int):
    variant = copy.deepcopy(cfg)
    variant.setdefault("agents", {}).update(agents)
    a = variant["agents"]
    names = list(cache["agents"])
    weights = {n: float(a.get(f"weight_{n}", 1.0)) for n in names}
    res = bt.replay(
        cache["df"], bt.symbol_settings("XAUUSD"), variant,
        cache["votes"], cache["confs"], names, weights,
        float(a["consensus_threshold"]),
        dead_market_ratio=float(variant["risk"].get(
            "dead_market_atr_ratio", 0.62)),
        start=start, end=end, symbol="XAUUSD",
        timeframe=str(cache.get("timeframe") or "M15"),
        commission_per_lot=COSTS["commission_per_lot"],
        slippage_points=COSTS["slippage_points"],
        spread_floor_points=COSTS["spread_floor_points"],
        bars_history=bt.DEFAULT_BARS_HISTORY, session_allow=session_allow)
    m = bt.metrics(res["trades"], res["curve"],
                   timeframe=str(cache.get("timeframe") or "M15"),
                   start_equity=res.get("start_equity"))
    return m, res["trades"]


def bootstrap_diff(base_r, cand_r, reps: int = 5000) -> dict:
    rng = np.random.default_rng(SEED)
    b = np.asarray(base_r, dtype=float)
    c = np.asarray(cand_r, dtype=float)
    diffs = np.empty(reps)
    for k in range(reps):
        diffs[k] = (rng.choice(c, len(c), replace=True).mean()
                    - rng.choice(b, len(b), replace=True).mean())
    se = float(np.sqrt(b.var(ddof=1) / len(b) + c.var(ddof=1) / len(c)))
    diff = float(c.mean() - b.mean())
    return {"diff_r": round(diff, 4),
            "t_stat": round(diff / se, 2) if se > 0 else None,
            "ci95": [round(float(x), 4) for x in
                     np.percentile(diffs, [2.5, 97.5])]}


def monthly(trades: list[dict]) -> dict:
    if not trades:
        return {}
    df = pd.DataFrame(trades)
    df["month"] = pd.to_datetime(df["entry_time"]).dt.strftime("%Y-%m")
    g = df.groupby("month")["pnl"].agg(["size", "sum"])
    return {k: {"n": int(v["size"]), "pnl": round(float(v["sum"]), 2)}
            for k, v in g.to_dict("index").items()}


def summarise(m: dict, trades: list[dict]) -> dict:
    exits: dict[str, int] = {}
    for t in trades:
        exits[t["exit_why"]] = exits.get(t["exit_why"], 0) + 1
    rs = [t["r_multiple"] for t in trades if t.get("r_multiple") is not None]
    return {"trades": m["trades"], "win_rate_pct": m["win_rate_pct"],
            "pnl": m["pnl"], "profit_factor": m["profit_factor"],
            "expectancy_r": m.get("expectancy_r"),
            "expectancy_usd": m["expectancy_usd"],
            "max_drawdown": m["max_drawdown"], "exits": exits,
            "r_values": [float(x) for x in rs],
            "monthly": monthly(trades)}


def main() -> int:
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    dev = bt.load_signals("XAUUSD", "M15", None)
    fwd = bt.load_signals("XAUUSD", "M15", "fwd")
    h1 = bt.load_signals("XAUUSD", "H1", "h1")
    split = int(pd.to_datetime(fwd["df"]["time"])
                .searchsorted(pd.Timestamp("2026-10-27")))
    windows = [
        ("dev", dev, bt.DEFAULT_BARS_HISTORY, len(dev["df"])),
        ("holdout", fwd, split, len(fwd["df"])),
        ("h1_year", h1, bt.DEFAULT_BARS_HISTORY, len(h1["df"])),
    ]

    report = {"generated": pd.Timestamp.now("UTC").isoformat(),
              "candidate": "sessions london+overlap, tp 4.0 ATR",
              "costs": COSTS, "windows": {}}
    print(f'{"window":8s} {"variant":9s} {"n":>5s} {"win%":>6s} '
          f'{"pnl":>10s} {"pf":>5s} {"expR":>8s} {"maxDD":>9s}')
    for name, cache, start, end in windows:
        bm, btrades = replay(cache, cfg, BASE_AGENTS, None, start, end)
        cm, ctrades = replay(cache, cfg, CAND_AGENTS, LDN_OVL, start, end)
        b = summarise(bm, btrades)
        c = summarise(cm, ctrades)
        diff = bootstrap_diff(b.pop("r_values"), c.pop("r_values"))
        report["windows"][name] = {"baseline": b, "candidate": c,
                                   "bootstrap": diff}
        for label, s in (("baseline", b), ("candidate", c)):
            print(f'{name:8s} {label:9s} {s["trades"]:5d} '
                  f'{s["win_rate_pct"]:6.1f} {s["pnl"]:10.0f} '
                  f'{s["profit_factor"]:5.2f} {s["expectancy_r"]:+8.3f} '
                  f'{s["max_drawdown"]:9.0f}')
        print(f'         diff R={diff["diff_r"]:+.3f} '
              f't={diff["t_stat"]} ci95={diff["ci95"]}')

    with open(os.path.join(ROOT, "state", "candidate_check.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("\nreport -> state/candidate_check.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
