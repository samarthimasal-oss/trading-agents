"""Pre-registered low-volatility sector rotation lab (non-frozen utility).

The rule is deliberately small:

* universe: nine US sector SPDR ETFs (XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV,
  XLY);
* signal at each month-end: trailing 252-day realized volatility of daily
  total returns;
* long-only: hold the three lowest-volatility sectors, equal weight;
* execute at the next common open and hold for one month;
* charge a one-way ETF cost in basis points on turnover.

This is a risk-based, non-momentum hypothesis (the low-volatility / defensive
anomaly).  The 2026-12-22 pre-registration lives in
``docs/reports/lowvol-sector-preregistration-2026-12-22.md``.  It does not
import frozen strategy/agent code and does not touch the official trial
registry.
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
    monthly_anchors,
    panel_sha256,
    parse_yahoo_etf,
    performance,
    prepare_panel,
    slice_performance,
    yearly_performance,
)

SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
VOL_WINDOW = 252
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


def fetch_yahoo_etfs(out_dir: str | Path, *, start: str = "1999-01-01",
                     end: str = "2018-01-01") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered sector universe."""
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
def realized_vol(close: pd.DataFrame, *, window: int = VOL_WINDOW) -> pd.DataFrame:
    """Annualized trailing realized volatility of daily total returns."""
    returns = close.pct_change()
    return returns.rolling(window).std() * math.sqrt(252.0)


def select_weights(rv: pd.DataFrame, sig_i: int, *, top_n: int = TOP_N) -> dict[str, float]:
    """Long-only equal-weight book of the lowest-volatility sectors."""
    if top_n < 1:
        raise ValueError("top_n must be positive")
    scores = []
    for symbol in rv.columns:
        value = float(rv[symbol].iloc[sig_i])
        if math.isfinite(value) and value > 0:
            scores.append((symbol, value))
    ranked = sorted(scores, key=lambda item: (item[1], item[0]))
    selected = [symbol for symbol, _ in ranked[:top_n]]
    weights = {symbol: 0.0 for symbol in rv.columns}
    if selected:
        weight = 1.0 / len(selected)
        for symbol in selected:
            weights[symbol] = weight
    return weights


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "lowvol",
             top_n: int = TOP_N, vol_window: int = VOL_WINDOW,
             cost_bps: float = ONE_WAY_BPS) -> pd.DataFrame:
    """Run the monthly low-volatility rotation or equal-weight benchmark."""
    if mode not in {"lowvol", "buy_hold"}:
        raise ValueError(f"unknown mode: {mode}")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    rv = realized_vol(close, window=vol_window) if mode == "lowvol" else None
    if mode == "lowvol":
        start_t = 0
        while start_t < len(anchors) and anchors[start_t] < vol_window:
            start_t += 1
    else:
        start_t = 0
    if start_t >= len(anchors) - 1:
        raise ValueError("not enough history after volatility warm-up")
    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    for t in range(start_t, len(anchors) - 1):
        sig_i = anchors[t]
        entry_i = sig_i + 1
        exit_i = anchors[t + 1] + 1
        if exit_i >= n:
            continue
        if mode == "buy_hold":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
        else:
            weights = select_weights(rv, sig_i, top_n=top_n)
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
    "2000-2005": ("2000-01-01", "2006-01-01"),
    "2006-2011": ("2006-01-01", "2012-01-01"),
    "2012-2017": ("2012-01-01", "2018-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = 180) -> dict:
    monthly = simulate(data, mode="lowvol", top_n=TOP_N,
                       vol_window=VOL_WINDOW, cost_bps=ONE_WAY_BPS)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(SYMBOLS),
            "vol_window": VOL_WINDOW,
            "top_n": TOP_N,
            "mode": "long_only_lowest_volatility_top_n",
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
    cost_x2 = simulate(data, mode="lowvol", top_n=TOP_N,
                       vol_window=VOL_WINDOW, cost_bps=2.0 * ONE_WAY_BPS)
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
        "max_drawdown_le_30": {"threshold": -30.0,
                               "value": summary["metrics"]["max_drawdown_pct"],
                               "passed": bool(summary["metrics"]["max_drawdown_pct"] >= -30.0)},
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
    print(f"  costs: drag={summary['costs']['avg_turnover_month_pct']:.4f}%/mo "
          f"gross-w={summary['costs']['avg_gross_weight']:.2f} "
          f"cash-months={summary['costs']['cash_months']}")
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
    parser = argparse.ArgumentParser(description="Low-volatility sector rotation lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_lowvol/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2000-2017 sector holdout")
    hold.add_argument("--raw-dir", default="state/lab_lowvol/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo sector ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_lowvol/raw")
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
    summary = evaluate(panel, label="holdout_2000_2017_yahoo_sector_lowvol",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_months=180)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
