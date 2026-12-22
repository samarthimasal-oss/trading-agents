"""Pre-registered cross-sectional momentum lab (non-frozen research utility).

The rule is deliberately small:

* universe: nine US-listed asset-class ETFs (equities, Treasuries, gold,
  commodities, REITs);
* signal at each month-end: 12-1 momentum (252-bar return skipping the most
  recent 21 bars);
* long-only: rank assets, hold the top three with positive momentum, equal
  weight; otherwise cash;
* execute at the next common open and hold for one month;
* charge a one-way ETF cost in basis points on turnover.

This is a different hypothesis from the rejected daily time-series momentum
study: it uses relative strength across asset classes, a monthly horizon and a
concentrated top-N book.  The 2026-12-22 pre-registration lives in
``docs/reports/xsmom-etf-preregistration-2026-12-22.md``.  It does not import
frozen strategy/agent code and does not touch the official trial registry.
"""
from __future__ import annotations

import argparse
import hashlib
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

SYMBOLS = ("SPY", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC", "VNQ")
LOOKBACK = 252
SKIP = 21
TOP_N = 3
ONE_WAY_BPS = 5.0
BOOTSTRAP_BLOCK = 6
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42

YAHOO_ETFS = {symbol: f"{symbol}.json" for symbol in SYMBOLS}


# ------------------------------------------------------------------ loading
def parse_yahoo_etf(payload: dict) -> pd.DataFrame:
    """Parse a Yahoo chart payload into adjusted open/close ETF bars.

    Yahoo's ``adjclose`` adjusts for splits and distributions.  The raw open is
    converted with the same daily adjustment factor so that open-to-open
    returns are total returns.
    """
    result = payload.get("chart", {}).get("result") or []
    if not result:
        raise ValueError("Yahoo chart payload has no result")
    result = result[0]
    stamps = result.get("timestamp") or []
    indicators = result.get("indicators", {})
    quote = indicators.get("quote", [{}])[0]
    adjclose = indicators.get("adjclose", [{}])[0].get("adjclose") or []
    opens = quote.get("open") or []
    closes = quote.get("close") or []
    rows = []
    for index, stamp in enumerate(stamps):
        if index >= len(opens) or index >= len(closes) or index >= len(adjclose):
            continue
        open_ = opens[index]
        close_ = closes[index]
        adj_ = adjclose[index]
        if None in (stamp, open_, close_, adj_):
            continue
        open_ = float(open_)
        close_ = float(close_)
        adj_ = float(adj_)
        if not all(math.isfinite(value) and value > 0 for value in (open_, close_, adj_)):
            continue
        date = pd.Timestamp(datetime.fromtimestamp(int(stamp), timezone.utc).date())
        if date.dayofweek >= 5:
            continue
        factor = adj_ / close_
        rows.append((date, open_ * factor, adj_))
    if not rows:
        raise ValueError("Yahoo chart payload has no valid adjusted OHLC rows")
    frame = pd.DataFrame(rows, columns=["time", "open", "close"])
    frame = frame.drop_duplicates("time", keep="last").set_index("time").sort_index()
    return frame


def load_yahoo_etf(path: str | Path) -> pd.DataFrame:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_yahoo_etf(payload)


def load_panel(raw_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    raw_dir = Path(raw_dir)
    panel = {}
    raw_files = {}
    for symbol in SYMBOLS:
        path = raw_dir / YAHOO_ETFS[symbol]
        panel[symbol] = load_yahoo_etf(path)
        raw_files[symbol] = path
    return panel, raw_files


def fetch_yahoo_etfs(out_dir: str | Path, *, start: str = "2005-01-01",
                     end: str = "2018-01-01") -> list[Path]:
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
        raw = urllib.request.urlopen(request, timeout=60).read()
        path = out_dir / YAHOO_ETFS[symbol]
        path.write_bytes(raw)
        paths.append(path)
    return paths


# -------------------------------------------------------------------- panel
def prepare_panel(data: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DatetimeIndex]:
    """Clean inputs and align them on their common valid trading dates."""
    if not data:
        raise ValueError("empty data panel")
    cleaned = {}
    for symbol, frame in data.items():
        if not {"open", "close"}.issubset(frame.columns):
            raise ValueError(f"{symbol} frame needs open and close columns")
        clean = frame[["open", "close"]].apply(pd.to_numeric, errors="coerce")
        clean = clean[(clean["open"] > 0) & (clean["close"] > 0)].dropna()
        clean = clean[~clean.index.duplicated(keep="last")].sort_index()
        if clean.empty:
            raise ValueError(f"{symbol} has no valid rows")
        cleaned[symbol] = clean
    common = None
    for symbol, frame in cleaned.items():
        if common is None:
            common = frame.index
        else:
            common = common.intersection(frame.index)
    if common is None or len(common) < 2:
        raise ValueError("not enough common dates across symbols")
    common = pd.DatetimeIndex(sorted(common))
    symbols = tuple(cleaned)
    close = pd.DataFrame({symbol: cleaned[symbol]["close"].reindex(common)
                          for symbol in symbols}, index=common)
    open_ = pd.DataFrame({symbol: cleaned[symbol]["open"].reindex(common)
                          for symbol in symbols}, index=common)
    return close, open_, common


def monthly_anchors(dates: pd.DatetimeIndex) -> list[int]:
    """Last common trading-day index of each calendar month."""
    last: dict[tuple[int, int], int] = {}
    for index, date in enumerate(dates):
        key = (int(date.year), int(date.month))
        last[key] = index
    return sorted(last.values())


# ------------------------------------------------------------------- signal
def momentum(close: pd.Series, sig_i: int, *, lookback: int = LOOKBACK,
             skip: int = SKIP) -> float | None:
    """12-1 momentum: return from ``lookback`` bars ago to ``skip`` bars ago."""
    j = sig_i - lookback
    k = sig_i - skip
    if j < 0 or k < 0 or k <= j:
        return None
    p0 = float(close.iloc[j])
    p1 = float(close.iloc[k])
    if not (math.isfinite(p0) and math.isfinite(p1) and p0 > 0 and p1 > 0):
        return None
    return p1 / p0 - 1.0


def select_weights(close: pd.DataFrame, sig_i: int, *, top_n: int = TOP_N,
                   lookback: int = LOOKBACK, skip: int = SKIP) -> dict[str, float]:
    """Long-only top-N positive-momentum equal-weight book."""
    if top_n < 1:
        raise ValueError("top_n must be positive")
    scores = {}
    for symbol in close.columns:
        value = momentum(close[symbol], sig_i, lookback=lookback, skip=skip)
        if value is not None and value > 0.0:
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
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "xsmom",
             top_n: int = TOP_N, lookback: int = LOOKBACK, skip: int = SKIP,
             cost_bps: float = ONE_WAY_BPS) -> pd.DataFrame:
    """Run the monthly cross-sectional momentum rule or equal-weight benchmark.

    ``mode`` is ``xsmom`` (primary) or ``buy_hold`` (equal-notional benchmark).
    Turnover is charged against end-of-month drifted weights, then the book is
    reset to target next month.
    """
    if mode not in {"xsmom", "buy_hold"}:
        raise ValueError(f"unknown mode: {mode}")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    if mode == "xsmom":
        start_t = 0
        while start_t < len(anchors) and anchors[start_t] < lookback:
            start_t += 1
    else:
        start_t = 0
    if start_t >= len(anchors) - 1:
        raise ValueError("not enough history after lookback warm-up")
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
            weights = select_weights(close, sig_i, top_n=top_n,
                                     lookback=lookback, skip=skip)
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


# ------------------------------------------------------------------ metrics
def performance(returns) -> dict:
    """Monthly performance summary; annualization uses 12 months."""
    values = np.asarray(returns, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n == 0:
        return {"n": 0}
    mean = float(values.mean())
    sd = float(values.std(ddof=1)) if n > 1 else 0.0
    growth = float(np.prod(1.0 + values))
    cagr = growth ** (12.0 / n) - 1.0 if growth > 0 else -1.0
    vol = sd * math.sqrt(12.0)
    sharpe = mean / sd * math.sqrt(12.0) if sd > 0 else 0.0
    t_stat = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    equity = np.cumprod(1.0 + values)
    peak = np.maximum.accumulate(equity)
    drawdown = float((equity / peak - 1.0).min())
    return {
        "n": n,
        "total_return_pct": round((growth - 1.0) * 100.0, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "mean_month_pct": round(mean * 100.0, 4),
        "mean_month_ann_pct": round(((1.0 + mean) ** 12 - 1.0) * 100.0, 2),
        "vol_ann_pct": round(vol * 100.0, 2),
        "sharpe": round(sharpe, 3),
        "t_stat": round(t_stat, 2),
        "max_drawdown_pct": round(drawdown * 100.0, 1),
        "win_rate_pct": round(float((values > 0).mean()) * 100.0, 1),
        "best_month_pct": round(float(values.max()) * 100.0, 2),
        "worst_month_pct": round(float(values.min()) * 100.0, 2),
    }


def bootstrap_mean_ci(returns, *, block: int = BOOTSTRAP_BLOCK,
                      resamples: int = BOOTSTRAP_RESAMPLES,
                      seed: int = BOOTSTRAP_SEED) -> dict:
    """Circular block-bootstrap 95% CI for the mean monthly net return."""
    values = np.asarray(returns, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n == 0:
        return {}
    block = max(1, min(block, n))
    n_blocks = math.ceil(n / block)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(resamples, n_blocks))
    offsets = np.arange(block)
    indices = (starts[:, :, None] + offsets[None, None, :]) % n
    samples = values[indices].reshape(resamples, -1)[:, :n]
    means = samples.mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    mean = float(values.mean())
    return {
        "block": block,
        "resamples": resamples,
        "seed": seed,
        "mean_month_pct": round(mean * 100.0, 4),
        "ci_low_month_pct": round(float(low) * 100.0, 4),
        "ci_high_month_pct": round(float(high) * 100.0, 4),
        "ci_low_ann_pct": round(((1.0 + float(low)) ** 12 - 1.0) * 100.0, 2),
        "ci_high_ann_pct": round(((1.0 + float(high)) ** 12 - 1.0) * 100.0, 2),
    }


def slice_performance(monthly: pd.DataFrame, windows: dict[str, tuple[str, str]]) -> dict:
    results = {}
    for label, (start, end) in windows.items():
        mask = (monthly["entry"] >= pd.Timestamp(start)) & (monthly["entry"] < pd.Timestamp(end))
        results[label] = performance(monthly.loc[mask, "net"])
    return results


def yearly_performance(monthly: pd.DataFrame) -> dict:
    results = {}
    for year, group in monthly.groupby(monthly["entry"].dt.year):
        results[str(int(year))] = performance(group["net"])
    return results


def panel_sha256(close: pd.DataFrame, open_: pd.DataFrame) -> str:
    payload = pd.concat({"close": close, "open": open_}, axis=1)
    return hashlib.sha256(payload.to_csv(lineterminator="\n").encode("utf-8")).hexdigest()


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def data_summary(data: dict[str, pd.DataFrame],
                 raw_files: dict[str, Path] | None = None) -> dict:
    close, open_, dates = prepare_panel(data)
    summary = {
        "common_bars": int(len(dates)),
        "first_common": str(dates[0].date()),
        "last_common": str(dates[-1].date()),
        "panel_sha256": panel_sha256(close, open_),
        "symbols": {},
    }
    for symbol in data:
        frame = data[symbol]
        entry = {
            "bars": int(len(frame)),
            "first": str(frame.index.min().date()),
            "last": str(frame.index.max().date()),
        }
        if raw_files and symbol in raw_files:
            entry["source"] = Path(raw_files[symbol]).name
            entry["source_sha256"] = file_sha256(raw_files[symbol])
        summary["symbols"][symbol] = entry
    return summary


# ---------------------------------------------------------------- evaluation
HOLDOUT_WINDOWS = {
    "2007-2009": ("2007-01-01", "2010-01-01"),
    "2010-2013": ("2010-01-01", "2014-01-01"),
    "2014-2017": ("2014-01-01", "2018-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = 100) -> dict:
    monthly = simulate(data, mode="xsmom", top_n=TOP_N, lookback=LOOKBACK,
                       skip=SKIP, cost_bps=ONE_WAY_BPS)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(SYMBOLS),
            "lookback": LOOKBACK,
            "skip": SKIP,
            "top_n": TOP_N,
            "mode": "long_only_top_n_positive_momentum",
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
    # Cost stress and benchmarks on the exact same monthly window.
    cost_x2 = simulate(data, mode="xsmom", top_n=TOP_N, lookback=LOOKBACK,
                       skip=SKIP, cost_bps=2.0 * ONE_WAY_BPS)
    summary["cost_x2"] = performance(cost_x2["net"])
    buy_hold = simulate(data, mode="buy_hold")
    same_window = buy_hold[(buy_hold["entry"] >= monthly["entry"].min()) &
                           (buy_hold["entry"] <= monthly["entry"].max())]
    summary["buy_hold_same_window"] = performance(same_window["net"])
    spy = simulate({"SPY": data["SPY"]}, mode="buy_hold")
    spy_window = spy[(spy["entry"] >= monthly["entry"].min()) &
                     (spy["entry"] <= monthly["entry"].max())]
    summary["spy_buy_hold_same_window"] = performance(spy_window["net"])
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
          f"cash-months={summary['costs']['cash_months']}")
    print(f"  cost-x2 CAGR={summary['cost_x2']['cagr_pct']:.2f}% "
          f"Sharpe={summary['cost_x2']['sharpe']:.3f}")
    bh = summary["buy_hold_same_window"]
    print(f"  buy&hold same window: CAGR={bh['cagr_pct']:.2f}% vol={bh['vol_ann_pct']:.2f}% "
          f"Sharpe={bh['sharpe']:.3f} maxDD={bh['max_drawdown_pct']:.1f}%")
    spy = summary["spy_buy_hold_same_window"]
    print(f"  SPY buy&hold same window: CAGR={spy['cagr_pct']:.2f}% "
          f"Sharpe={spy['sharpe']:.3f} maxDD={spy['max_drawdown_pct']:.1f}%")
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
    parser = argparse.ArgumentParser(description="Cross-sectional ETF momentum lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_xsmom/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2006-2017 ETF holdout")
    hold.add_argument("--raw-dir", default="state/lab_xsmom/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_xsmom/raw")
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
    summary = evaluate(panel, label="holdout_2006_2017_yahoo_etfs",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_months=100)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
