"""Pre-registered daily time-series momentum lab (non-frozen research utility).

The rule is deliberately small:

* universe: XAUUSD, EURUSD, GBPUSD, USDJPY;
* signal at the last common trading day of each ISO week: 63-day close momentum;
* long-only: assets with positive momentum get equal weight, otherwise cash;
* execute at the next common date's open and hold for one week;
* charge spread, one-way slippage, round-turn commission and swap.

The module is standalone and does not import frozen strategy/agent code.  The
2026-12-22 pre-registration lives in
``docs/reports/tsmom-d1-preregistration-2026-12-22.md``; the Yahoo Finance
2005-2017 holdout is only a signal-validation sample, not a live promotion.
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY")
LOOKBACK = 63
SWAP_CHARGES_PER_WEEK = 7.0
VOL_WINDOW = 20
TARGET_VOL = 0.10
MAX_LEVERAGE = 2.0
GROSS_CAP = 3.0

# Broker-derived assumptions from the MT5 demo symbol specifications
# (point, contract, full spread in points, one-way slippage in points,
# round-turn commission per lot, nightly long/short swap in points).
LAB_SPECS = {
    "XAUUSD": dict(point=0.01, contract=100.0, spread=20.0, slip=2.0,
                   comm=7.0, swap_long=-12.6, swap_short=-4.6),
    "EURUSD": dict(point=1e-5, contract=100000.0, spread=8.0, slip=2.0,
                   comm=7.0, swap_long=-0.7, swap_short=-1.0),
    "GBPUSD": dict(point=1e-5, contract=100000.0, spread=10.0, slip=2.0,
                   comm=7.0, swap_long=-0.2, swap_short=-2.2),
    "USDJPY": dict(point=1e-3, contract=100000.0, spread=8.0, slip=2.0,
                   comm=7.0, swap_long=-0.1, swap_short=-0.6),
}

YAHOO_HOLDOUT = {
    "XAUUSD": ("GC_F.json", "ny"),
    "EURUSD": ("EURUSD_X.json", "london"),
    "GBPUSD": ("GBPUSD_X.json", "london"),
    "USDJPY": ("USDJPY_X.json", "london"),
}

YAHOO_SYMBOLS = {
    "XAUUSD": "GC=F",
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "USDJPY=X",
}


# ------------------------------------------------------------------ loading
def load_mt5_d1(path: str | Path) -> pd.DataFrame:
    """Load an MT5 D1 CSV into an indexed open/close frame."""
    frame = pd.read_csv(path, parse_dates=["time"])
    frame = frame.sort_values("time").drop_duplicates("time", keep="last")
    frame = frame.set_index("time")
    return frame[["open", "close"]].astype(float)


def _shift_yahoo_timestamp(stamp: int, shift: str) -> pd.Timestamp:
    """Convert a Yahoo UTC timestamp to the exchange-local trading date.

    Yahoo labels FX daily bars at 00:00 London (00:00 UTC in winter, 23:00 UTC
    in summer) and COMEX gold bars at 00:00 New York (05:00/04:00 UTC).
    """
    dt = datetime.fromtimestamp(stamp, timezone.utc)
    if shift == "london" and dt.hour == 23:
        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    elif shift == "ny" and dt.hour in (4, 5):
        hours = 4 if dt.hour == 4 else 5
        dt = dt + timedelta(hours=hours)
    return pd.Timestamp(dt.date())


def parse_yahoo_chart(payload: dict, *, shift: str = "none") -> pd.DataFrame:
    """Parse a Yahoo chart JSON payload into an open/close frame."""
    result = payload.get("chart", {}).get("result") or []
    if not result:
        raise ValueError("Yahoo chart payload has no result")
    result = result[0]
    stamps = result.get("timestamp") or []
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    opens = quote.get("open") or []
    closes = quote.get("close") or []
    rows = []
    for stamp, open_, close_ in zip(stamps, opens, closes):
        if stamp is None or open_ is None or close_ is None:
            continue
        open_ = float(open_)
        close_ = float(close_)
        if not (math.isfinite(open_) and math.isfinite(close_)
                and open_ > 0 and close_ > 0):
            continue
        rows.append((_shift_yahoo_timestamp(int(stamp), shift), open_, close_))
    if not rows:
        raise ValueError("Yahoo chart payload has no valid OHLC rows")
    frame = pd.DataFrame(rows, columns=["time", "open", "close"])
    frame = frame.drop_duplicates("time", keep="last").set_index("time").sort_index()
    # Weekends are not valid daily trading sessions.
    return frame[frame.index.dayofweek < 5]


def load_yahoo_chart(path: str | Path, *, shift: str) -> pd.DataFrame:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_yahoo_chart(payload, shift=shift)


def load_mt5_panel(data_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    data_dir = Path(data_dir)
    panel = {}
    raw_files = {}
    for symbol in SYMBOLS:
        path = data_dir / f"{symbol}_D1.csv"
        panel[symbol] = load_mt5_d1(path)
        raw_files[symbol] = path
    return panel, raw_files


def load_holdout_panel(raw_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    raw_dir = Path(raw_dir)
    panel = {}
    raw_files = {}
    for symbol in SYMBOLS:
        filename, shift = YAHOO_HOLDOUT[symbol]
        path = raw_dir / filename
        panel[symbol] = load_yahoo_chart(path, shift=shift)
        raw_files[symbol] = path
    return panel, raw_files


def fetch_yahoo_holdout(out_dir: str | Path, *,
                        start: str = "2005-01-01", end: str = "2018-01-01") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered holdout window."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    user_agent = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36")
    period1 = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    period2 = int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp())
    paths = []
    for symbol in SYMBOLS:
        filename, _ = YAHOO_HOLDOUT[symbol]
        ticker = YAHOO_SYMBOLS[symbol]
        url = (f"https://query2.finance.yahoo.com/v8/finance/chart/"
               f"{urllib.parse.quote(ticker)}?period1={period1}&period2={period2}&interval=1d")
        request = urllib.request.Request(url, headers={"User-Agent": user_agent})
        raw = urllib.request.urlopen(request, timeout=60).read()
        path = out_dir / filename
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


def weekly_anchors(dates: pd.DatetimeIndex) -> list[int]:
    """Last common trading-day index of each ISO week."""
    iso = dates.isocalendar()
    keys = list(zip(iso["year"].astype(int), iso["week"].astype(int)))
    last: dict[tuple[int, int], int] = {}
    for index, key in enumerate(keys):
        last[key] = index
    return sorted(last.values())


# -------------------------------------------------------------------- costs
def asset_return(symbol: str, entry: float, exit_: float) -> float:
    """USD return for a long position; USDJPY is quoted JPY per USD."""
    if symbol == "USDJPY":
        return 1.0 - entry / exit_
    return exit_ / entry - 1.0


def one_way_cost(symbol: str, price: float, *, cost_mult: float = 1.0) -> float:
    """One-way fractional cost: half spread + slippage + half commission."""
    spec = LAB_SPECS[symbol]
    half_spread_slip = (spec["spread"] / 2.0 + spec["slip"]) * spec["point"] / price
    if symbol == "USDJPY":
        commission = (spec["comm"] / 2.0) / spec["contract"]
    else:
        commission = (spec["comm"] / 2.0) / (spec["contract"] * price)
    return cost_mult * (half_spread_slip + commission)


def swap_cost_week(symbol: str, side: float, price: float, *,
                   charges: float = SWAP_CHARGES_PER_WEEK) -> float:
    """Fractional weekly swap debit (negative points -> positive cost)."""
    spec = LAB_SPECS[symbol]
    points = spec["swap_long"] if side >= 0 else spec["swap_short"]
    return (-points) * spec["point"] / price * charges


# ------------------------------------------------------------------- signal
def _sleeve_weights(close: pd.DataFrame, sig_i: int, lookback: int, *,
                    mode: str, symbols: tuple[str, ...],
                    rv: pd.DataFrame | None = None,
                    target_vol: float = TARGET_VOL,
                    max_lev: float = MAX_LEVERAGE) -> dict[str, float]:
    active: list[str] = []
    for symbol in symbols:
        j = sig_i - lookback
        if j < 0:
            continue
        p0 = float(close[symbol].iloc[j])
        p1 = float(close[symbol].iloc[sig_i])
        if not (math.isfinite(p0) and math.isfinite(p1) and p0 > 0 and p1 > 0):
            continue
        if p1 / p0 - 1.0 <= 0.0:
            continue
        if mode == "vol_target":
            vol = float(rv[symbol].iloc[sig_i]) if rv is not None else float("nan")
            if not (math.isfinite(vol) and vol > 0):
                continue
        active.append(symbol)
    weights = {symbol: 0.0 for symbol in symbols}
    if not active:
        return weights
    k = len(active)
    for symbol in active:
        if mode == "vol_target":
            vol = float(rv[symbol].iloc[sig_i])
            weights[symbol] = min((target_vol / math.sqrt(k)) / vol, max_lev)
        else:
            weights[symbol] = 1.0 / k
    return weights


def simulate(data: dict[str, pd.DataFrame], *, lookbacks: tuple[int, ...] = (LOOKBACK,),
             mode: str = "equal_weight", cost_mult: float = 1.0,
             swap_charges_per_week: float = SWAP_CHARGES_PER_WEEK,
             vol_window: int = VOL_WINDOW, target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE,
             gross_cap: float = GROSS_CAP) -> pd.DataFrame:
    """Run the weekly rule over a multi-symbol daily panel.

    ``mode`` is ``equal_weight`` (primary), ``vol_target`` (diagnostic) or
    ``buy_hold`` (equal-notional benchmark).  Turnover is charged against
    end-of-week drifted weights, then the book is reset to target next week.
    """
    if mode not in {"equal_weight", "vol_target", "buy_hold"}:
        raise ValueError(f"unknown mode: {mode}")
    if not lookbacks:
        raise ValueError("lookbacks must not be empty")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = weekly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three ISO weeks")
    # Do not count the lookback warm-up as performance: start with the first
    # weekly anchor where the longest lookback is actually available.
    warmup = 0 if mode == "buy_hold" else max(lookbacks)
    start_t = 0
    while start_t < len(anchors) and anchors[start_t] < warmup:
        start_t += 1
    if start_t >= len(anchors) - 2:
        raise ValueError("not enough history after lookback warm-up")
    rv = None
    if mode == "vol_target":
        rv = np.log(close).diff().rolling(vol_window).std() * math.sqrt(252.0)
    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    for t in range(start_t, len(anchors) - 2):
        sig_i = anchors[t]
        entry_i = sig_i + 1
        exit_i = anchors[t + 1] + 1
        if exit_i >= n:
            continue
        if mode == "buy_hold":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
        elif mode == "equal_weight":
            weights = {symbol: 0.0 for symbol in symbols}
            for lookback in lookbacks:
                sleeve = _sleeve_weights(close, sig_i, lookback, mode=mode,
                                         symbols=symbols)
                share = 1.0 / len(lookbacks)
                for symbol, weight in sleeve.items():
                    weights[symbol] += share * weight
        else:
            weights = {symbol: 0.0 for symbol in symbols}
            for lookback in lookbacks:
                sleeve = _sleeve_weights(close, sig_i, lookback, mode=mode,
                                         symbols=symbols, rv=rv,
                                         target_vol=target_vol,
                                         max_lev=max_leverage)
                share = 1.0 / len(lookbacks)
                for symbol, weight in sleeve.items():
                    weights[symbol] += share * weight
            gross = sum(abs(value) for value in weights.values())
            if gross > gross_cap and gross > 0:
                weights = {s: v * gross_cap / gross for s, v in weights.items()}
        rec = {"sig": dates[sig_i], "entry": dates[entry_i], "exit": dates[exit_i]}
        gross_return = 0.0
        turnover = 0.0
        swap = 0.0
        asset_rets: dict[str, float] = {}
        for symbol in symbols:
            entry_price = float(open_[symbol].iloc[entry_i])
            exit_price = float(open_[symbol].iloc[exit_i])
            ret = asset_return(symbol, entry_price, exit_price)
            asset_rets[symbol] = ret
            gross_return += weights[symbol] * ret
            turnover += abs(weights[symbol] - prev_w[symbol]) * one_way_cost(
                symbol, entry_price, cost_mult=cost_mult)
            swap += abs(weights[symbol]) * swap_cost_week(
                symbol, 1.0 if weights[symbol] >= 0 else -1.0, entry_price,
                charges=swap_charges_per_week)
            rec[f"{symbol}_w"] = weights[symbol]
            rec[f"{symbol}_r"] = ret
        rec["gross"] = gross_return
        rec["turnover"] = turnover
        rec["swap"] = swap
        rec["net"] = gross_return - turnover - swap
        rec["gross_w"] = sum(abs(v) for v in weights.values())
        rec["active"] = sum(1 for v in weights.values() if abs(v) > 1e-12)
        rows.append(rec)
        if gross_return > -1.0:
            growth = 1.0 + gross_return
            prev_w = {symbol: weights[symbol] * (1.0 + asset_rets[symbol]) / growth
                      for symbol in symbols}
        else:
            prev_w = {symbol: 0.0 for symbol in symbols}
    if not rows:
        raise ValueError("simulation produced no weekly observations")
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ metrics
def performance(returns) -> dict:
    """Weekly performance summary; annualization uses 52 weeks."""
    values = np.asarray(returns, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n == 0:
        return {"n": 0}
    mean = float(values.mean())
    sd = float(values.std(ddof=1)) if n > 1 else 0.0
    growth = float(np.prod(1.0 + values))
    cagr = growth ** (52.0 / n) - 1.0 if growth > 0 else -1.0
    vol = sd * math.sqrt(52.0)
    sharpe = mean / sd * math.sqrt(52.0) if sd > 0 else 0.0
    t_stat = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    equity = np.cumprod(1.0 + values)
    peak = np.maximum.accumulate(equity)
    drawdown = float((equity / peak - 1.0).min())
    return {
        "n": n,
        "total_return_pct": round((growth - 1.0) * 100.0, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "mean_week_pct": round(mean * 100.0, 4),
        "mean_week_ann_pct": round(((1.0 + mean) ** 52 - 1.0) * 100.0, 2),
        "vol_ann_pct": round(vol * 100.0, 2),
        "sharpe": round(sharpe, 3),
        "t_stat": round(t_stat, 2),
        "max_drawdown_pct": round(drawdown * 100.0, 1),
        "win_rate_pct": round(float((values > 0).mean()) * 100.0, 1),
        "best_week_pct": round(float(values.max()) * 100.0, 2),
        "worst_week_pct": round(float(values.min()) * 100.0, 2),
    }


def bootstrap_mean_ci(returns, *, block: int = 10, resamples: int = 5000,
                      seed: int = 42) -> dict:
    """Circular block-bootstrap 95% CI for the mean weekly net return."""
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
        "mean_week_pct": round(mean * 100.0, 4),
        "ci_low_week_pct": round(float(low) * 100.0, 4),
        "ci_high_week_pct": round(float(high) * 100.0, 4),
        "ci_low_ann_pct": round(((1.0 + float(low)) ** 52 - 1.0) * 100.0, 2),
        "ci_high_ann_pct": round(((1.0 + float(high)) ** 52 - 1.0) * 100.0, 2),
    }


def slice_performance(weekly: pd.DataFrame, windows: dict[str, tuple[str, str]]) -> dict:
    results = {}
    for label, (start, end) in windows.items():
        mask = (weekly["entry"] >= pd.Timestamp(start)) & (weekly["entry"] < pd.Timestamp(end))
        results[label] = performance(weekly.loc[mask, "net"])
    return results


def yearly_performance(weekly: pd.DataFrame) -> dict:
    results = {}
    for year, group in weekly.groupby(weekly["entry"].dt.year):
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


def data_summary(data: dict[str, pd.DataFrame], raw_files: dict[str, Path] | None = None) -> dict:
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
DEV_WINDOWS = {
    "2018-2021": ("2018-04-01", "2022-01-01"),
    "2022-2023": ("2022-01-01", "2024-01-01"),
    "2024-2025": ("2024-01-01", "2026-01-01"),
}
HOLDOUT_WINDOWS = {
    "2005-2009": ("2005-01-01", "2010-01-01"),
    "2010-2014": ("2010-01-01", "2015-01-01"),
    "2015-2017": ("2015-01-01", "2018-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_weeks: int = 500) -> dict:
    weekly = simulate(data, lookbacks=(LOOKBACK,), mode="equal_weight")
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "lookback": LOOKBACK,
            "mode": "long_only_equal_weight",
            "rebalance": "weekly at last common date of ISO week; next open",
            "swap_charges_per_week": SWAP_CHARGES_PER_WEEK,
            "costs": LAB_SPECS,
        },
        "data": data_summary(data, raw_files),
        "first_signal": str(weekly["sig"].min().date()),
        "last_exit": str(weekly["exit"].max().date()),
        "weeks": int(len(weekly)),
        "metrics": performance(weekly["net"]),
        "gross_metrics": performance(weekly["gross"]),
        "slices": slice_performance(weekly, windows or DEV_WINDOWS),
        "yearly": yearly_performance(weekly),
        "bootstrap": bootstrap_mean_ci(weekly["net"], block=10, resamples=5000, seed=42),
        "costs": {
            "avg_turnover_week_pct": round(float(weekly["turnover"].mean()) * 100.0, 4),
            "avg_swap_week_pct": round(float(weekly["swap"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(weekly["gross_w"].mean()), 3),
            "cash_weeks": int((weekly["active"] == 0).sum()),
            "avg_active_assets": round(float(weekly["active"].mean()), 2),
        },
        "per_symbol_gross": {},
    }
    for symbol in data:
        contribution = weekly[f"{symbol}_w"] * weekly[f"{symbol}_r"]
        summary["per_symbol_gross"][symbol] = {
            "avg_weight": round(float(weekly[f"{symbol}_w"].mean()), 3),
            "gross_contribution_ann_pct": round(float(contribution.mean()) * 52.0 * 100.0, 2),
            "gross_sharpe": round(float(contribution.mean() / contribution.std(ddof=1) * math.sqrt(52.0)), 2)
            if contribution.std(ddof=1) > 0 else 0.0,
        }
    # Cost stress and benchmark on the exact same weekly window.
    cost_x2 = simulate(data, lookbacks=(LOOKBACK,), mode="equal_weight", cost_mult=2.0)
    summary["cost_x2"] = performance(cost_x2["net"])
    buy_hold = simulate(data, mode="buy_hold")
    same_window = buy_hold[(buy_hold["entry"] >= weekly["entry"].min()) &
                           (buy_hold["entry"] <= weekly["entry"].max())]
    summary["buy_hold_same_window"] = performance(same_window["net"])
    gates = {
        "min_weeks": {"threshold": min_weeks, "value": int(len(weekly)),
                      "passed": bool(len(weekly) >= min_weeks)},
        "positive_cagr": {"threshold": 0.0,
                          "value": summary["metrics"]["cagr_pct"],
                          "passed": bool(summary["metrics"]["cagr_pct"] > 0)},
        "sharpe_ge_0_40": {"threshold": 0.40,
                           "value": summary["metrics"]["sharpe"],
                           "passed": bool(summary["metrics"]["sharpe"] >= 0.40)},
        "bootstrap_ci_low_gt_0": {"threshold": 0.0,
                                  "value": summary["bootstrap"]["ci_low_week_pct"],
                                  "passed": bool(summary["bootstrap"]["ci_low_week_pct"] > 0)},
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
    }
    summary["gates"] = gates
    summary["all_gates_passed"] = all(item["passed"] for item in gates.values())
    return summary


def print_summary(summary: dict) -> None:
    metrics = summary["metrics"]
    print(f"{summary['label']}: weeks={summary['weeks']} "
          f"signal={summary['first_signal']}..{summary['last_exit']}")
    print(f"  net CAGR={metrics['cagr_pct']:.2f}% vol={metrics['vol_ann_pct']:.2f}% "
          f"Sharpe={metrics['sharpe']:.3f} t={metrics['t_stat']:.2f} "
          f"maxDD={metrics['max_drawdown_pct']:.1f}% win={metrics['win_rate_pct']:.1f}%")
    boot = summary["bootstrap"]
    print(f"  bootstrap 95% mean-week CI: "
          f"[{boot['ci_low_week_pct']:.4f}%, {boot['ci_high_week_pct']:.4f}%] "
          f"ann [{boot['ci_low_ann_pct']:.2f}%, {boot['ci_high_ann_pct']:.2f}%]")
    print(f"  costs: turnover={summary['costs']['avg_turnover_week_pct']:.4f}%/wk "
          f"swap={summary['costs']['avg_swap_week_pct']:.4f}%/wk "
          f"gross-w={summary['costs']['avg_gross_weight']:.2f}")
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
    parser = argparse.ArgumentParser(description="Daily time-series momentum lab")
    sub = parser.add_subparsers(dest="command", required=True)
    dev = sub.add_parser("dev", help="evaluate the 2018-2025 MT5 development sample")
    dev.add_argument("--data-dir", default="state/lab_d1")
    dev.add_argument("--out", default=None)
    dev.add_argument("--json", action="store_true")
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2005-2017 Yahoo holdout")
    hold.add_argument("--raw-dir", default="state/lab_holdout/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo holdout JSON")
    fetch.add_argument("--out-dir", default="state/lab_holdout/raw")
    args = parser.parse_args(argv)
    if args.command == "fetch-holdout":
        paths = fetch_yahoo_holdout(args.out_dir)
        print("\n".join(str(path) for path in paths))
        return 0
    if args.command == "dev":
        panel, raw_files = load_mt5_panel(args.data_dir)
        summary = evaluate(panel, label="dev_2018_2025_mt5", raw_files=raw_files,
                           windows=DEV_WINDOWS, min_weeks=300)
    else:
        panel, raw_files = load_holdout_panel(args.raw_dir)
        summary = evaluate(panel, label="holdout_2005_2017_yahoo", raw_files=raw_files,
                           windows=HOLDOUT_WINDOWS, min_weeks=500)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
