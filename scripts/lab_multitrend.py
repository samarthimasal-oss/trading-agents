"""Pre-registered multi-asset long-short ETF trend lab (non-frozen utility).

The rule is a deliberately simple, causal implementation of the diversified
trend-following idea in the primary literature:

* universe: 25 fresh US-listed ETFs not used in any prior project lab
  (credit/rates, real assets, US industries, broad equity styles);
* signal at each month-end: average of the signs of the 21-, 63- and
  252-trading-day total returns (1-, 3- and 12-month time-series momentum);
* long assets with positive average trend, short assets with negative average
  trend;
* each asset is risk-weighted by inverse trailing 63-day volatility; the
  book is normalized to one unit of gross risk and then scaled by
  ``min(1.0, 10% / ex-ante portfolio volatility)``, so gross exposure never
  exceeds 100%;
* execute at the next common open and hold for one month;
* charge 10 bps one-way on turnover and 50 bps per year on short notional as
  borrow cost (doubled to 20 bps and 100 bps in cost stress).

The 2026-12-26 pre-registration lives in
``docs/reports/multitrend-preregistration-2026-12-26.md``.  This module does
not import frozen strategy/agent code, does not read ``config.json`` or the
trial registry, and never touches ``trial1``.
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
    load_yahoo_etf,
    monthly_anchors,
    performance,
    prepare_panel,
    slice_performance,
    yearly_performance,
)

SYMBOLS = (
    # fixed income / credit / rates
    "LQD",   # US investment-grade corporate bonds
    "HYG",   # US high-yield corporate bonds
    "EMB",   # USD emerging-market sovereign bonds
    "TIP",   # US TIPS
    "MUB",   # US municipal bonds
    "MBB",   # US agency mortgage-backed securities
    # real assets
    "RWX",   # international real estate
    "IGF",   # global infrastructure
    "GII",   # global infrastructure
    # US industries
    "XBI",   # biotech
    "XOP",   # oil and gas exploration/production
    "KRE",   # regional banks
    "ITB",   # homebuilders
    "SMH",   # semiconductors
    "XME",   # metals and mining
    "XRT",   # retail
    "IYT",   # transportation
    "ITA",   # aerospace and defense
    "XPH",   # pharmaceuticals
    # broad equity styles / regions
    "QQQ",   # Nasdaq-100
    "IWF",   # US large-cap growth
    "IWD",   # US large-cap value
    "IJR",   # US small-cap
    "VEA",   # developed ex-US large-cap
    "VWO",   # emerging markets
)
LOOKBACKS = (21, 63, 252)
VOL_WINDOW = 63
TARGET_VOL = 0.10
MAX_LEVERAGE = 1.0
ONE_WAY_BPS = 10.0
BORROW_BPS = 50.0
BOOTSTRAP_BLOCK = 6
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42
HOLDOUT_START = pd.Timestamp("2009-01-01")
WARMUP = max(LOOKBACKS)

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


def fetch_yahoo_etfs(out_dir: str | Path, *, start: str = "1990-01-01",
                     end: str = "2026-12-27") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered ETF universe."""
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
        raw = urllib.request.urlopen(request, timeout=90).read()
        path = out_dir / YAHOO_ETFS[symbol]
        path.write_bytes(raw)
        paths.append(path)
        time.sleep(0.25)
    return paths


# ------------------------------------------------------------------- signal
def lookback_return(close: pd.Series, sig_i: int, lookback: int) -> float | None:
    """Total return over the ``lookback`` trading days ending at ``sig_i``."""
    if lookback <= 0 or sig_i < lookback:
        return None
    p0 = float(close.iloc[sig_i - lookback])
    p1 = float(close.iloc[sig_i])
    if not (math.isfinite(p0) and math.isfinite(p1) and p0 > 0 and p1 > 0):
        return None
    return p1 / p0 - 1.0


