"""Validate the tuning holdout against real broker ticks.

MetaTrader 5 returns **server-time** epochs for rates and ticks. The research
bar cache is normalised to UTC by subtracting the server offset, so this tool
converts each UTC bar back to its server-time M15 slot before matching ticks.

What it does:

1. Reads the holdout window from ``state/tuning_result.json`` (or --start/--end).
2. Fetches XAUUSD ticks in server-time chunks and aggregates per M15 bar:
   tick count, median/mean/p90/p99/max spread and a time-weighted spread.
3. Maps every server bar back to the UTC bar cache, writes a per-bar CSV and
   reports coverage plus how often the live max-spread gate would block entry.
4. Replays the live baseline over the holdout with recorded, tick-median,
   tick-p90 and tick-max spreads, keeping the study's commission and slippage.
5. Writes a JSON report and prints the comparison.

This is a per-bar variable-spread validation, not a tick-by-tick fill engine:
SL/TP still use bar OHLC with the existing conservative rules. It never places
an order and never contacts the trade server outside read-only history calls.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market import clock as market_clock                           # noqa: E402
from research import backtest as bt                                # noqa: E402
from research import tune                                          # noqa: E402
from research.measure_upgrade import floor_for, row_from           # noqa: E402

SERVER_ZONE = ZoneInfo("Europe/Athens")
BAR_SECONDS = 900
SPREAD_COLUMNS = ("spread_median", "spread_mean", "spread_p90",
                  "spread_p99", "spread_max", "spread_tw",
                  "spread_first", "spread_last")


# ------------------------------------------------------------------ time basis
def server_zone(name: str | None = None) -> ZoneInfo:
    """Resolve the broker zone, falling back to the known demo zone."""
    if not name:
        return SERVER_ZONE
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError):
        return SERVER_ZONE


def server_offset_seconds(utc_naive: pd.Timestamp,
                          zone: ZoneInfo = SERVER_ZONE) -> int:
    """Server offset (seconds east of UTC) for one UTC wall-clock instant."""
    aware = pd.Timestamp(utc_naive).tz_localize("UTC").tz_convert(zone)
    return int(aware.utcoffset().total_seconds())


def bar_server_epochs(bars: pd.DataFrame,
                      zone: ZoneInfo = SERVER_ZONE) -> np.ndarray:
    """Map UTC bar timestamps to the server-time epoch MT5 uses for ticks."""
    utc = pd.to_datetime(bars["time"])
    aware = utc.dt.tz_localize("UTC")
    # Pandas may store datetime64 in us or ns; total_seconds is unit-safe.
    epoch = (aware - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()
    offsets = aware.dt.tz_convert(zone).map(
        lambda value: int(value.utcoffset().total_seconds()))
    return (epoch.astype("int64")
            + offsets.astype("int64")).to_numpy(dtype="int64")


# ---------------------------------------------------------------- aggregation
def aggregate_ticks(ticks, point: float,
                    bar_seconds: int = BAR_SECONDS) -> pd.DataFrame:
    """Aggregate a structured tick array into per-server-bar spread stats."""
    if ticks is None or len(ticks) == 0:
        return pd.DataFrame(columns=["server_bar", "tick_count", *SPREAD_COLUMNS])
    frame = pd.DataFrame({
        "time": np.asarray(ticks["time"], dtype="int64"),
        "bid": np.asarray(ticks["bid"], dtype="float64"),
        "ask": np.asarray(ticks["ask"], dtype="float64"),
    })
    frame = frame[(frame["bid"] > 0) & (frame["ask"] >= frame["bid"])]
    if frame.empty:
        return pd.DataFrame(columns=["server_bar", "tick_count", *SPREAD_COLUMNS])
    frame["server_bar"] = (frame["time"] // bar_seconds) * bar_seconds
    frame["spread"] = (frame["ask"] - frame["bid"]) / float(point)

    rows = []
    for server_bar, group in frame.groupby("server_bar", sort=True):
        group = group.sort_values("time")
        spread = group["spread"].to_numpy(dtype="float64")
        times = group["time"].to_numpy(dtype="int64")
        # Time-weight each quote by how long it stood, capped at one minute so
        # a quiet stretch cannot dominate the whole bar.
        durations = np.diff(times, append=times[-1] + 1)
        weights = np.clip(durations, 1, 60).astype("float64")
        rows.append({
            "server_bar": int(server_bar),
            "tick_count": int(len(group)),
            "spread_median": float(np.median(spread)),
            "spread_mean": float(np.mean(spread)),
            "spread_p90": float(np.percentile(spread, 90)),
            "spread_p99": float(np.percentile(spread, 99)),
            "spread_max": float(np.max(spread)),
            "spread_tw": float(np.average(spread, weights=weights)),
            "spread_first": float(spread[0]),
            "spread_last": float(spread[-1]),
        })
    return pd.DataFrame(rows)


def merge_bar_stats(bars: pd.DataFrame, stats: pd.DataFrame,
                    zone: ZoneInfo = SERVER_ZONE) -> pd.DataFrame:
    """Attach tick stats to UTC bars by matching their server-time slot."""
    out = bars.copy()
    out["server_bar"] = bar_server_epochs(out, zone)
    if stats.empty:
        for column in ("tick_count", *SPREAD_COLUMNS):
            out[column] = 0 if column == "tick_count" else np.nan
        return out
    merged = out.merge(stats, on="server_bar", how="left")
    merged["tick_count"] = merged["tick_count"].fillna(0).astype("int64")
    return merged


def spread_values(bars: pd.DataFrame, stats: pd.DataFrame, column: str,
                  floor_points: float,
                  zone: ZoneInfo = SERVER_ZONE) -> np.ndarray:
    """Replace recorded spread with one tick-derived column, keeping gaps."""
    recorded = bars["spread"].to_numpy(dtype="float64")
    if column == "recorded" or stats.empty or column not in stats.columns:
        return recorded
    lookup = stats.set_index("server_bar")[column]
    server = bar_server_epochs(bars, zone)
    tick = pd.Series(server).map(lookup).to_numpy(dtype="float64")
    values = np.where(np.isfinite(tick), tick, recorded)
    return np.maximum(values, float(floor_points or 0.0))


# -------------------------------------------------------------------- fetching
def _chunks(start: pd.Timestamp, end: pd.Timestamp,
            hours: float) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    # Keep boundaries on bar edges so a chunk never splits an M15 bar.
    seconds = max(BAR_SECONDS,
                  int(float(hours) * 3600) // BAR_SECONDS * BAR_SECONDS)
    step = pd.Timedelta(seconds=seconds)
    out = []
    cursor = start
    while cursor < end:
        nxt = min(cursor + step, end)
        out.append((cursor, nxt))
        cursor = nxt
    return out


def fetch_tick_stats(symbol: str, start: pd.Timestamp, end: pd.Timestamp,
                     *, chunk_hours: float = 6.0, retries: int = 3,
                     zone: ZoneInfo = SERVER_ZONE) -> tuple[pd.DataFrame,
                                                           list[str]]:
    """Fetch real ticks for [start, end) and aggregate them per server bar."""
    import MetaTrader5 as mt5  # lazy: tests and offline audits need no MT5

    point = float(bt.symbol_settings(symbol)["point"])
    day = pd.Timestamp(start).normalize()
    last = pd.Timestamp(end).normalize()
    frames: list[pd.DataFrame] = []
    missing: list[str] = []
    if not mt5.initialize():
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    try:
        while day <= last:
            day_end = day + pd.Timedelta(days=1)
            off_start = server_offset_seconds(day, zone)
            off_end = server_offset_seconds(day_end, zone)
            server_start = day + pd.Timedelta(seconds=off_start)
            server_end = day_end + pd.Timedelta(seconds=off_end)
            for chunk_start, chunk_end in _chunks(server_start, server_end,
                                                  chunk_hours):
                # MT5 reads the wall-clock components as server time.
                query_start = chunk_start.tz_localize("UTC")
                query_end = chunk_end.tz_localize("UTC")
                ticks = None
                for attempt in range(max(1, retries)):
                    ticks = mt5.copy_ticks_range(
                        symbol, query_start.to_pydatetime(),
                        query_end.to_pydatetime(), mt5.COPY_TICKS_ALL)
                    if ticks is not None:
                        break
                    if attempt + 1 < retries:
                        time.sleep(2.0)
                if ticks is None:
                    missing.append(str(chunk_start))
                    print(f"  ticks missing {chunk_start} -> {chunk_end}: "
                          f"{mt5.last_error()}", flush=True)
                    continue
                part = aggregate_ticks(ticks, point)
                if not part.empty:
                    frames.append(part)
            day = day_end
    finally:
        mt5.shutdown()
    if not frames:
        return pd.DataFrame(columns=["server_bar", "tick_count",
                                     *SPREAD_COLUMNS]), missing
    stats = (pd.concat(frames, ignore_index=True)
             .sort_values(["server_bar", "tick_count"])
             .drop_duplicates("server_bar", keep="last")
             .reset_index(drop=True))
    return stats, missing


# --------------------------------------------------------------------- replay
def replay_variant(bars: pd.DataFrame, votes: np.ndarray, confs: np.ndarray,
                   agents: list[str], cfg: dict, costs: dict,
                   stats: pd.DataFrame, *, column: str, floor: float,
                   symbol: str, timeframe: str,
                   zone: ZoneInfo = SERVER_ZONE) -> dict:
    """Replay the live baseline over one window with a spread source."""
    bars = bars.copy()
    if column != "recorded":
        bars["spread"] = spread_values(bars, stats, column, floor, zone)
    baseline = tune.baseline_candidate(cfg)
    variant_cfg = baseline.apply(cfg)
    result = bt.replay(
        bars, bt.symbol_settings(symbol), variant_cfg,
        votes, confs, list(agents), baseline.weight_map, baseline.threshold,
        dead_market_ratio=baseline.dead_market,
        start=0, end=len(bars), symbol=symbol, timeframe=timeframe,
        commission_per_lot=float(costs["commission_per_lot_round_turn"]),
        slippage_points=float(costs["slippage_points"]),
        spread_floor_points=float(floor),
        start_equity=float(costs["start_equity"]),
    )
    metrics = bt.metrics(result["trades"], result["curve"],
                         timeframe=timeframe,
                         start_equity=result.get("start_equity"))
    row = row_from(metrics, result["trades"])
    effective = np.maximum(bars["spread"].to_numpy(dtype="float64"),
                           float(floor or 0.0))
    row.update({
        "spread_source": column,
        "spread_floor_points": float(floor),
        "effective_spread_median": round(float(np.median(effective)), 2),
        "effective_spread_p90": round(float(np.percentile(effective, 90)), 2),
        "bars": len(bars),
    })
    return row


def _summary(frame: pd.DataFrame) -> dict:
    covered = frame[frame["tick_count"] > 0]
    if covered.empty:
        return {"covered_bars": 0}
    return {
        "covered_bars": int(len(covered)),
        "tick_count": int(covered["tick_count"].sum()),
        "median_of_bar_medians": round(float(covered["spread_median"].median()), 2),
        "p90_of_bar_medians": round(float(covered["spread_median"].quantile(0.9)), 2),
        "max_bar_median": round(float(covered["spread_median"].max()), 2),
        "max_tick_spread": round(float(covered["spread_max"].max()), 2),
        "median_time_weighted": round(float(covered["spread_tw"].median()), 2),
    }


# ----------------------------------------------------------------------- main
def _holdout(result_path: str) -> tuple[tuple[int, int], pd.Timestamp, pd.Timestamp]:
    with open(result_path, encoding="utf-8") as handle:
        payload = json.load(handle)
    split = payload["split"]
    dates = payload["split_dates"]["holdout"]
    window = (int(split["holdout_start"]), int(split["holdout_end"]))
    return window, pd.Timestamp(dates["start"]), pd.Timestamp(dates["end"])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate the tuning holdout with real MT5 tick spreads")
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--timeframe", default="M15")
    parser.add_argument("--result", default=os.path.join(
        bt.STATE, "tuning_result.json"))
    parser.add_argument("--start", default=None, help="UTC ISO start override")
    parser.add_argument("--end", default=None, help="UTC ISO end override")
    parser.add_argument("--stats", default=None,
                        help="per-bar tick stats CSV (default: state/tick_*.csv)")
    parser.add_argument("--force", action="store_true",
                        help="re-fetch ticks even when the stats CSV exists")
    parser.add_argument("--chunk-hours", type=float, default=6.0)
    parser.add_argument("--max-spread-points", type=float, default=80.0,
                        help="live XAUUSD max-spread gate for the audit")
    parser.add_argument("--out", default=os.path.join(
        bt.STATE, "tick_spread_validation.json"))
    args = parser.parse_args()

    symbol = args.symbol.upper()
    timeframe = args.timeframe.upper()
    window, split_start, split_end = _holdout(args.result)
    start = pd.Timestamp(args.start) if args.start else split_start
    end = pd.Timestamp(args.end) if args.end else split_end
    if start >= end:
        raise SystemExit("start must be before end")

    cache = bt.load_signals(symbol, timeframe)
    # Prefer the zone the bar cache was normalised with; it is the only zone
    # that maps these UTC timestamps back to their original server slots.
    tz_name = (cache.get("server_timezone")
               or market_clock.load_server_timezone()
               or SERVER_ZONE.key)
    zone = server_zone(tz_name)
    window_df = cache["df"].iloc[window[0]:window[1]].copy()
    window_df["time"] = pd.to_datetime(window_df["time"])
    mask = ((window_df["time"] >= start)
            & (window_df["time"] <= end)).to_numpy()
    if not mask.any():
        raise SystemExit("no cached bars in the requested window")
    positions = np.flatnonzero(mask) + int(window[0])
    bars = window_df.loc[mask].reset_index(drop=True)
    votes = cache["votes"][positions]
    confs = cache["confs"][positions]

    default_stats = os.path.join(
        bt.STATE,
        f"tick_{symbol}_{timeframe}_{start:%Y%m%d}_{end:%Y%m%d}.csv")
    stats_path = args.stats or default_stats
    missing: list[str] = []
    if args.force or not os.path.exists(stats_path):
        print(f"fetching real {symbol} ticks {start} -> {end} ...", flush=True)
        stats, missing = fetch_tick_stats(
            symbol, start, end, chunk_hours=args.chunk_hours, zone=zone)
        os.makedirs(os.path.dirname(os.path.abspath(stats_path)), exist_ok=True)
        stats.to_csv(stats_path, index=False)
    else:
        stats = pd.read_csv(stats_path)
        print(f"using cached tick stats {stats_path}", flush=True)

    merged = merge_bar_stats(bars, stats, zone)
    merged.to_csv(stats_path.replace(".csv", "_bars.csv"), index=False)
    summary = _summary(merged)
    covered = merged[merged["tick_count"] > 0]
    gate = float(args.max_spread_points)
    gate_audit = {
        "max_spread_points": gate,
        "bars_median_above_gate": int((covered["spread_median"] > gate).sum()),
        "bars_p90_above_gate": int((covered["spread_p90"] > gate).sum()),
        "bars_max_above_gate": int((covered["spread_max"] > gate).sum()),
        "pct_median_above_gate": round(
            float((covered["spread_median"] > gate).mean() * 100), 2)
        if len(covered) else 0.0,
        "pct_p90_above_gate": round(
            float((covered["spread_p90"] > gate).mean() * 100), 2)
        if len(covered) else 0.0,
    }
    recorded = {
        "median": round(float(bars["spread"].median()), 2),
        "p90": round(float(bars["spread"].quantile(0.9)), 2),
        "max": round(float(bars["spread"].max()), 2),
    }

    cfg = json.load(open(os.path.join(bt.ROOT, "config.json"),
                         encoding="utf-8"))
    costs = tune.resolve_costs(cfg)
    floor = floor_for(costs, symbol)
    variants = [
        ("recorded", "recorded", floor),
        ("tick_median", "spread_median", floor),
        ("tick_time_weighted", "spread_tw", floor),
        ("tick_close", "spread_last", floor),
        ("tick_p90", "spread_p90", floor),
        ("tick_p99", "spread_p99", floor),
        ("tick_max", "spread_max", floor),
        ("tick_p90_no_floor", "spread_p90", 0.0),
    ]
    rows = []
    for label, column, variant_floor in variants:
        row = replay_variant(
            bars, votes, confs, list(cache["agents"]), cfg, costs, stats,
            column=column, floor=variant_floor, symbol=symbol,
            timeframe=timeframe, zone=zone)
        row["label"] = label
        rows.append(row)

    report = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "symbol": symbol,
        "timeframe": timeframe,
        "window": {
            "start": str(start), "end": str(end), "bars": int(len(bars)),
            "indices": [int(window[0]), int(window[1])],
        },
        "time_basis": {
            "bars": "utc",
            "ticks": "mt5_server_time_epoch",
            "server_timezone": tz_name,
            "note": ("each UTC bar is converted to its server-time M15 slot "
                     "before matching ticks"),
        },
        "costs": {
            "commission_per_lot_round_turn": float(
                costs["commission_per_lot_round_turn"]),
            "slippage_points": float(costs["slippage_points"]),
            "spread_floor_points": float(floor),
            "start_equity": float(costs["start_equity"]),
        },
        "coverage": {
            "bars": int(len(bars)),
            "covered_bars": int(summary.get("covered_bars", 0)),
            "coverage_pct": round(
                float(summary.get("covered_bars", 0)) / len(bars) * 100, 2),
            "missing_chunks": missing,
        },
        "recorded_spread": recorded,
        "tick_spread": summary,
        "max_spread_gate": gate_audit,
        "replays": rows,
        "stats_path": str(stats_path),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=1, default=str)
        handle.write("\n")

    print(f"bars {len(bars)} | tick coverage {report['coverage']['coverage_pct']}% "
          f"| missing chunks {len(missing)}")
    print(f"recorded spread median/p90/max: {recorded['median']}/"
          f"{recorded['p90']}/{recorded['max']} pts")
    print(f"tick spread median/p90/max: "
          f"{summary.get('median_of_bar_medians')}/"
          f"{summary.get('p90_of_bar_medians')}/"
          f"{summary.get('max_tick_spread')} pts")
    print(f"max-spread gate {gate:.0f} pts: median above "
          f"{gate_audit['pct_median_above_gate']}% | p90 above "
          f"{gate_audit['pct_p90_above_gate']}%")
    print()
    print("%-22s %7s %11s %6s %9s %10s" % (
        "spread source", "trades", "pnl", "pf", "expectancy", "maxDD"))
    for row in rows:
        print("%-22s %7d %+11.2f %6.2f %+9.2f %10.2f" % (
            row["label"], int(row["trades"]), float(row["pnl"]),
            float(row["profit_factor"]), float(row["avg_pnl_per_trade"]),
            float(row["max_drawdown"])))
    print(f"\nreport -> {args.out}")


if __name__ == "__main__":
    main()
