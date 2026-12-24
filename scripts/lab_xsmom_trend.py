"""Pre-registered trend-filtered cross-sectional ETF momentum lab.

The rule adds a canonical 200-day trend filter to the monthly 12-1
cross-sectional ETF momentum study:

* universe: nine US-listed asset-class ETFs (SPY, IWM, EFA, EEM, TLT, IEF,
  GLD, DBC, VNQ);
* signal at each month-end: 12-1 momentum (252-bar return skipping the most
  recent 21 bars) AND adjusted close above its 200-day simple moving average;
* long-only: top three eligible ETFs by momentum, equal weight; otherwise cash;
* execute at the next common open and hold for one month;
* charge 5 bps one-way on turnover (10 bps in the cost-stress diagnostic).

This is a new pre-registered hypothesis on a fresh 2018-2026 Yahoo holdout.
It does not import frozen strategy/agent code and does not touch the official
trial registry or ``trial1``.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lab_xsmom import (  # noqa: E402
    bootstrap_mean_ci,
    data_summary,
    file_sha256,
    load_yahoo_etf,
    momentum,
    monthly_anchors,
    parse_yahoo_etf,
    performance,
    prepare_panel,
    slice_performance,
    yearly_performance,
)

SYMBOLS = ("SPY", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC", "VNQ")
LOOKBACK = 252
SKIP = 21
TREND_WINDOW = 200
TOP_N = 3
ONE_WAY_BPS = 5.0
BOOTSTRAP_BLOCK = 6
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42

YAHOO_ETFS = {symbol: f"{symbol}.json" for symbol in SYMBOLS}


# ------------------------------------------------------------------ loading
def load_panel(raw_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    raw_dir = Path(raw_dir)
    panel = {}
    raw_files = {}
    for symbol in SYMBOLS:
        path = raw_dir / YAHOO_ETFS[symbol]
        panel[symbol] = load_yahoo_etf(path)
        raw_files[symbol] = path
    return panel, raw_files


def fetch_yahoo_etfs(out_dir: str | Path, *, start: str = "2018-01-01",
                     end: str = "2026-12-24") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered 2018-2026 holdout."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    user_agent = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36")
    period1 = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    period2 = int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp())
    paths = []
    for symbol in SYMBOLS:
        url = (f"https://query2.finance.yahoo.com/v8/finance/chart/"
               f"{urllib.parse.quote(symbol)}?period1={period1}&period2={period2}&interval=1d")
        request = urllib.request.Request(url, headers={"User-Agent": user_agent})
        raw = urllib.request.urlopen(request, timeout=60).read()
        path = out_dir / YAHOO_ETFS[symbol]
        path.write_bytes(raw)
        paths.append(path)
    return paths


# ------------------------------------------------------------------- signal
def above_trend(close: pd.Series, sig_i: int, *,
                window: int = TREND_WINDOW) -> bool | None:
    """Whether adjusted close at ``sig_i`` is above its trailing simple MA."""
    if window < 2:
        raise ValueError("trend window must be at least 2")
    if sig_i < window - 1:
        return None
    values = close.iloc[sig_i - window + 1: sig_i + 1].astype(float)
    if len(values) != window:
        return None
    array = values.to_numpy()
    if not np.all(np.isfinite(array)) or np.any(array <= 0):
        return None
    current = float(array[-1])
    average = float(array.mean())
    return bool(current > average)


def select_weights(close: pd.DataFrame, sig_i: int, *, top_n: int = TOP_N,
                   lookback: int = LOOKBACK, skip: int = SKIP,
                   trend_window: int = TREND_WINDOW) -> dict[str, float]:
    """Long-only top-N positive-momentum ETFs that also pass the trend filter."""
    if top_n < 1:
        raise ValueError("top_n must be positive")
    scores = {}
    for symbol in close.columns:
        value = momentum(close[symbol], sig_i, lookback=lookback, skip=skip)
        if value is None or value <= 0.0:
            continue
        if above_trend(close[symbol], sig_i, window=trend_window) is not True:
            continue
        scores[symbol] = value
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    selected = [symbol for symbol, _ in ranked[:top_n]]
    weights = {symbol: 0.0 for symbol in close.columns}
    if selected:
        weight = 1.0 / len(selected)
        for symbol in selected:
            weights[symbol] = weight
    return weights


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "xsmom_trend",
             top_n: int = TOP_N, lookback: int = LOOKBACK, skip: int = SKIP,
             trend_window: int = TREND_WINDOW,
             cost_bps: float = ONE_WAY_BPS) -> pd.DataFrame:
    """Run the monthly trend-filtered momentum rule or equal-weight benchmark."""
    if mode not in {"xsmom_trend", "buy_hold"}:
        raise ValueError(f"unknown mode: {mode}")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    warmup = max(lookback, trend_window - 1)
    start_t = 0
    if mode == "xsmom_trend":
        while start_t < len(anchors) and anchors[start_t] < warmup:
            start_t += 1
    if start_t >= len(anchors) - 1:
        raise ValueError("not enough history after lookback/trend warm-up")
    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    for t in range(start_t, len(anchors) - 1):
        sig_i = anchors[t]
        entry_i = sig_i + 1
        exit_i = anchors[t + 1] + 1
        if exit_i >= n:
            continue
        momentum_positive = 0
        trend_blocked = 0
        if mode == "buy_hold":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
        else:
            for symbol in symbols:
                value = momentum(close[symbol], sig_i, lookback=lookback, skip=skip)
                if value is not None and value > 0.0:
                    momentum_positive += 1
                    if above_trend(close[symbol], sig_i,
                                   window=trend_window) is not True:
                        trend_blocked += 1
            weights = select_weights(close, sig_i, top_n=top_n,
                                     lookback=lookback, skip=skip,
                                     trend_window=trend_window)
        rec = {"sig": dates[sig_i], "entry": dates[entry_i], "exit": dates[exit_i]}
        gross_return = 0.0
        turnover = 0.0
        asset_rets: dict[str, float] = {}
        for symbol in symbols:
            entry_price = float(open_[symbol].iloc[entry_i])
            exit_price = float(open_[symbol].iloc[exit_i])
            ret = exit_price / entry_price - 1.0
            asset_rets[symbol] = ret
            gross_return += weights[symbol] * ret
            turnover += abs(weights[symbol] - prev_w[symbol]) * cost_bps / 10000.0
            rec[f"{symbol}_w"] = weights[symbol]
            rec[f"{symbol}_r"] = ret
        rec["gross"] = gross_return
        rec["turnover"] = turnover
        rec["net"] = gross_return - turnover
        rec["gross_w"] = sum(abs(value) for value in weights.values())
        rec["active"] = sum(1 for value in weights.values() if abs(value) > 1e-12)
        rec["momentum_positive"] = momentum_positive
        rec["trend_blocked"] = trend_blocked
        rows.append(rec)
        if gross_return > -1.0:
            growth = 1.0 + gross_return
            prev_w = {symbol: weights[symbol] * (1.0 + asset_rets[symbol]) / growth
                      for symbol in symbols}
        else:
            prev_w = {symbol: 0.0 for symbol in symbols}
    if not rows:
        raise ValueError("simulation produced no monthly observations")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- evaluation
HOLDOUT_WINDOWS = {
    "2019-2021": ("2019-01-01", "2022-01-01"),
    "2022-2024": ("2022-01-01", "2025-01-01"),
    "2025-2026": ("2025-01-01", "2027-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = 80) -> dict:
    monthly = simulate(data, mode="xsmom_trend", top_n=TOP_N,
                       lookback=LOOKBACK, skip=SKIP,
                       trend_window=TREND_WINDOW, cost_bps=ONE_WAY_BPS)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(SYMBOLS),
            "lookback": LOOKBACK,
            "skip": SKIP,
            "trend_window": TREND_WINDOW,
            "top_n": TOP_N,
            "mode": "long_only_top_n_positive_momentum_above_200d_sma",
            "rebalance": "monthly at last common date of month; next open",
            "one_way_cost_bps": ONE_WAY_BPS,
        },
        "data": data_summary(data, raw_files),
        "first_signal": str(monthly["sig"].min().date()),
        "last_exit": str(monthly["exit"].max().date()),
        "months": int(len(monthly)),
        "metrics": performance(monthly["net"]),
        "gross_metrics": performance(monthly["gross"]),
        "slices": slice_performance(monthly, windows or HOLDOUT_WINDOWS),
        "yearly": yearly_performance(monthly),
        "bootstrap": bootstrap_mean_ci(monthly["net"], block=BOOTSTRAP_BLOCK,
                                       resamples=BOOTSTRAP_RESAMPLES,
                                       seed=BOOTSTRAP_SEED),
        "costs": {
            "avg_turnover_month_pct": round(float(monthly["turnover"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(monthly["gross_w"].mean()), 3),
            "cash_months": int((monthly["active"] == 0).sum()),
            "avg_active_assets": round(float(monthly["active"].mean()), 2),
            "avg_momentum_positive": round(float(monthly["momentum_positive"].mean()), 2),
            "avg_trend_blocked": round(float(monthly["trend_blocked"].mean()), 2),
        },
        "per_symbol_gross": {},
    }
    for symbol in data:
        contribution = monthly[f"{symbol}_w"] * monthly[f"{symbol}_r"]
        summary["per_symbol_gross"][symbol] = {
            "avg_weight": round(float(monthly[f"{symbol}_w"].mean()), 3),
            "gross_contribution_ann_pct": round(float(contribution.mean()) * 12.0 * 100.0, 2),
            "gross_sharpe": round(float(contribution.mean() / contribution.std(ddof=1) * math.sqrt(12.0)), 2)
            if contribution.std(ddof=1) > 0 else 0.0,
        }
    cost_x2 = simulate(data, mode="xsmom_trend", top_n=TOP_N,
                       lookback=LOOKBACK, skip=SKIP, trend_window=TREND_WINDOW,
                       cost_bps=2.0 * ONE_WAY_BPS)
    summary["cost_x2"] = performance(cost_x2["net"])
    buy_hold = simulate(data, mode="buy_hold")
    same_window = buy_hold[(buy_hold["entry"] >= monthly["entry"].min()) &
                           (buy_hold["entry"] <= monthly["entry"].max())]
    summary["buy_hold_same_window"] = performance(same_window["net"])
    gates = {
        "min_months": {"threshold": min_months, "value": int(len(monthly)),
                       "passed": bool(len(monthly) >= min_months)},
        "positive_cagr": {"threshold": 0.0,
                          "value": summary["metrics"]["cagr_pct"],
                          "passed": bool(summary["metrics"]["cagr_pct"] > 0)},
        "sharpe_ge_0_50": {"threshold": 0.50,
                           "value": summary["metrics"]["sharpe"],
                           "passed": bool(summary["metrics"]["sharpe"] >= 0.50)},
        "t_stat_ge_2": {"threshold": 2.0,
                        "value": summary["metrics"]["t_stat"],
                        "passed": bool(summary["metrics"]["t_stat"] >= 2.0)},
        "bootstrap_ci_low_gt_0": {"threshold": 0.0,
                                  "value": summary["bootstrap"]["ci_low_month_pct"],
                                  "passed": bool(summary["bootstrap"]["ci_low_month_pct"] > 0)},
        "max_drawdown_le_20": {"threshold": -20.0,
                               "value": summary["metrics"]["max_drawdown_pct"],
                               "passed": bool(summary["metrics"]["max_drawdown_pct"] >= -20.0)},
        "positive_subperiods_ge_2": {
            "threshold": 2,
            "value": sum(1 for item in summary["slices"].values() if item.get("cagr_pct", 0) > 0),
            "passed": bool(sum(1 for item in summary["slices"].values()
                               if item.get("cagr_pct", 0) > 0) >= 2),
        },
        "cost_x2_positive": {"threshold": 0.0,
                             "value": summary["cost_x2"]["cagr_pct"],
                             "passed": bool(summary["cost_x2"]["cagr_pct"] > 0)},
        "beats_buy_hold_sharpe": {
            "threshold": summary["buy_hold_same_window"]["sharpe"],
            "value": summary["metrics"]["sharpe"],
            "passed": bool(summary["metrics"]["sharpe"] > summary["buy_hold_same_window"]["sharpe"]),
        },
        "drawdown_better_than_buy_hold": {
            "threshold": summary["buy_hold_same_window"]["max_drawdown_pct"],
            "value": summary["metrics"]["max_drawdown_pct"],
            "passed": bool(summary["metrics"]["max_drawdown_pct"] >=
                           summary["buy_hold_same_window"]["max_drawdown_pct"]),
        },
    }
    summary["gates"] = gates
    summary["all_gates_passed"] = all(item["passed"] for item in gates.values())
    return summary


def print_summary(summary: dict) -> None:
    metrics = summary["metrics"]
    print(f"{summary['label']}: months={summary['months']} "
          f"signal={summary['first_signal']}..{summary['last_exit']}")
    print(f"  net CAGR={metrics['cagr_pct']:.2f}% vol={metrics['vol_ann_pct']:.2f}% "
          f"Sharpe={metrics['sharpe']:.3f} t={metrics['t_stat']:.2f} "
          f"maxDD={metrics['max_drawdown_pct']:.1f}% win={metrics['win_rate_pct']:.1f}%")
    boot = summary["bootstrap"]
    print(f"  bootstrap 95% mean-month CI: "
          f"[{boot['ci_low_month_pct']:.4f}%, {boot['ci_high_month_pct']:.4f}%] "
          f"ann [{boot['ci_low_ann_pct']:.2f}%, {boot['ci_high_ann_pct']:.2f}%]")
    print(f"  costs: turnover={summary['costs']['avg_turnover_month_pct']:.4f}%/mo "
          f"gross-w={summary['costs']['avg_gross_weight']:.2f} "
          f"cash-months={summary['costs']['cash_months']} "
          f"trend-blocked={summary['costs']['avg_trend_blocked']:.2f}")
    print(f"  cost-x2 CAGR={summary['cost_x2']['cagr_pct']:.2f}% "
          f"Sharpe={summary['cost_x2']['sharpe']:.3f}")
    bh = summary["buy_hold_same_window"]
    print(f"  buy&hold same window: CAGR={bh['cagr_pct']:.2f}% vol={bh['vol_ann_pct']:.2f}% "
          f"Sharpe={bh['sharpe']:.3f} maxDD={bh['max_drawdown_pct']:.1f}%")
    print("  slices:")
    for label, item in summary["slices"].items():
        print(f"    {label}: CAGR={item.get('cagr_pct')}% Sharpe={item.get('sharpe')} "
              f"maxDD={item.get('max_drawdown_pct')}% n={item.get('n')}")
    print("  gates:")
    for name, gate in summary["gates"].items():
        print(f"    {'PASS' if gate['passed'] else 'FAIL'} {name}: value={gate['value']} "
              f"threshold={gate['threshold']}")
    print(f"  ALL GATES PASSED: {summary['all_gates_passed']}")


def _write_json(payload: dict, out: str | None) -> None:
    text = json.dumps(payload, indent=2, sort_keys=False, default=str)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}")
    else:
        print(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Trend-filtered cross-sectional ETF momentum lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_xsmom_trend/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2018-2026 ETF holdout")
    hold.add_argument("--raw-dir", default="state/lab_xsmom_trend/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_xsmom_trend/raw")
    args = parser.parse_args(argv)
    if args.command == "fetch-holdout":
        paths = fetch_yahoo_etfs(args.out_dir)
        print("\n".join(str(path) for path in paths))
        return 0
    if args.command == "coverage":
        panel, raw_files = load_panel(args.raw_dir)
        summary = data_summary(panel, raw_files)
        _write_json(summary, args.out)
        return 0
    panel, raw_files = load_panel(args.raw_dir)
    summary = evaluate(panel, label="holdout_2018_2026_yahoo_xsmom_trend",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_months=80)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
