"""Pre-registered relative-value pairs mean-reversion lab (non-frozen utility).

The rule is a deliberately simple, causal implementation of the classic
relative-value pairs-trading idea in the primary literature:

* universe: nine fresh US-listed industry ETFs not used in any prior lab or
  official trial (KBE, XHB, XSD, IBB, IHI, IAI, IAK, IYZ, XES);
* at each week-end signal, rank the 36 pairs by Pearson correlation of daily
  simple returns over the trailing 252 trading days, keep pairs with
  correlation >= 0.50 and select the top five (tie-break: ticker symbols);
* for each selected pair, compute the z-score of the log price ratio over the
  trailing 63 trading days; if z >= +2.0 short the first leg and long the
  second, if z <= -2.0 long the first leg and short the second, otherwise flat;
* active pairs share 100% gross exposure equally, each leg receives half of
  its pair's gross (dollar-neutral book, no leverage above 100%);
* execute at the next common open and hold for one week; rebalance weekly;
* charge 10 bps one-way on turnover and 50 bps per year on short notional
  (doubled to 20 bps and 100 bps in cost stress).

The 2026-12-26 pre-registration lives in
``docs/reports/pairs-preregistration-2026-12-26.md``.  This module does not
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
    data_summary,
    load_yahoo_etf,
    prepare_panel,
)

SYMBOLS = (
    "KBE",  # SPDR S&P Bank ETF
    "XHB",  # SPDR S&P Homebuilders ETF
    "XSD",  # SPDR S&P Semiconductor ETF
    "IBB",  # iShares Biotechnology ETF
    "IHI",  # iShares U.S. Medical Devices ETF
    "IAI",  # iShares U.S. Broker-Dealers & Securities Exchanges ETF
    "IAK",  # iShares U.S. Insurance ETF
    "IYZ",  # iShares U.S. Telecommunications ETF
    "XES",  # SPDR S&P Oil & Gas Equipment & Services ETF
)
FORMATION_WINDOW = 252
Z_WINDOW = 63
MIN_CORR = 0.50
TOP_PAIRS = 5
ENTER_Z = 2.0
ONE_WAY_BPS = 10.0
BORROW_BPS = 50.0
BOOTSTRAP_BLOCK = 8
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42
HOLDOUT_START = pd.Timestamp("2008-01-01")
WARMUP = max(FORMATION_WINDOW, Z_WINDOW)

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


# -------------------------------------------------------------------- timing
def weekly_anchors(dates: pd.DatetimeIndex) -> list[int]:
    """Last common trading-day index of each ISO week."""
    last: dict[tuple[int, int], int] = {}
    for index, date in enumerate(dates):
        iso = date.isocalendar()
        key = (int(iso.year), int(iso.week))
        last[key] = index
    return sorted(last.values())


# -------------------------------------------------------------------- signal
def formation_returns(close: pd.DataFrame, sig_i: int,
                      window: int = FORMATION_WINDOW) -> pd.DataFrame | None:
    """Daily simple returns over the ``window`` days ending at ``sig_i``."""
    if window < 2 or sig_i < window:
        return None
    window_close = close.iloc[sig_i - window:sig_i + 1]
    if len(window_close) != window + 1:
        return None
    values = window_close.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values <= 0).any():
        return None
    returns = window_close.pct_change().iloc[1:]
    if len(returns) != window:
        return None
    if not np.isfinite(returns.to_numpy(dtype=float)).all():
        return None
    return returns


def pair_correlations(returns: pd.DataFrame) -> list[tuple[str, str, float]]:
    """Pearson correlations for all unordered symbol pairs."""
    symbols = list(returns.columns)
    values = returns.to_numpy(dtype=float)
    if len(symbols) < 2 or not np.isfinite(values).all():
        return []
    pairs = []
    for i in range(len(symbols)):
        for j in range(i + 1, len(symbols)):
            x = values[:, i]
            y = values[:, j]
            sx = float(np.std(x, ddof=1))
            sy = float(np.std(y, ddof=1))
            if not (math.isfinite(sx) and math.isfinite(sy)) or sx <= 1e-12 or sy <= 1e-12:
                continue
            corr = float(np.corrcoef(x, y)[0, 1])
            if not math.isfinite(corr):
                continue
            pairs.append((symbols[i], symbols[j], corr))
    return pairs


def pair_zscore(close: pd.DataFrame, a: str, b: str, sig_i: int,
                z_window: int = Z_WINDOW) -> float | None:
    """Z-score of the log price ratio over the trailing ``z_window`` days."""
    if z_window < 2 or sig_i < z_window - 1:
        return None
    start = sig_i - z_window + 1
    pa = close[a].iloc[start:sig_i + 1].to_numpy(dtype=float)
    pb = close[b].iloc[start:sig_i + 1].to_numpy(dtype=float)
    if len(pa) != z_window or len(pb) != z_window:
        return None
    if not (np.isfinite(pa).all() and np.isfinite(pb).all()):
        return None
    if (pa <= 0).any() or (pb <= 0).any():
        return None
    ratio = np.log(pa) - np.log(pb)
    mean = float(ratio.mean())
    sd = float(ratio.std(ddof=1))
    if not (math.isfinite(mean) and math.isfinite(sd)) or sd <= 1e-12:
        return None
    z = (float(ratio[-1]) - mean) / sd
    if not math.isfinite(z):
        return None
    return z


def select_pairs(close: pd.DataFrame, sig_i: int, *,
                 formation_window: int = FORMATION_WINDOW,
                 z_window: int = Z_WINDOW,
                 min_corr: float = MIN_CORR,
                 top_pairs: int = TOP_PAIRS,
                 enter_z: float = ENTER_Z) -> tuple[list[dict], dict]:
    """Select the top correlated pairs and compute their current z-scores."""
    if formation_window < 2:
        raise ValueError("formation_window must be at least 2")
    if z_window < 2:
        raise ValueError("z_window must be at least 2")
    if top_pairs < 1:
        raise ValueError("top_pairs must be positive")
    if not math.isfinite(enter_z) or enter_z <= 0:
        raise ValueError("enter_z must be positive")
    returns = formation_returns(close, sig_i, formation_window)
    pairs = pair_correlations(returns) if returns is not None else []
    qualifying = [item for item in pairs if item[2] >= min_corr]
    qualifying.sort(key=lambda item: (-item[2], item[0], item[1]))
    selected = qualifying[:top_pairs]
    details = []
    for a, b, corr in selected:
        z = pair_zscore(close, a, b, sig_i, z_window)
        active = False
        if z is not None:
            if z >= enter_z:
                active = True
            elif z <= -enter_z:
                active = True
        details.append({
            "a": a,
            "b": b,
            "corr": corr,
            "z": z,
            "active": active,
        })
    info = {
        "eligible_pairs": len(pairs),
        "qualifying_pairs": len(qualifying),
        "selected_pairs": len(details),
        "active_pairs": sum(1 for item in details if item["active"]),
        "selected": details,
    }
    return details, info


def select_weights(close: pd.DataFrame, sig_i: int, *,
                   formation_window: int = FORMATION_WINDOW,
                   z_window: int = Z_WINDOW,
                   min_corr: float = MIN_CORR,
                   top_pairs: int = TOP_PAIRS,
                   enter_z: float = ENTER_Z) -> tuple[dict[str, float], dict]:
    """Dollar-neutral equal-gross weights across active relative-value pairs."""
    weights = {symbol: 0.0 for symbol in close.columns}
    details, info = select_pairs(
        close, sig_i, formation_window=formation_window, z_window=z_window,
        min_corr=min_corr, top_pairs=top_pairs, enter_z=enter_z)
    active = [item for item in details
              if item["active"] and item["z"] is not None]
    if not active:
        info.update({"gross_w": 0.0, "long_w": 0.0, "short_w": 0.0,
                     "net_w": 0.0})
        return weights, info
    leg = 1.0 / (2.0 * len(active))
    for item in active:
        a, b, z = item["a"], item["b"], float(item["z"])
        if z >= enter_z:
            # Ratio a/b is high: short the rich first leg, long the second.
            weights[a] -= leg
            weights[b] += leg
        else:
            # Ratio a/b is low: long the cheap first leg, short the second.
            weights[a] += leg
            weights[b] -= leg
    info["gross_w"] = sum(abs(value) for value in weights.values())
    info["long_w"] = sum(value for value in weights.values() if value > 0)
    info["short_w"] = sum(-value for value in weights.values() if value < 0)
    info["net_w"] = sum(weights.values())
    return weights, info


# ---------------------------------------------------------------- simulation
def simulate(data: dict[str, pd.DataFrame], *, mode: str = "primary",
             cost_bps: float = ONE_WAY_BPS, borrow_bps: float = BORROW_BPS,
             start_date=HOLDOUT_START,
             formation_window: int = FORMATION_WINDOW,
             z_window: int = Z_WINDOW,
             min_corr: float = MIN_CORR,
             top_pairs: int = TOP_PAIRS,
             enter_z: float = ENTER_Z) -> pd.DataFrame:
    """Run the weekly pairs rule or equal-weight benchmark.

    ``mode`` is ``primary`` (pre-registered rule) or ``benchmark`` (equal
    weight weekly-rebalanced long-only basket of all instruments).  Turnover
    is charged against end-of-week drifted weights; short borrow accrues on
    short notional over the holding period.
    """
    if mode not in {"primary", "benchmark"}:
        raise ValueError(f"unknown mode: {mode}")
    if cost_bps < 0 or borrow_bps < 0:
        raise ValueError("cost_bps and borrow_bps must be non-negative")
    if formation_window < 2:
        raise ValueError("formation_window must be at least 2")
    if z_window < 2:
        raise ValueError("z_window must be at least 2")
    if top_pairs < 1:
        raise ValueError("top_pairs must be positive")
    if not math.isfinite(enter_z) or enter_z <= 0:
        raise ValueError("enter_z must be positive")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(close.columns)
    n = len(dates)
    anchors = weekly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar weeks")
    start_ts = pd.Timestamp(start_date)
    warmup = max(formation_window, z_window)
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
        holding_days = int(exit_i - entry_i)
        if mode == "benchmark":
            weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
            info = {
                "eligible_pairs": 0, "qualifying_pairs": 0,
                "selected_pairs": 0, "active_pairs": 0,
                "gross_w": 1.0, "long_w": 1.0, "short_w": 0.0, "net_w": 1.0,
            }
        else:
            weights, info = select_weights(
                close, sig_i, formation_window=formation_window,
                z_window=z_window, min_corr=min_corr, top_pairs=top_pairs,
                enter_z=enter_z)
        rec = {
            "sig": dates[sig_i],
            "entry": dates[entry_i],
            "exit": dates[exit_i],
            "holding_days": holding_days,
            "eligible_pairs": info["eligible_pairs"],
            "qualifying_pairs": info["qualifying_pairs"],
            "selected_pairs": info["selected_pairs"],
            "active_pairs": info["active_pairs"],
        }
        gross_return = 0.0
        turnover = 0.0
        borrow = 0.0
        asset_rets: dict[str, float] = {}
        for symbol in symbols:
            entry_price = float(open_[symbol].iloc[entry_i])
            exit_price = float(open_[symbol].iloc[exit_i])
            ret = exit_price / entry_price - 1.0
            asset_rets[symbol] = ret
            gross_return += weights[symbol] * ret
            turnover += abs(weights[symbol] - prev_w[symbol]) * cost_bps / 10000.0
            if weights[symbol] < 0:
                borrow += ((-weights[symbol]) * (borrow_bps / 10000.0)
                           * holding_days / 252.0)
            rec[f"{symbol}_w"] = weights[symbol]
            rec[f"{symbol}_r"] = ret
        rec["gross"] = gross_return
        rec["turnover"] = turnover
        rec["borrow"] = borrow
        rec["cost"] = turnover + borrow
        rec["net"] = gross_return - (turnover + borrow)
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


# ---------------------------------------------------------------- evaluation
HOLDOUT_WINDOWS = {
    "2008-2012": ("2008-01-01", "2013-01-01"),
    "2013-2018": ("2013-01-01", "2019-01-01"),
    "2019-2026": ("2019-01-01", "2027-01-01"),
}


def evaluate(data: dict[str, pd.DataFrame], *, label: str,
             raw_files: dict[str, Path] | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_weeks: int = 500, start_date=HOLDOUT_START,
             cost_bps: float = ONE_WAY_BPS, borrow_bps: float = BORROW_BPS,
             formation_window: int = FORMATION_WINDOW,
             z_window: int = Z_WINDOW,
             min_corr: float = MIN_CORR,
             top_pairs: int = TOP_PAIRS,
             enter_z: float = ENTER_Z) -> dict:
    weekly = simulate(
        data, mode="primary", cost_bps=cost_bps, borrow_bps=borrow_bps,
        start_date=start_date, formation_window=formation_window,
        z_window=z_window, min_corr=min_corr, top_pairs=top_pairs,
        enter_z=enter_z)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(data),
            "mode": "weekly_relative_value_pairs_mean_reversion",
            "formation_window_trading_days": formation_window,
            "z_window_trading_days": z_window,
            "min_correlation": min_corr,
            "top_pairs": top_pairs,
            "entry_z": enter_z,
            "start_date": str(pd.Timestamp(start_date).date()),
            "rebalance": "weekly at last common date of ISO week; next open",
            "one_way_cost_bps": cost_bps,
            "short_borrow_bps_ann": borrow_bps,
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
            "avg_turnover_cost_week_pct": round(float(weekly["turnover"].mean()) * 100.0, 4),
            "avg_borrow_cost_week_pct": round(float(weekly["borrow"].mean()) * 100.0, 4),
            "avg_cost_drag_week_pct": round(float(weekly["cost"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(weekly["gross_w"].mean()), 3),
            "avg_long_weight": round(float(weekly["long_w"].mean()), 3),
            "avg_short_weight": round(float(weekly["short_w"].mean()), 3),
            "avg_net_weight": round(float(weekly["net_w"].mean()), 3),
            "cash_weeks": int((weekly["active"] == 0).sum()),
            "avg_active_assets": round(float(weekly["active"].mean()), 2),
            "avg_selected_pairs": round(float(weekly["selected_pairs"].mean()), 2),
            "avg_active_pairs": round(float(weekly["active_pairs"].mean()), 2),
            "avg_holding_days": round(float(weekly["holding_days"].mean()), 2),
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
        data, mode="primary", cost_bps=2.0 * cost_bps,
        borrow_bps=2.0 * borrow_bps, start_date=start_date,
        formation_window=formation_window, z_window=z_window,
        min_corr=min_corr, top_pairs=top_pairs, enter_z=enter_z)
    summary["cost_x2"] = performance(cost_x2["net"])
    summary["cost_x2_costs"] = {
        "avg_cost_drag_week_pct": round(float(cost_x2["cost"].mean()) * 100.0, 4),
        "avg_borrow_cost_week_pct": round(float(cost_x2["borrow"].mean()) * 100.0, 4),
    }
    benchmark = simulate(
        data, mode="benchmark", cost_bps=cost_bps, borrow_bps=0.0,
        start_date=start_date, formation_window=formation_window,
        z_window=z_window, min_corr=min_corr, top_pairs=top_pairs,
        enter_z=enter_z)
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
    cost = summary["costs"]
    print(f"  costs: turnover={cost['avg_turnover_cost_week_pct']:.4f}%/wk "
          f"borrow={cost['avg_borrow_cost_week_pct']:.4f}%/wk "
          f"total={cost['avg_cost_drag_week_pct']:.4f}%/wk "
          f"gross-w={cost['avg_gross_weight']:.2f} "
          f"long={cost['avg_long_weight']:.2f} short={cost['avg_short_weight']:.2f} "
          f"net={cost['avg_net_weight']:.2f} "
          f"pairs={cost['avg_active_pairs']:.2f}/{cost['avg_selected_pairs']:.2f} "
          f"cash_weeks={cost['cash_weeks']}")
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
    parser = argparse.ArgumentParser(description="Weekly pairs mean-reversion lab")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_pairs/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2008-2026 ETF holdout")
    hold.add_argument("--raw-dir", default="state/lab_pairs/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo ETF JSON")
    fetch.add_argument("--out-dir", default="state/lab_pairs/raw")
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
    summary = evaluate(panel, label="holdout_2008_2026_yahoo_pairs_industry_etfs",
                       raw_files=raw_files, windows=HOLDOUT_WINDOWS,
                       min_weeks=500)
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