def trend_score(close: pd.Series, sig_i: int,
                lookbacks: tuple[int, ...] = LOOKBACKS) -> float | None:
    """Average sign of the fixed-lookback total returns; None if incomplete."""
    total = 0.0
    for lookback in lookbacks:
        value = lookback_return(close, sig_i, lookback)
        if value is None:
            return None
        if value > 0.0:
            total += 1.0
        elif value < 0.0:
            total -= 1.0
    return total / len(lookbacks)


def asset_vol(close: pd.Series, sig_i: int, *,
              vol_window: int = VOL_WINDOW) -> float | None:
    """Annualized trailing sample volatility of daily returns ending at ``sig_i``."""
    if vol_window < 2 or sig_i < vol_window:
        return None
    window = close.iloc[sig_i - vol_window:sig_i + 1].pct_change().dropna()
    if len(window) != vol_window:
        return None
    values = window.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        return None
    sd = float(np.std(values, ddof=1))
    if not math.isfinite(sd) or sd <= 0:
        return None
    return sd * math.sqrt(252.0)


def select_weights(close: pd.DataFrame, sig_i: int, *,
                   lookbacks: tuple[int, ...] = LOOKBACKS,
                   vol_window: int = VOL_WINDOW,
                   target_vol: float = TARGET_VOL,
                   max_leverage: float = MAX_LEVERAGE) -> tuple[dict[str, float], dict]:
    """Long-short inverse-volatility trend weights with a volatility cap."""
    if target_vol <= 0:
        raise ValueError("target_vol must be positive")
    if max_leverage <= 0:
        raise ValueError("max_leverage must be positive")
    signals: dict[str, float] = {}
    vols: dict[str, float] = {}
    for symbol in close.columns:
        score = trend_score(close[symbol], sig_i, lookbacks=lookbacks)
        if score is None:
            continue
        vol = asset_vol(close[symbol], sig_i, vol_window=vol_window)
        if vol is None or not math.isfinite(vol) or vol <= 0:
            continue
        signals[symbol] = score
        vols[symbol] = vol
    weights = {symbol: 0.0 for symbol in close.columns}
    if not signals:
        return weights, {"eligible": 0, "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    raw = {symbol: signals[symbol] / vols[symbol] for symbol in signals}
    gross_raw = sum(abs(value) for value in raw.values())
    if not math.isfinite(gross_raw) or gross_raw <= 0:
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    raw = {symbol: value / gross_raw for symbol, value in raw.items()}
    if sig_i < vol_window:
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    window = close.pct_change().iloc[sig_i - vol_window + 1:sig_i + 1]
    if len(window) != vol_window:
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    subset = window[list(raw)]
    values = subset.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    portfolio = values @ np.array([raw[symbol] for symbol in subset.columns], dtype=float)
    sd = float(np.std(portfolio, ddof=1))
    if not math.isfinite(sd) or sd <= 0:
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": None, "scale": 0.0}
    sigma = sd * math.sqrt(252.0)
    scale = min(max_leverage, target_vol / sigma)
    if not math.isfinite(scale) or scale <= 0:
        return weights, {"eligible": len(signals), "long_count": 0, "short_count": 0,
                         "ex_ante_vol_ann": sigma, "scale": 0.0}
    for symbol, value in raw.items():
        weights[symbol] = value * scale
    long_count = sum(1 for value in weights.values() if value > 0)
    short_count = sum(1 for value in weights.values() if value < 0)
    return weights, {
        "eligible": len(signals),
        "long_count": long_count,
        "short_count": short_count,
        "ex_ante_vol_ann": sigma,
        "scale": scale,
    }


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "primary",
             cost_bps: float = ONE_WAY_BPS, borrow_bps: float = BORROW_BPS,
             start_date=HOLDOUT_START,
             lookbacks: tuple[int, ...] = LOOKBACKS,
             vol_window: int = VOL_WINDOW,
             target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> pd.DataFrame:
    """Run the monthly long-short trend rule or equal-weight benchmark.

    ``mode`` is ``primary`` (pre-registered rule) or ``benchmark`` (equal
    weight monthly-rebalanced long-only basket of all instruments).  Trading
    costs are charged against end-of-month drifted weights; short borrow cost
    accrues on short notional over the holding period.
    """
    if mode not in {"primary", "benchmark"}:
        raise ValueError(f"unknown mode: {mode}")
    if cost_bps < 0 or borrow_bps < 0:
        raise ValueError("cost_bps and borrow_bps must be non-negative")
    if target_vol <= 0:
        raise ValueError("target_vol must be positive")
    if max_leverage <= 0:
        raise ValueError("max_leverage must be positive")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    start_ts = pd.Timestamp(start_date)
    warmup = max(lookbacks)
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
            signal_info = {"eligible": len(symbols), "long_count": len(symbols),
                           "short_count": 0, "ex_ante_vol_ann": None, "scale": 1.0}
        else:
            weights, signal_info = select_weights(
                close, sig_i, lookbacks=lookbacks, vol_window=vol_window,
                target_vol=target_vol, max_leverage=max_leverage)
        rec = {
            "sig": dates[sig_i],
            "entry": dates[entry_i],
            "exit": dates[exit_i],
            "holding_days": int(exit_i - entry_i),
            "eligible": signal_info["eligible"],
            "long_count": signal_info["long_count"],
            "short_count": signal_info["short_count"],
            "ex_ante_vol_ann": signal_info["ex_ante_vol_ann"],
            "scale": signal_info["scale"],
        }
        gross_return = 0.0
        turnover_cost = 0.0
        borrow_cost = 0.0
        asset_rets: dict[str, float] = {}
        holding_days = int(exit_i - entry_i)
        for symbol in symbols:
            entry_price = float(open_[symbol].iloc[entry_i])
            exit_price = float(open_[symbol].iloc[exit_i])
            ret = exit_price / entry_price - 1.0
            asset_rets[symbol] = ret
            gross_return += weights[symbol] * ret
            turnover_cost += abs(weights[symbol] - prev_w[symbol]) * cost_bps / 10000.0
            if weights[symbol] < 0:
                borrow_cost += ((-weights[symbol]) * (borrow_bps / 10000.0)
                                * holding_days / 252.0)
            rec[f"{symbol}_w"] = weights[symbol]
            rec[f"{symbol}_r"] = ret
        total_cost = turnover_cost + borrow_cost
        rec["gross"] = gross_return
        rec["turnover"] = turnover_cost
        rec["borrow"] = borrow_cost
        rec["cost"] = total_cost
        rec["net"] = gross_return - total_cost
        rec["gross_w"] = sum(abs(value) for value in weights.values())
        rec["long_w"] = sum(value for value in weights.values() if value > 0)
        rec["short_w"] = sum(-value for value in weights.values() if value < 0)
        rec["net_w"] = sum(weights.values())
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
    "2009-2014": ("2009-01-01", "2015-01-01"),
    "2015-2020": ("2015-01-01", "2021-01-01"),
    "2021-2026": ("2021-01-01", "2027-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = 180, start_date=HOLDOUT_START,
             cost_bps: float = ONE_WAY_BPS, borrow_bps: float = BORROW_BPS,
             lookbacks: tuple[int, ...] = LOOKBACKS,
             vol_window: int = VOL_WINDOW,
             target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> dict:
    monthly = simulate(
        data, mode="primary", cost_bps=cost_bps, borrow_bps=borrow_bps,
        start_date=start_date, lookbacks=lookbacks, vol_window=vol_window,
        target_vol=target_vol, max_leverage=max_leverage)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(data),
            "mode": "long_short_inverse_vol_multi_horizon_tsmom",
            "lookbacks_trading_days": list(lookbacks),
            "vol_window": vol_window,
            "target_vol_ann_pct": round(target_vol * 100.0, 2),
            "max_leverage": max_leverage,
            "start_date": str(pd.Timestamp(start_date).date()),
            "rebalance": "monthly at last common date of month; next open",
            "one_way_cost_bps": cost_bps,
            "short_borrow_bps_ann": borrow_bps,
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
            "avg_turnover_cost_month_pct": round(float(monthly["turnover"].mean()) * 100.0, 4),
            "avg_borrow_cost_month_pct": round(float(monthly["borrow"].mean()) * 100.0, 4),
            "avg_cost_drag_month_pct": round(float(monthly["cost"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(monthly["gross_w"].mean()), 3),
            "avg_long_weight": round(float(monthly["long_w"].mean()), 3),
            "avg_short_weight": round(float(monthly["short_w"].mean()), 3),
            "avg_net_weight": round(float(monthly["net_w"].mean()), 3),
            "cash_months": int((monthly["active"] == 0).sum()),
            "avg_active_assets": round(float(monthly["active"].mean()), 2),
            "avg_long_count": round(float(monthly["long_count"].mean()), 2),
            "avg_short_count": round(float(monthly["short_count"].mean()), 2),
            "avg_scale": round(float(monthly["scale"].mean()), 3),
            "avg_holding_days": round(float(monthly["holding_days"].mean()), 2),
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
    cost_x2 = simulate(
        data, mode="primary", cost_bps=2.0 * cost_bps, borrow_bps=2.0 * borrow_bps,
        start_date=start_date, lookbacks=lookbacks, vol_window=vol_window,
        target_vol=target_vol, max_leverage=max_leverage)
    summary["cost_x2"] = performance(cost_x2["net"])
    summary["cost_x2_costs"] = {
        "avg_cost_drag_month_pct": round(float(cost_x2["cost"].mean()) * 100.0, 4),
        "avg_borrow_cost_month_pct": round(float(cost_x2["borrow"].mean()) * 100.0, 4),
    }
    benchmark = simulate(
        data, mode="benchmark", cost_bps=cost_bps, borrow_bps=0.0,
        start_date=start_date, lookbacks=lookbacks, vol_window=vol_window,
        target_vol=target_vol, max_leverage=max_leverage)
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
        "max_drawdown_le_20": {"threshold": -20.0,
                               "value": summary["metrics"]["max_drawdown_pct"],
                               "passed": bool(summary["metrics"]["max_drawdown_pct"] >= -20.0)},
        "cost_x2_positive": {"threshold": 0.0,
                             "value": summary["cost_x2"]["cagr_pct"],
                             "passed": bool(summary["cost_x2"]["cagr_pct"] > 0)},
        "beats_benchmark_sharpe": {
            "threshold": summary["benchmark_same_window"]["sharpe"],
            "value": summary["metrics"]["sharpe"],
            "passed": bool(summary["metrics"]["sharpe"] > summary["benchmark_same_window"]["sharpe"]),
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
    cost = summary["costs"]
    print(f"  costs: turnover={cost['avg_turnover_cost_month_pct']:.4f}%/mo "
          f"borrow={cost['avg_borrow_cost_month_pct']:.4f}%/mo "
          f"total={cost['avg_cost_drag_month_pct']:.4f}%/mo "
          f"gross-w={cost['avg_gross_weight']:.2f} "
          f"long={cost['avg_long_weight']:.2f} short={cost['avg_short_weight']:.2f} "
          f"longs={cost['avg_long_count']:.1f} shorts={cost['avg_short_count']:.1f}")
    print(f"  cost-x2 CAGR={summary['cost_x2']['cagr_pct']:.2f}% "
          f"Sharpe={summary['cost_x2']['sharpe']:.3f} "
          f"maxDD={summary['cost_x2']['max_drawdown_pct']:.1f}%")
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
    parser = argparse.ArgumentParser(description="Multi-asset long-short ETF trend lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_multitrend/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2009-2026 ETF holdout")
    hold.add_argument("--raw-dir", default="state/lab_multitrend/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_multitrend/raw")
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
    summary = evaluate(panel, label="holdout_2009_2026_yahoo_multitrend_etfs",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_months=180)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
