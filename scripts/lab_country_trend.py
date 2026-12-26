"""Pre-registered volatility-scaled country-ETF trend lab (non-frozen utility).

The rule is deliberately small:

* universe: twelve developed-country ETFs ex-US (EWA, EWC, EWG, EWH, EWI,
  EWJ, EWL, EWN, EWQ, EWP, EWS, EWU);
* signal at each month-end: 12-1 momentum (252-bar total return skipping the
  most recent 21 bars) must be positive and the adjusted close must be above
  its 200-day simple moving average;
* all eligible ETFs receive equal weight, then the whole risky book is scaled
  by ``min(1, 10% / trailing 63-day equal-weight portfolio volatility)``; no
  leverage above 1.0, remainder in cash earning 0%;
* execute at the next common open and hold for one month;
* charge a one-way ETF cost of 10 bps on turnover.

This is a risk-managed, long-only trend-following hypothesis on a fresh
developed-country ETF universe.  The 2026-12-26 pre-registration lives in
``docs/reports/country-trend-preregistration-2026-12-26.md``.  It does not
import frozen strategy/agent code, does not read ``config.json`` or the trial
registry, and never touches ``trial1``.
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

SYMBOLS = (
    "EWA",  # Australia
    "EWC",  # Canada
    "EWG",  # Germany
    "EWH",  # Hong Kong
    "EWI",  # Italy
    "EWJ",  # Japan
    "EWL",  # Switzerland
    "EWN",  # Netherlands
    "EWQ",  # France
    "EWP",  # Spain
    "EWS",  # Singapore
    "EWU",  # United Kingdom
)
LOOKBACK = 252
SKIP = 21
TREND_WINDOW = 200
VOL_WINDOW = 63
TARGET_VOL = 0.10
MAX_LEVERAGE = 1.0
ONE_WAY_BPS = 10.0
BOOTSTRAP_BLOCK = 6
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42
HOLDOUT_START = pd.Timestamp("2001-01-01")
WARMUP = max(LOOKBACK, TREND_WINDOW - 1, VOL_WINDOW)

YAHOO_ETFS = {symbol: f"{symbol}.json" for symbol in SYMBOLS}


# ------------------------------------------------------------------ loading
def load_panel(raw_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    """Load the pre-registered raw Yahoo JSON files."""
    raw_dir = Path(raw_dir)
    panel = {}
    raw_files = {}
    for symbol in SYMBOLS:
        path = raw_dir / YAHOO_ETFS[symbol]
        panel[symbol] = load_yahoo_etf(path)
        raw_files[symbol] = path
    return panel, raw_files


def fetch_yahoo_etfs(out_dir: str | Path, *, start: str = "1995-01-01",
                     end: str = "2026-12-27") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered country universe."""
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
def momentum(close: pd.Series, sig_i: int, *, lookback: int = LOOKBACK,
             skip: int = SKIP) -> float | None:
    """12-1 momentum: total return from ``lookback`` bars ago to ``skip`` ago."""
    j = sig_i - lookback
    k = sig_i - skip
    if j < 0 or k < 0 or k <= j:
        return None
    p0 = float(close.iloc[j])
    p1 = float(close.iloc[k])
    if not (math.isfinite(p0) and math.isfinite(p1) and p0 > 0 and p1 > 0):
        return None
    return p1 / p0 - 1.0


def above_trend(close: pd.Series, sig_i: int, *,
                trend_window: int = TREND_WINDOW) -> bool:
    """True when the signal-date close is strictly above its trailing SMA."""
    if trend_window < 2 or sig_i < trend_window - 1:
        return False
    values = close.iloc[sig_i - trend_window + 1:sig_i + 1]
    if len(values) != trend_window:
        return False
    numeric = pd.to_numeric(values, errors="coerce")
    if not np.isfinite(numeric).all():
        return False
    sma = float(numeric.mean())
    price = float(close.iloc[sig_i])
    return bool(math.isfinite(price) and math.isfinite(sma) and price > sma)


