"""Pre-registered volatility-scaled commodity breakout-retest lab.

The rule is deliberately small and causal:

* universe: twelve US-listed commodity ETFs/ETNs (DBA, DBB, DBE, DBP, DJP,
  GSG, USO, UNG, CORN, WEAT, SOYB, CANE);
* weekly signal at the last common trading day of each ISO week;
* setup: adjusted close above the prior 100-day high and above the 200-day
  SMA; the breakout level is the prior 100-day high;
* entry: wait up to 10 trading days for a retest of the breakout level
  (weekly low <= level + 0.25 ATR20) that closes back above the level and
  above the 200-day SMA; enter at the next common open;
* exit: at a weekly close, exit at the next open when close falls below the
  prior 50-day low or below a trailing 3-ATR20 stop from the highest close
  since entry;
* sizing: equal weight across active positions, scaled to a 10% annualized
  trailing 63-day equal-weight portfolio volatility target, capped at 100%
  gross, remainder in cash at 0%;
* costs: 10 bps one-way on turnover (20 bps in cost stress).

This is a single, mechanical breakout-retest strategy inspired by Donchian /
Turtle breakout and volatility-risk ideas, with a causal retest filter
inspired by broken-resistance / order-block concepts.  It does not copy
third-party code, does not import frozen strategy/agent code, does not read
``config.json`` or the trial registry, and never touches ``trial1``.  The
2026-12-26 pre-registration lives in
``docs/reports/breakout-preregistration-2026-12-26.md``.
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

SYMBOLS = (
    "DBA",   # agriculture
    "DBB",   # base metals
    "DBE",   # energy
    "DBP",   # precious metals
    "DJP",   # broad commodity ETN
    "GSG",   # broad commodity trust
    "USO",   # oil
    "UNG",   # natural gas
    "CORN",  # corn
    "WEAT",  # wheat
    "SOYB",  # soybeans
    "CANE",  # sugar
)
LOOKBACK_HIGH = 100
LOOKBACK_LOW = 50
TREND_WINDOW = 200
ATR_WINDOW = 20
VOL_WINDOW = 63
RETEST_WINDOW = 10
RETEST_TOL_ATR = 0.25
STOP_ATR = 3.0
TARGET_VOL = 0.10
MAX_LEVERAGE = 1.0
ONE_WAY_BPS = 10.0
BOOTSTRAP_BLOCK = 8
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42
HOLDOUT_START = pd.Timestamp("2012-01-01")
WARMUP = max(TREND_WINDOW, LOOKBACK_HIGH, LOOKBACK_LOW, VOL_WINDOW, ATR_WINDOW)

YAHOO_ETFS = {symbol: f"{symbol}.json" for symbol in SYMBOLS}


# ------------------------------------------------------------------ loading
def parse_yahoo_etf(payload: dict) -> pd.DataFrame:
    """Parse a Yahoo chart payload into adjusted open/high/low/close bars.

    Yahoo's ``adjclose`` adjusts for splits and distributions.  Raw open,
    high and low are multiplied by the same daily adjustment factor
    ``adjclose / close`` so all four price columns are total-return adjusted.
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
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    rows = []
    for index, stamp in enumerate(stamps):
        if index >= len(opens) or index >= len(highs) or index >= len(lows):
            continue
        if index >= len(closes) or index >= len(adjclose):
            continue
        values = (opens[index], highs[index], lows[index],
                  closes[index], adjclose[index])
        if any(value is None for value in values):
            continue
        open_, high, low, close, adj_ = map(float, values)
        if not all(math.isfinite(value) and value > 0
                   for value in (open_, high, low, close, adj_)):
            continue
        if high < low:
            continue
        date = pd.Timestamp(datetime.fromtimestamp(int(stamp), timezone.utc).date())
        if date.dayofweek >= 5:
            continue
        factor = adj_ / close
        rows.append((date, open_ * factor, high * factor, low * factor, adj_))
    if not rows:
        raise ValueError("Yahoo chart payload has no valid adjusted OHLC rows")
    frame = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close"])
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
                     end: str = "2026-12-27") -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered commodity universe."""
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
        time.sleep(0.5)
    return paths


# -------------------------------------------------------------------- panel
def prepare_panel(data: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame,
                                                          pd.DataFrame, pd.DataFrame,
                                                          pd.DatetimeIndex]:
    """Clean inputs and align them on their common valid trading dates."""
    if not data:
        raise ValueError("empty data panel")
    cleaned = {}
    for symbol, frame in data.items():
        if not {"open", "high", "low", "close"}.issubset(frame.columns):
            raise ValueError(f"{symbol} frame needs open, high, low and close columns")
        clean = frame[["open", "high", "low", "close"]].apply(
            pd.to_numeric, errors="coerce")
        clean = clean[(clean > 0).all(axis=1)].dropna()
        clean = clean[clean["high"] >= clean["low"]]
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
    open_ = pd.DataFrame({symbol: cleaned[symbol]["open"].reindex(common)
                          for symbol in symbols}, index=common)
    high = pd.DataFrame({symbol: cleaned[symbol]["high"].reindex(common)
                         for symbol in symbols}, index=common)
    low = pd.DataFrame({symbol: cleaned[symbol]["low"].reindex(common)
                        for symbol in symbols}, index=common)
    close = pd.DataFrame({symbol: cleaned[symbol]["close"].reindex(common)
                          for symbol in symbols}, index=common)
    return open_, high, low, close, common


def weekly_anchors(dates: pd.DatetimeIndex) -> list[int]:
    """Last common trading-day index of each ISO week."""
    last: dict[tuple[int, int], int] = {}
    for index, date in enumerate(dates):
        iso = date.isocalendar()
        key = (int(iso.year), int(iso.week))
        last[key] = index
    return sorted(last.values())


# ----------------------------------------------------------------- indicators
def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def atr(high: pd.Series, low: pd.Series, close: pd.Series,
        window: int = ATR_WINDOW) -> pd.Series:
    prev_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(window, min_periods=window).mean()


def donchian_high(high: pd.Series, window: int = LOOKBACK_HIGH) -> pd.Series:
    """Highest high of the prior ``window`` bars, excluding the current bar."""
    return high.shift(1).rolling(window, min_periods=window).max()


def donchian_low(low: pd.Series, window: int = LOOKBACK_LOW) -> pd.Series:
    """Lowest low of the prior ``window`` bars, excluding the current bar."""
    return low.shift(1).rolling(window, min_periods=window).min()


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


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "primary",
             cost_bps: float = ONE_WAY_BPS, start_date=HOLDOUT_START,
             lookback_high: int = LOOKBACK_HIGH,
             lookback_low: int = LOOKBACK_LOW,
             trend_window: int = TREND_WINDOW,
             atr_window: int = ATR_WINDOW,
             vol_window: int = VOL_WINDOW,
             retest_window: int = RETEST_WINDOW,
             retest_tol_atr: float = RETEST_TOL_ATR,
             stop_atr: float = STOP_ATR,
             target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> pd.DataFrame:
    """Run the weekly breakout-retest rule or equal-weight benchmark.

    ``mode`` is ``primary`` (pre-registered rule) or ``benchmark`` (equal
    weight weekly-rebalanced basket of all symbols).  Turnover is charged
    against end-of-week drifted weights, then the book is reset to the target
    on the next open.
    """
    if mode not in {"primary", "benchmark"}:
        raise ValueError(f"unknown mode: {mode}")
    if cost_bps < 0:
        raise ValueError("cost_bps must be non-negative")
    if target_vol <= 0:
        raise ValueError("target_vol must be positive")
    if max_leverage <= 0:
        raise ValueError("max_leverage must be positive")
    open_, high, low, close, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = weekly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar weeks")
    start_ts = pd.Timestamp(start_date)
    warmup = max(trend_window, lookback_high, lookback_low, vol_window, atr_window)

    sma200 = pd.DataFrame({symbol: sma(close[symbol], trend_window)
                           for symbol in symbols}, index=dates)
    atr20 = pd.DataFrame({symbol: atr(high[symbol], low[symbol], close[symbol],
                                      atr_window)
                          for symbol in symbols}, index=dates)
    high100 = pd.DataFrame({symbol: donchian_high(high[symbol], lookback_high)
                            for symbol in symbols}, index=dates)
    low50 = pd.DataFrame({symbol: donchian_low(low[symbol], lookback_low)
                          for symbol in symbols}, index=dates)

    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    position = {symbol: False for symbol in symbols}
    entry_price = {symbol: None for symbol in symbols}
    highest_close = {symbol: None for symbol in symbols}
    stop = {symbol: None for symbol in symbols}
    pending_level = {symbol: None for symbol in symbols}
    pending_expiry = {symbol: None for symbol in symbols}
    prev_sig_i = None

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

        entries_this_week: list[str] = []
        exits_this_week: list[str] = []
        if mode == "benchmark":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
            signal_info = {"scale": 1.0, "ex_ante_vol_ann": None,
                           "active": len(symbols)}
        else:
            # 1. Update held positions and evaluate exits at the weekly close.
            exited: set[str] = set()
            for symbol in symbols:
                if not position[symbol]:
                    continue
                c = float(close[symbol].iloc[sig_i])
                a = float(atr20[symbol].iloc[sig_i])
                if not (math.isfinite(c) and math.isfinite(a) and a > 0):
                    position[symbol] = False
                    exits_this_week.append(symbol)
                    exited.add(symbol)
                    continue
                highest_close[symbol] = max(float(highest_close[symbol]), c)
                stop[symbol] = max(float(stop[symbol]),
                                   float(highest_close[symbol]) - stop_atr * a)
                low_exit = float(low50[symbol].iloc[sig_i])
                if c < float(stop[symbol]) or (
                        math.isfinite(low_exit) and c < low_exit):
                    position[symbol] = False
                    exits_this_week.append(symbol)
                    exited.add(symbol)

            # 2. Check pending breakout-retest setups.
            for symbol in symbols:
                if position[symbol] or pending_level[symbol] is None:
                    continue
                if sig_i > pending_expiry[symbol]:
                    pending_level[symbol] = None
                    pending_expiry[symbol] = None
                    continue
                level = float(pending_level[symbol])
                c = float(close[symbol].iloc[sig_i])
                a = float(atr20[symbol].iloc[sig_i])
                trend = float(sma200[symbol].iloc[sig_i])
                start_i = (prev_sig_i + 1) if prev_sig_i is not None else sig_i
                week_low = float(low[symbol].iloc[start_i:sig_i + 1].min())
                if not all(math.isfinite(value)
                           for value in (c, a, trend, week_low)) or a <= 0:
                    pending_level[symbol] = None
                    pending_expiry[symbol] = None
                    continue
                if (week_low <= level + retest_tol_atr * a
                        and c > level and c > trend):
                    position[symbol] = True
                    entry_price[symbol] = float(open_[symbol].iloc[entry_i])
                    highest_close[symbol] = entry_price[symbol]
                    stop[symbol] = entry_price[symbol] - stop_atr * a
                    pending_level[symbol] = None
                    pending_expiry[symbol] = None
                    entries_this_week.append(symbol)
                elif c < level or sig_i >= pending_expiry[symbol]:
                    pending_level[symbol] = None
                    pending_expiry[symbol] = None

            # 3. Create new breakout setups for flat symbols.
            for symbol in symbols:
                if (position[symbol] or pending_level[symbol] is not None
                        or symbol in exited):
                    continue
                c = float(close[symbol].iloc[sig_i])
                h100 = float(high100[symbol].iloc[sig_i])
                trend = float(sma200[symbol].iloc[sig_i])
                if (all(math.isfinite(value) for value in (c, h100, trend))
                        and c > h100 and c > trend):
                    pending_level[symbol] = h100
                    pending_expiry[symbol] = sig_i + retest_window

            # 4. Size the active book to the target volatility.
            active = [symbol for symbol in symbols if position[symbol]]
            weights = {symbol: 0.0 for symbol in symbols}
            sigma = None
            scale = 0.0
            if active:
                sigma = portfolio_realized_vol(close, active, sig_i,
                                               vol_window=vol_window)
                if sigma is None or not math.isfinite(sigma) or sigma <= 0:
                    for symbol in active:
                        position[symbol] = False
                        exits_this_week.append(symbol)
                    active = []
                    sigma = None
                else:
                    scale = min(max_leverage, target_vol / sigma)
                    if math.isfinite(scale) and scale > 0:
                        base = scale / len(active)
                        for symbol in active:
                            weights[symbol] = base
                    else:
                        scale = 0.0
            signal_info = {"scale": scale, "ex_ante_vol_ann": sigma,
                           "active": len(active)}

        gross_return = 0.0
        turnover = 0.0
        asset_rets: dict[str, float] = {}
        rec = {
            "sig": dates[sig_i],
            "entry": dates[entry_i],
            "exit": dates[exit_i],
            "ex_ante_vol_ann": signal_info["ex_ante_vol_ann"],
            "scale": signal_info["scale"],
            "active": signal_info["active"],
            "entries": len(entries_this_week) if mode == "primary" else 0,
            "exits": len(exits_this_week) if mode == "primary" else 0,
        }
        for symbol in symbols:
            entry_p = float(open_[symbol].iloc[entry_i])
            exit_p = float(open_[symbol].iloc[exit_i])
            ret = exit_p / entry_p - 1.0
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
        prev_sig_i = sig_i

    if not rows:
        raise ValueError("simulation produced no weekly observations")
    return pd.DataFrame(rows)


# ------------------------------------------------------------------- metrics
def performance(returns, *, periods_per_year: int = 52) -> dict:
    """Weekly performance summary; annualization uses 52 weeks."""
    values = np.asarray(returns, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n == 0:
        return {"n": 0}
    mean = float(values.mean())
    sd = float(values.std(ddof=1)) if n > 1 else 0.0
    growth = float(np.prod(1.0 + values))
    cagr = growth ** (periods_per_year / n) - 1.0 if growth > 0 else -1.0
    vol = sd * math.sqrt(periods_per_year)
    sharpe = mean / sd * math.sqrt(periods_per_year) if sd > 0 else 0.0
    t_stat = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    equity = np.cumprod(1.0 + values)
    peak = np.maximum.accumulate(equity)
    drawdown = float((equity / peak - 1.0).min())
    return {
        "n": n,
        "total_return_pct": round((growth - 1.0) * 100.0, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "mean_week_pct": round(mean * 100.0, 4),
        "mean_week_ann_pct": round(((1.0 + mean) ** periods_per_year - 1.0) * 100.0, 2),
        "vol_ann_pct": round(vol * 100.0, 2),
        "sharpe": round(sharpe, 3),
        "t_stat": round(t_stat, 2),
        "max_drawdown_pct": round(drawdown * 100.0, 1),
        "win_rate_pct": round(float((values > 0).mean()) * 100.0, 1),
        "best_week_pct": round(float(values.max()) * 100.0, 2),
        "worst_week_pct": round(float(values.min()) * 100.0, 2),
    }


def bootstrap_mean_ci(returns, *, block: int = BOOTSTRAP_BLOCK,
                      resamples: int = BOOTSTRAP_RESAMPLES,
                      seed: int = BOOTSTRAP_SEED,
                      periods_per_year: int = 52) -> dict:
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
        "ci_low_ann_pct": round(((1.0 + float(low)) ** periods_per_year - 1.0) * 100.0, 2),
        "ci_high_ann_pct": round(((1.0 + float(high)) ** periods_per_year - 1.0) * 100.0, 2),
    }


def slice_performance(weekly: pd.DataFrame,
                      windows: dict[str, tuple[str, str]]) -> dict:
    results = {}
    for label, (start, end) in windows.items():
        mask = ((weekly["entry"] >= pd.Timestamp(start))
                & (weekly["entry"] < pd.Timestamp(end)))
        results[label] = performance(weekly.loc[mask, "net"])
    return results


def yearly_performance(weekly: pd.DataFrame) -> dict:
    results = {}
    for year, group in weekly.groupby(weekly["entry"].dt.year):
        results[str(int(year))] = performance(group["net"])
    return results


def panel_sha256(open_: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame,
                 close: pd.DataFrame) -> str:
    payload = pd.concat({"open": open_, "high": high, "low": low, "close": close},
                        axis=1)
    return hashlib.sha256(payload.to_csv(lineterminator="\n").encode("utf-8")).hexdigest()


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def data_summary(data: dict[str, pd.DataFrame],
                 raw_files: dict[str, Path] | None = None) -> dict:
    open_, high, low, close, dates = prepare_panel(data)
    summary = {
        "common_bars": int(len(dates)),
        "first_common": str(dates[0].date()),
        "last_common": str(dates[-1].date()),
        "panel_sha256": panel_sha256(open_, high, low, close),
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
    "2012-2016": ("2012-01-01", "2017-01-01"),
    "2017-2021": ("2017-01-01", "2022-01-01"),
    "2022-2026": ("2022-01-01", "2027-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_weeks: int = 500, start_date=HOLDOUT_START,
             cost_bps: float = ONE_WAY_BPS,
             lookback_high: int = LOOKBACK_HIGH,
             lookback_low: int = LOOKBACK_LOW,
             trend_window: int = TREND_WINDOW,
             atr_window: int = ATR_WINDOW,
             vol_window: int = VOL_WINDOW,
             retest_window: int = RETEST_WINDOW,
             retest_tol_atr: float = RETEST_TOL_ATR,
             stop_atr: float = STOP_ATR,
             target_vol: float = TARGET_VOL,
             max_leverage: float = MAX_LEVERAGE) -> dict:
    weekly = simulate(
        data, mode="primary", cost_bps=cost_bps, start_date=start_date,
        lookback_high=lookback_high, lookback_low=lookback_low,
        trend_window=trend_window, atr_window=atr_window,
        vol_window=vol_window, retest_window=retest_window,
        retest_tol_atr=retest_tol_atr, stop_atr=stop_atr,
        target_vol=target_vol, max_leverage=max_leverage)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(data),
            "mode": "long_only_weekly_breakout_retest_atr_stop_vol_scaled",
            "lookback_high": lookback_high,
            "lookback_low": lookback_low,
            "trend_window": trend_window,
            "atr_window": atr_window,
            "vol_window": vol_window,
            "retest_window_trading_days": retest_window,
            "retest_tolerance_atr": retest_tol_atr,
            "stop_atr": stop_atr,
            "target_vol_ann_pct": round(target_vol * 100.0, 2),
            "max_leverage": max_leverage,
            "start_date": str(pd.Timestamp(start_date).date()),
            "rebalance": "weekly at last common date of ISO week; next open",
            "one_way_cost_bps": cost_bps,
        },
        "data": data_summary(data, raw_files),
        "first_signal": str(weekly["sig"].min().date()),
        "last_exit": str(weekly["exit"].max().date()),
        "weeks": int(len(weekly)),
        "metrics": performance(weekly["net"]),
        "gross_metrics": performance(weekly["gross"]),
        "slices": slice_performance(weekly, windows or HOLDOUT_WINDOWS),
        "yearly": yearly_performance(weekly),
        "bootstrap": bootstrap_mean_ci(weekly["net"], block=BOOTSTRAP_BLOCK,
                                       resamples=BOOTSTRAP_RESAMPLES,
                                       seed=BOOTSTRAP_SEED),
        "costs": {
            "avg_cost_drag_week_pct": round(float(weekly["turnover"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(weekly["gross_w"].mean()), 3),
            "cash_weeks": int((weekly["active"] == 0).sum()),
            "avg_active_assets": round(float(weekly["active"].mean()), 2),
            "avg_scale": round(float(weekly["scale"].mean()), 3),
            "total_entries": int(weekly["entries"].sum()),
            "total_exits": int(weekly["exits"].sum()),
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
    cost_x2 = simulate(
        data, mode="primary", cost_bps=2.0 * cost_bps, start_date=start_date,
        lookback_high=lookback_high, lookback_low=lookback_low,
        trend_window=trend_window, atr_window=atr_window,
        vol_window=vol_window, retest_window=retest_window,
        retest_tol_atr=retest_tol_atr, stop_atr=stop_atr,
        target_vol=target_vol, max_leverage=max_leverage)
    summary["cost_x2"] = performance(cost_x2["net"])
    benchmark = simulate(
        data, mode="benchmark", cost_bps=cost_bps, start_date=start_date,
        lookback_high=lookback_high, lookback_low=lookback_low,
        trend_window=trend_window, atr_window=atr_window,
        vol_window=vol_window, retest_window=retest_window,
        retest_tol_atr=retest_tol_atr, stop_atr=stop_atr,
        target_vol=target_vol, max_leverage=max_leverage)
    if (len(benchmark) != len(weekly)
            or not (benchmark["entry"].to_numpy() == weekly["entry"].to_numpy()).all()):
        raise ValueError("benchmark weeks do not align with primary rule")
    summary["benchmark_same_window"] = performance(benchmark["net"])
    gates = {
        "min_weeks": {"threshold": min_weeks, "value": int(len(weekly)),
                      "passed": bool(len(weekly) >= min_weeks)},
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
    print(f"{summary['label']}: weeks={summary['weeks']} "
          f"signal={summary['first_signal']}..{summary['last_exit']}")
    print(f"  net CAGR={metrics['cagr_pct']:.2f}% vol={metrics['vol_ann_pct']:.2f}% "
          f"Sharpe={metrics['sharpe']:.3f} t={metrics['t_stat']:.2f} "
          f"maxDD={metrics['max_drawdown_pct']:.1f}% win={metrics['win_rate_pct']:.1f}%")
    boot = summary["bootstrap"]
    print(f"  bootstrap 95% mean-week CI: "
          f"[{boot['ci_low_week_pct']:.4f}%, {boot['ci_high_week_pct']:.4f}%] "
          f"ann [{boot['ci_low_ann_pct']:.2f}%, {boot['ci_high_ann_pct']:.2f}%]")
    print(f"  costs: drag={summary['costs']['avg_cost_drag_week_pct']:.4f}%/wk "
          f"gross-w={summary['costs']['avg_gross_weight']:.2f} "
          f"cash-weeks={summary['costs']['cash_weeks']} "
          f"entries={summary['costs']['total_entries']} exits={summary['costs']['total_exits']}")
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
    parser = argparse.ArgumentParser(description="Volatility-scaled commodity breakout-retest lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_breakout/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2012-2026 commodity holdout")
    hold.add_argument("--raw-dir", default="state/lab_breakout/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo commodity ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_breakout/raw")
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
    summary = evaluate(panel, label="holdout_2012_2026_yahoo_commodity_etfs",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_weeks=500)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