def portfolio_realized_vol(close: pd.DataFrame, selected: list[str], sig_i: int,
                           *, vol_window: int = VOL_WINDOW) -> float | None:
    """Annualized trailing volatility of an equal-weight selected-ETF book."""
    if not selected or vol_window < 2 or sig_i < vol_window:
        return None
    returns = close.pct_change()
    window = returns[selected].iloc[sig_i - vol_window + 1:sig_i + 1]
    if len(window) != vol_window:
        return None
    values = window.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        return None
    portfolio_returns = values.mean(axis=1)
    sd = float(np.std(portfolio_returns, ddof=1))
    if not math.isfinite(sd) or sd <= 0:
        return None
    return sd * math.sqrt(252.0)


def select_weights(close: pd.DataFrame, sig_i: int, *, lookback: int = LOOKBACK,
                   skip: int = SKIP, trend_window: int = TREND_WINDOW,
                   vol_window: int = VOL_WINDOW, target_vol: float = TARGET_VOL,
                   max_leverage: float = MAX_LEVERAGE) -> tuple[dict[str, float], dict]:
    """Risk-managed long-only country ETF weights at a signal date."""
    if target_vol <= 0:
        raise ValueError("target_vol must be positive")
    if max_leverage <= 0:
        raise ValueError("max_leverage must be positive")
    eligible = []
    for symbol in close.columns:
        value = momentum(close[symbol], sig_i, lookback=lookback, skip=skip)
        if (value is not None and value > 0.0
                and above_trend(close[symbol], sig_i, trend_window=trend_window)):
            eligible.append(symbol)
    weights = {symbol: 0.0 for symbol in close.columns}
    if not eligible:
        return weights, {"eligible": 0, "ex_ante_vol_ann": None, "scale": 0.0}
    sigma = portfolio_realized_vol(close, eligible, sig_i, vol_window=vol_window)
    if sigma is None:
        return weights, {"eligible": len(eligible), "ex_ante_vol_ann": None,
                         "scale": 0.0}
    scale = min(max_leverage, target_vol / sigma)
    if not math.isfinite(scale) or scale <= 0:
        return weights, {"eligible": len(eligible), "ex_ante_vol_ann": sigma,
                         "scale": 0.0}
    base = 1.0 / len(eligible)
    for symbol in eligible:
        weights[symbol] = base * scale
    return weights, {"eligible": len(eligible), "ex_ante_vol_ann": sigma,
                     "scale": scale}


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "primary",
             cost_bps: float = ONE_WAY_BPS, start_date=HOLDOUT_START,
             lookback: int = LOOKBACK, skip: int = SKIP,
             trend_window: int = TREND_WINDOW, vol_window: int = VOL_WINDOW,
             target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> pd.DataFrame:
    """Run the monthly risk-managed trend rule or equal-weight benchmark.

    ``mode`` is ``primary`` (pre-registered rule) or ``benchmark`` (equal
    weight monthly-rebalanced buy-and-hold basket of all twelve ETFs).  Turnover
    is charged against end-of-month drifted weights, then the book is reset to
    the target on the next open.
    """
    if mode not in {"primary", "benchmark"}:
        raise ValueError(f"unknown mode: {mode}")
    if cost_bps < 0:
        raise ValueError("cost_bps must be non-negative")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    start_ts = pd.Timestamp(start_date)
    warmup = WARMUP
    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    for t in range(len(anchors) - 1):
        sig_i = anchors[t]
        entry_i = sig_i + 1
        exit_i = anchors[t + 1] + 1
        if entry_i >= n or exit_i >= n:
            continue
        if dates[entry_i] < start_ts:
            continue
        if sig_i < warmup:
            continue
        if mode == "benchmark":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
            signal_info = {"eligible": len(symbols), "ex_ante_vol_ann": None,
                           "scale": 1.0}
        else:
            weights, signal_info = select_weights(
                close, sig_i, lookback=lookback, skip=skip,
                trend_window=trend_window, vol_window=vol_window,
                target_vol=target_vol, max_leverage=max_leverage)
        rec = {
            "sig": dates[sig_i],
            "entry": dates[entry_i],
            "exit": dates[exit_i],
            "ex_ante_vol_ann": signal_info["ex_ante_vol_ann"],
            "scale": signal_info["scale"],
            "eligible": signal_info["eligible"],
        }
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
    "2001-2008": ("2001-01-01", "2009-01-01"),
    "2009-2017": ("2009-01-01", "2018-01-01"),
    "2018-2026": ("2018-01-01", "2027-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = 180, start_date=HOLDOUT_START,
             cost_bps: float = ONE_WAY_BPS, lookback: int = LOOKBACK,
             skip: int = SKIP, trend_window: int = TREND_WINDOW,
             vol_window: int = VOL_WINDOW, target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> dict:
    monthly = simulate(data, mode="primary", cost_bps=cost_bps,
                       start_date=start_date, lookback=lookback, skip=skip,
                       trend_window=trend_window, vol_window=vol_window,
                       target_vol=target_vol, max_leverage=max_leverage)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(SYMBOLS) if len(data) == len(SYMBOLS) else list(data),
            "mode": "long_only_vol_scaled_12_1_momentum_above_200d_sma",
            "lookback": lookback,
            "skip": skip,
            "trend_window": trend_window,
            "vol_window": vol_window,
            "target_vol_ann_pct": round(target_vol * 100.0, 2),
            "max_leverage": max_leverage,
            "start_date": str(pd.Timestamp(start_date).date()),
            "rebalance": "monthly at last common date of month; next open",
            "one_way_cost_bps": cost_bps,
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
            "avg_scale": round(float(monthly["scale"].mean()), 3),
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
    # Cost stress and benchmarks on the exact same monthly window.
    cost_x2 = simulate(data, mode="primary", cost_bps=2.0 * cost_bps,
                       start_date=start_date, lookback=lookback, skip=skip,
                       trend_window=trend_window, vol_window=vol_window,
                       target_vol=target_vol, max_leverage=max_leverage)
    summary["cost_x2"] = performance(cost_x2["net"])
    benchmark = simulate(data, mode="benchmark", cost_bps=cost_bps,
                         start_date=start_date)
    if (len(benchmark) != len(monthly)
            or not (benchmark["entry"].to_numpy() == monthly["entry"].to_numpy()).all()):
        raise ValueError("benchmark months do not align with primary rule")
    summary["benchmark_same_window"] = performance(benchmark["net"])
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
        "beats_benchmark_sharpe": {
            "threshold": summary["benchmark_same_window"]["sharpe"],
            "value": summary["metrics"]["sharpe"],
            "passed": bool(summary["metrics"]["sharpe"] > summary["benchmark_same_window"]["sharpe"]),
        },
        "drawdown_better_than_benchmark": {
            "threshold": summary["benchmark_same_window"]["max_drawdown_pct"],
            "value": summary["metrics"]["max_drawdown_pct"],
            "passed": bool(summary["metrics"]["max_drawdown_pct"] >=
                           summary["benchmark_same_window"]["max_drawdown_pct"]),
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
          f"cash-months={summary['costs']['cash_months']}")
    print(f"  cost-x2 CAGR={summary['cost_x2']['cagr_pct']:.2f}% "
          f"Sharpe={summary['cost_x2']['sharpe']:.3f}")
    bh = summary["benchmark_same_window"]
    print(f"  equal-weight benchmark same window: CAGR={bh['cagr_pct']:.2f}% "
          f"vol={bh['vol_ann_pct']:.2f}% Sharpe={bh['sharpe']:.3f} "
          f"maxDD={bh['max_drawdown_pct']:.1f}%")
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
    parser = argparse.ArgumentParser(description="Volatility-scaled country ETF trend lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_country_trend/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2001-2026 country ETF holdout")
    hold.add_argument("--raw-dir", default="state/lab_country_trend/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo country ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_country_trend/raw")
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
    summary = evaluate(panel, label="holdout_2001_2026_yahoo_developed_country_etfs",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_months=180)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
