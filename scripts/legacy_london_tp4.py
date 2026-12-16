"""Pre-registered fresh-forward evaluator for the London + 4-ATR candidate.

The trial id, frozen candidate, cutoff, earliest evaluation date, costs and
gates are copied from
``docs/reports/legacy-london-tp4-forward-trial-2026-12-16.md``.  This module
never changes ``config.json``, never places an order and never promotes a
strategy.

Usage:
  python -m scripts.legacy_london_tp4 collect
  python -m scripts.legacy_london_tp4 status
  python -m scripts.legacy_london_tp4 evaluate --record

``collect`` fetches fresh XAUUSD M15 bars into the dedicated ``trial1`` cache
and rebuilds its signal cache.  It refuses to run before the cutoff.
``evaluate`` refuses to run before 2027-01-27 23:59 UTC, replays the pinned
baseline and candidate on the same fresh bars, applies every pre-registered
gate (including the tick-median spread sensitivity when ticks exist) and can
append the result to the trial registry.  Research only: the live runner
never imports this module.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys
import time
from typing import Callable, Iterable

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from research import backtest as bt                              # noqa: E402
from research import manifest as repro                           # noqa: E402
from research import trials as trial_registry                    # noqa: E402
from research import validation                                  # noqa: E402

STATE = bt.STATE

TRIAL_ID = (
    "2026-12-16-legacy-london-tp4-on-xauusd-m15-restricting-legacy-consens"
)
FAMILY = "legacy_london_tp4"
HYPOTHESIS = (
    "On XAUUSD M15, restricting legacy consensus-path entries to London and "
    "overlap sessions (07:00-16:00 UTC) and widening the ATR take-profit "
    "from 3.0 to 4.0 ATR improves net per-trade expectancy and drawdown "
    "versus the unchanged baseline in fresh forward bars, without changing "
    "stops, sizing, risk caps, consensus logic or the AI veto."
)

SYMBOL = "XAUUSD"
TIMEFRAME = "M15"
CACHE_TAG = "trial1"
CUTOFF_UTC = "2026-12-16 23:59:00"
EARLIEST_EVALUATION_UTC = "2027-01-27 23:59:00"

MIN_TRADES = 100
MIN_PROFIT_FACTOR = 1.10
BOOTSTRAP_CI_LOWER_GT = -0.05
N_BOOTSTRAP = 5000
BOOTSTRAP_BLOCK_SIZE = 1
SEED = 42
WARMUP_DAYS = 12
MAX_CACHE_AGE_DAYS = 4.0

COSTS = {
    "spread_floor_points": 20.0,
    "commission_per_lot": 7.0,
    "slippage_points": 2.0,
    "start_equity": float(bt.DEFAULT_EQUITY),
}

BASE_OVERRIDES = {
    "agents": {"atr_tp_mult": 3.0},
    "risk": {"trading_hours_utc": [0, 24]},
}
CANDIDATE_OVERRIDES = {
    "agents": {"atr_tp_mult": 4.0},
    "risk": {"trading_hours_utc": [7, 16]},
}
CANDIDATE_SESSIONS = frozenset({"london", "overlap"})

# Every value below is frozen by the protocol.  The two candidate values
# (atr_tp_mult, trading_hours_utc) are applied explicitly by ``apply_variant``
# and are not checked here because they differ between baseline and candidate.
FROZEN = {
    "agents": {
        # Vote-generating indicator/agent parameters: the tagged signal cache
        # is built from config.json, so any drift here would silently change
        # the baseline signals.
        "ema_fast": 12,
        "ema_slow": 34,
        "rsi_period": 14,
        "atr_period": 14,
        "rsi_overbought": 70,
        "rsi_oversold": 30,
        "breakout_lookback": 24,
        "atr_sl_mult": 1.5,
        "consensus_threshold": 0.3,
        "weight_trend": 1.1,
        "weight_momentum": 0.9,
        "weight_reversion": 0.4,
        "weight_breakout": 1.0,
        "weight_pullback": 0.6,
    },
    "risk": {
        "risk_percent_per_trade": 0.5,
        "fixed_lot": 0.0,
        "max_notional_leverage_per_position": 2.5,
        "max_positions": 2,
        "max_open_same_symbol": 1,
        "breakeven_atr": 1.0,
        "trailing_atr": 1.0,
        "trailing_step_atr": 0.25,
        "partial_close_enabled": True,
        "partial_close_at_r": 1.0,
        "partial_close_pct": 50.0,
        "time_stop_minutes": 0.0,
        "dead_market_atr_ratio": 0.62,
        "min_gap_seconds_between_same_symbol_trades": 300,
    },
}

PREREGISTRATION = {
    "trial_id": TRIAL_ID,
    "family": FAMILY,
    "hypothesis": HYPOTHESIS,
    "cutoff_utc": CUTOFF_UTC,
    "earliest_evaluation_utc": EARLIEST_EVALUATION_UTC,
    "window": "fresh XAUUSD M15 bars strictly after 2026-12-16 23:59 UTC",
    "cache_tag": CACHE_TAG,
    "symbol": SYMBOL,
    "timeframe": TIMEFRAME,
    "min_closed_trades": MIN_TRADES,
    "expectancy_r_gt": 0.0,
    "beats_baseline_expectancy_r": True,
    "profit_factor_gt": MIN_PROFIT_FACTOR,
    "profit_factor_metric": (
        "USD profit_factor from research.backtest.metrics (the filter-study "
        "PF column); R-based PF is reported for information only"
    ),
    "max_drawdown_lt_baseline": True,
    "bootstrap_ci_lower_gt": BOOTSTRAP_CI_LOWER_GT,
    "bootstrap_resamples": N_BOOTSTRAP,
    "bootstrap_seed": SEED,
    "bootstrap_block_size": BOOTSTRAP_BLOCK_SIZE,
    "bootstrap_method": (
        "percentile bootstrap of candidate trade R, i.i.d. resampling "
        "(block size 1), 5,000 resamples, seed 42"
    ),
    "tick_spread_sensitivity_expectancy_r_gt": 0.0,
    "baseline_overrides": BASE_OVERRIDES,
    "candidate_overrides": CANDIDATE_OVERRIDES,
    "candidate_sessions": sorted(CANDIDATE_SESSIONS),
    "costs": {
        "spread_points": COSTS["spread_floor_points"],
        "slippage_points": COSTS["slippage_points"],
        "commission_per_lot_round_turn": COSTS["commission_per_lot"],
        "start_equity": COSTS["start_equity"],
    },
}

COLLECTION_OUT = os.path.join(STATE, "legacy_london_tp4_collection.json")
EVALUATION_OUT = os.path.join(STATE, "legacy_london_tp4_evaluation.json")
TICK_STATS_OUT = os.path.join(STATE, f"tick_{SYMBOL}_{TIMEFRAME}_{CACHE_TAG}.csv")


# ------------------------------------------------------------------- time
def _now(value=None) -> pd.Timestamp:
    if value is None:
        stamp = pd.Timestamp.now(tz="UTC")
    else:
        stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert("UTC").tz_localize(None)
    return stamp


def _cutoff() -> pd.Timestamp:
    return pd.Timestamp(CUTOFF_UTC)


def _earliest_evaluation() -> pd.Timestamp:
    return pd.Timestamp(EARLIEST_EVALUATION_UTC)


def check_evaluation_open(now=None) -> pd.Timestamp:
    """Raise unless the pre-registered earliest evaluation time has passed."""
    current = _now(now)
    if current < _earliest_evaluation():
        raise RuntimeError(
            f"pre-registered evaluation cannot run before "
            f"{EARLIEST_EVALUATION_UTC} UTC; no interim peeking at R or PnL"
        )
    return current


def check_cache_fresh(cache: dict, now=None,
                      max_age_days: float = MAX_CACHE_AGE_DAYS) -> pd.Timestamp:
    """Refuse to evaluate a stale partial cache as if it were the window."""
    current = _now(now)
    if not isinstance(cache, dict) or "df" not in cache:
        raise ValueError("signal cache is missing its data frame")
    frame = cache["df"]
    if frame is None or len(frame) == 0 or "time" not in frame.columns:
        raise ValueError("signal cache has no bars")
    stamps = pd.to_datetime(frame["time"])
    if getattr(stamps.dt, "tz", None) is not None:
        stamps = stamps.dt.tz_convert("UTC").dt.tz_localize(None)
    last = stamps.max()
    if pd.isna(last):
        raise ValueError("signal cache has no valid timestamps")
    age_days = (current - last).total_seconds() / 86400.0
    if age_days > float(max_age_days):
        raise RuntimeError(
            f"trial1 cache is stale: last bar {last} is {age_days:.1f} days "
            f"before {current} UTC (> {max_age_days:.1f}d); collect fresh "
            f"bars before evaluating"
        )
    return current


def collection_days(now=None, cutoff: str = CUTOFF_UTC) -> int:
    """Calendar days to fetch, always including pre-cutoff warmup bars."""
    current = _now(now)
    cut = pd.Timestamp(cutoff)
    elapsed = max(0.0, (current - cut).total_seconds())
    span = int(math.ceil(elapsed / 86400.0))
    return int(WARMUP_DAYS + max(1, span))


# ---------------------------------------------------------------- window
def window_summary(frame: pd.DataFrame, cutoff: str = CUTOFF_UTC) -> dict:
    """Validate the fresh trial window and report its indices/period."""
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("cannot evaluate empty bars")
    if "time" not in frame.columns:
        raise ValueError("bars must contain a 'time' column")
    stamps = pd.to_datetime(frame["time"])
    if getattr(stamps.dt, "tz", None) is not None:
        stamps = stamps.dt.tz_convert("UTC").dt.tz_localize(None)
    if stamps.isna().any():
        raise ValueError("bar timestamps contain missing values")
    if len(stamps) > 1 and not stamps.is_monotonic_increasing:
        raise ValueError("bar timestamps must be sorted ascending")
    if stamps.duplicated().any():
        raise ValueError("bar timestamps contain duplicates")
    cut = pd.Timestamp(cutoff)
    mask = (stamps > cut).to_numpy()
    if not mask.any():
        raise ValueError(f"no bars strictly after {cutoff} UTC")
    start = int(np.flatnonzero(mask)[0])
    if start < bt.DEFAULT_BARS_HISTORY:
        raise ValueError(
            f"insufficient warmup before {cutoff} UTC: {start} bars < "
            f"{bt.DEFAULT_BARS_HISTORY}"
        )
    fresh_bars = int(len(frame) - start)
    return {
        "start_index": start,
        "bars": fresh_bars,
        "fresh_bars": fresh_bars,
        "total_bars": int(len(frame)),
        "warmup_bars": start,
        "period": [str(stamps.iloc[start]), str(stamps.iloc[-1])],
    }


# -------------------------------------------------------------- variants
def _same_value(actual, expected) -> bool:
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual is expected
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return math.isclose(float(actual), float(expected),
                            rel_tol=0.0, abs_tol=1e-9)
    return actual == expected


def apply_variant(cfg: dict, variant: str) -> dict:
    """Return a deep copy with only the frozen baseline/candidate overrides."""
    if variant not in ("baseline", "candidate"):
        raise ValueError(f"unknown variant {variant!r}")
    if not isinstance(cfg, dict):
        raise ValueError("config must be a JSON object")
    for section, expected_values in FROZEN.items():
        section_cfg = cfg.get(section)
        if not isinstance(section_cfg, dict):
            raise ValueError(f"frozen config section missing: {section}")
        for key, expected in expected_values.items():
            actual = section_cfg.get(key)
            if not _same_value(actual, expected):
                raise ValueError(
                    f"frozen config parameter {section}.{key} drifted: "
                    f"expected {expected!r}, got {actual!r}"
                )
    out = copy.deepcopy(cfg)
    overrides = (BASE_OVERRIDES if variant == "baseline"
                 else CANDIDATE_OVERRIDES)
    for section, values in overrides.items():
        out.setdefault(section, {}).update(copy.deepcopy(values))
    return out


def load_pinned_config(path: str | None = None) -> dict:
    """Load config.json and fail loudly if any frozen parameter drifted."""
    cfg_path = path or os.path.join(ROOT, "config.json")
    with open(cfg_path, "r", encoding="utf-8") as handle:
        cfg = json.load(handle)
    for name in ("baseline", "candidate"):
        apply_variant(cfg, name)
    return cfg


def registered_trial(path: str | None = None) -> dict | None:
    """Return the latest registry row for this pre-registered trial."""
    rows = {row.get("trial_id"): row
            for row in trial_registry.load_trials(
                path=path or trial_registry.DEFAULT_PATH)}
    return rows.get(TRIAL_ID)


def check_source_digest(root: str | None = None,
                        path: str | None = None) -> str:
    """Fail loudly if the hashable source tree drifted from registration.

    The pre-registered trial pins ``code_digest``.  The evaluator script itself
    lives outside the hashed source tree and is hashed separately in the
    evaluation manifest, so any drift here means the signal/replay engine was
    changed after pre-registration.
    """
    row = registered_trial(path)
    if row is None:
        raise RuntimeError(
            f"pre-registered trial {TRIAL_ID} is missing from the registry")
    expected = str(row.get("code_digest") or "")
    if not expected:
        raise RuntimeError(
            f"pre-registered trial {TRIAL_ID} has no registered code_digest")
    actual = repro.source_digest(root or ROOT)
    if actual != expected:
        raise RuntimeError(
            f"source digest drift: registered code_digest {expected} != "
            f"current source_digest {actual}; refusing to evaluate outside "
            f"the pre-registered source tree")
    return actual


# ------------------------------------------------------------- replaying
def _finite_r(trades: Iterable[dict]) -> list[float]:
    values = []
    for trade in trades or []:
        value = trade.get("r_multiple")
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            values.append(number)
    return values


def bootstrap_candidate_ci(values: Iterable[float]) -> dict:
    """Percentile bootstrap CI for candidate mean R (pre-registered)."""
    sample = [float(value) for value in values
              if value is not None and math.isfinite(float(value))]
    result = validation.bootstrap_mean_interval(
        sample, n_bootstrap=N_BOOTSTRAP, confidence=0.95,
        block_size=BOOTSTRAP_BLOCK_SIZE, seed=SEED)
    return {
        "n": int(result.get("n") or 0),
        "mean": result.get("mean"),
        "low": result.get("low"),
        "high": result.get("high"),
        "confidence": 0.95,
        "n_bootstrap": N_BOOTSTRAP,
        "block_size": BOOTSTRAP_BLOCK_SIZE,
        "seed": SEED,
    }


def _summarize(trades: list[dict], curve: list[float], timeframe: str,
               start_equity: float | None) -> tuple[dict, float | None,
                                                      list[float]]:
    metrics = bt.metrics(trades, curve, timeframe=timeframe,
                         start_equity=start_equity)
    rs = _finite_r(trades)
    raw_mean = (sum(rs) / len(rs)) if rs else None
    wins = [value for value in rs if value > 0]
    losses = [value for value in rs if value <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pf_r = (gross_win / gross_loss if gross_loss > 0
            else (99.0 if gross_win > 0 else 0.0))
    exits: dict[str, int] = {}
    for trade in trades:
        key = str(trade.get("exit_why") or "unknown")
        exits[key] = exits.get(key, 0) + 1
    summary = {
        "trades": int(metrics["trades"]),
        "r_trades": len(rs),
        "win_rate_pct": metrics["win_rate_pct"],
        "pnl": metrics["pnl"],
        "profit_factor": metrics["profit_factor"],
        "profit_factor_r": round(pf_r, 4),
        "expectancy_r": (round(raw_mean, 6)
                         if raw_mean is not None else None),
        "expectancy_usd": metrics["expectancy_usd"],
        "max_drawdown": metrics["max_drawdown"],
        "max_drawdown_pct": metrics["max_drawdown_pct"],
        "final_equity": metrics["final_equity"],
        "return_pct": metrics["return_pct"],
        "sharpe_annualized": metrics["sharpe_annualized"],
        "exits": dict(sorted(exits.items())),
    }
    return summary, raw_mean, rs


def _replay_variant(cache: dict, cfg: dict, variant: str, *, start: int,
                    end: int, replay_fn: Callable, settings_fn: Callable,
                    bars_frame: pd.DataFrame | None = None) -> tuple[dict, dict]:
    variant_cfg = apply_variant(cfg, variant)
    frame = cache["df"] if bars_frame is None else bars_frame
    names = list(cache.get("agents") or [])
    agents_cfg = variant_cfg["agents"]
    risk_cfg = variant_cfg["risk"]
    weights = {name: float(agents_cfg.get(f"weight_{name}", 1.0))
               for name in names}
    threshold = float(agents_cfg["consensus_threshold"])
    dead_market = float(risk_cfg.get("dead_market_atr_ratio", 0.62))
    timeframe = str(cache.get("timeframe") or TIMEFRAME).upper()
    session_allow = (set(CANDIDATE_SESSIONS) if variant == "candidate"
                     else None)
    result = replay_fn(
        frame, settings_fn(SYMBOL), variant_cfg, cache["votes"],
        cache["confs"], names, weights, threshold,
        dead_market_ratio=dead_market, start=int(start), end=int(end),
        symbol=SYMBOL, timeframe=timeframe,
        commission_per_lot=float(COSTS["commission_per_lot"]),
        slippage_points=float(COSTS["slippage_points"]),
        spread_floor_points=float(COSTS["spread_floor_points"]),
        bars_history=bt.DEFAULT_BARS_HISTORY,
        start_equity=float(COSTS["start_equity"]),
        session_allow=session_allow,
    )
    return result, variant_cfg


def _tick_sensitivity(cache: dict, cfg: dict, *, start: int, end: int,
                      tick_stats: pd.DataFrame | None, tick_zone: str | None,
                      replay_fn: Callable, settings_fn: Callable) -> dict | None:
    if tick_stats is None or not isinstance(tick_stats, pd.DataFrame) \
            or tick_stats.empty:
        return None
    from scripts.tick_spread_audit import (merge_bar_stats, server_zone,
                                           spread_values)
    frame = cache["df"]
    if "time" not in frame.columns or "spread" not in frame.columns:
        return None
    zone_name = (tick_zone or cache.get("server_timezone")
                 or "Europe/Athens")
    zone = server_zone(zone_name)
    fresh = frame.iloc[start:end].copy().reset_index(drop=True)
    if not pd.api.types.is_datetime64_any_dtype(fresh["time"]):
        fresh["time"] = pd.to_datetime(fresh["time"])
    merged = merge_bar_stats(fresh, tick_stats, zone)
    covered = int((merged["tick_count"] > 0).sum())
    if covered <= 0:
        return None
    tick_frame = frame.copy()
    tick_frame["spread"] = spread_values(
        tick_frame, tick_stats, "spread_median",
        COSTS["spread_floor_points"], zone)
    timeframe = str(cache.get("timeframe") or TIMEFRAME).upper()
    result, _ = _replay_variant(
        cache, cfg, "candidate", start=start, end=end, replay_fn=replay_fn,
        settings_fn=settings_fn, bars_frame=tick_frame)
    summary, raw_mean, _ = _summarize(
        list(result.get("trades") or []), list(result.get("curve") or []),
        timeframe, result.get("start_equity"))
    return {
        "source": "tick_median",
        "tick_zone": zone_name,
        "bars": int(len(fresh)),
        "covered_bars": covered,
        "coverage_pct": round(covered / max(1, len(fresh)) * 100.0, 2),
        "candidate": summary,
        "_expectancy_r_raw": raw_mean,
    }


def _gate(name: str, passed: bool, detail: str, *,
          required: bool = True, status: str | None = None) -> dict:
    state = status or ("pass" if passed else "fail")
    return {
        "name": name,
        "required": bool(required),
        "passed": None if not required and state == "not_applicable"
        else bool(passed),
        "status": state,
        "detail": detail,
    }


def _fmt(value, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):+.{digits}f}"


def evaluate(cache: dict, cfg: dict, *, replay_fn: Callable = bt.replay,
             settings_fn: Callable = bt.symbol_settings,
             tick_stats: pd.DataFrame | None = None,
             tick_zone: str | None = None,
             cutoff: str = CUTOFF_UTC) -> dict:
    """Replay baseline vs candidate on fresh bars and apply all gates."""
    if not isinstance(cache, dict) or "df" not in cache:
        raise ValueError("signal cache is missing its data frame")
    summary = window_summary(cache.get("df"), cutoff)
    start = int(summary["start_index"])
    frame = cache["df"]
    end = int(len(frame))
    timeframe = str(cache.get("timeframe") or TIMEFRAME).upper()

    base_res, base_cfg = _replay_variant(
        cache, cfg, "baseline", start=start, end=end, replay_fn=replay_fn,
        settings_fn=settings_fn)
    cand_res, cand_cfg = _replay_variant(
        cache, cfg, "candidate", start=start, end=end, replay_fn=replay_fn,
        settings_fn=settings_fn)
    base_trades = list(base_res.get("trades") or [])
    cand_trades = list(cand_res.get("trades") or [])
    base_summary, base_raw, _ = _summarize(
        base_trades, list(base_res.get("curve") or []), timeframe,
        base_res.get("start_equity"))
    cand_summary, cand_raw, cand_rs = _summarize(
        cand_trades, list(cand_res.get("curve") or []), timeframe,
        cand_res.get("start_equity"))
    boot = bootstrap_candidate_ci(cand_rs)

    trades_ok = cand_summary["trades"] >= MIN_TRADES
    positive_ok = cand_raw is not None and cand_raw > 0.0
    beats_ok = (cand_raw is not None and base_raw is not None
                and cand_raw > base_raw)
    pf_ok = cand_summary["profit_factor"] > MIN_PROFIT_FACTOR
    dd_ok = cand_summary["max_drawdown"] < base_summary["max_drawdown"]
    boot_low = boot.get("low")
    boot_ok = boot_low is not None and float(boot_low) > BOOTSTRAP_CI_LOWER_GT

    gates = [
        _gate(
            "min_closed_trades", trades_ok,
            f"{cand_summary['trades']} candidate closed trades >= {MIN_TRADES}",
        ),
        _gate(
            "positive_candidate_expectancy_r", positive_ok,
            f"candidate expectancy_r {_fmt(cand_raw)} > 0",
        ),
        _gate(
            "candidate_beats_baseline_expectancy_r", beats_ok,
            f"candidate {_fmt(cand_raw)} > baseline {_fmt(base_raw)}",
        ),
        _gate(
            "candidate_profit_factor", pf_ok,
            f"candidate profit_factor (USD) "
            f"{cand_summary['profit_factor']} > {MIN_PROFIT_FACTOR}",
        ),
        _gate(
            "candidate_lower_max_drawdown", dd_ok,
            f"candidate max_drawdown ${cand_summary['max_drawdown']:.2f} < "
            f"baseline ${base_summary['max_drawdown']:.2f}",
        ),
        _gate(
            "candidate_bootstrap_ci_lower", boot_ok,
            f"95% bootstrap lower {_fmt(boot_low)} > "
            f"{BOOTSTRAP_CI_LOWER_GT}",
        ),
    ]

    tick_info = _tick_sensitivity(
        cache, cfg, start=start, end=end, tick_stats=tick_stats,
        tick_zone=tick_zone, replay_fn=replay_fn, settings_fn=settings_fn)
    if tick_info is None:
        gates.append(_gate(
            "tick_spread_sensitivity", False,
            "not applicable: no tick archive coverage for the fresh window",
            required=False, status="not_applicable"))
    else:
        tick_raw = tick_info.pop("_expectancy_r_raw", None)
        tick_ok = tick_raw is not None and tick_raw > 0.0
        gates.append(_gate(
            "tick_spread_sensitivity", tick_ok,
            f"candidate expectancy_r {_fmt(tick_raw)} > 0 with tick-median "
            f"spread (coverage {tick_info['coverage_pct']}% of fresh bars)",
        ))

    all_passed = all(bool(gate["passed"]) for gate in gates
                     if gate["required"])
    decision = "pass" if all_passed else "fail"
    verdict = (
        "PASS — all pre-registered gates cleared; research evidence only, "
        "not live authorisation"
        if all_passed else
        "FAIL — one or more pre-registered gates missed; NO CHANGE"
    )

    fresh_frame = frame.iloc[start:end]
    data = repro.data_summary(
        fresh_frame,
        source_path=bt.bars_path(SYMBOL, timeframe, CACHE_TAG),
        root=ROOT)
    inputs = {
        "evaluator_script": repro.file_summary(
            os.path.abspath(__file__), root=ROOT),
        "symbol_settings": repro.file_summary(
            os.path.join(STATE, "bt_settings.json"), root=ROOT),
        f"{SYMBOL}_trial_signal_cache": repro.file_summary(
            bt.signals_path(SYMBOL, timeframe, CACHE_TAG), root=ROOT),
        f"{SYMBOL}_trial_bar_cache": repro.file_summary(
            bt.bars_path(SYMBOL, timeframe, CACHE_TAG), root=ROOT),
    }
    parameters = dict(PREREGISTRATION)
    parameters.update({
        "baseline_config_sha256": repro.config_summary(base_cfg)["sha256"],
        "candidate_config_sha256": repro.config_summary(cand_cfg)["sha256"],
        "bootstrap_candidate_mean_r": boot,
        "fresh_bars": int(summary["bars"]),
        "warmup_bars": int(summary["warmup_bars"]),
    })
    manifest = repro.build_manifest(
        timeframe=timeframe, symbols=[SYMBOL],
        data={SYMBOL: data}, config=base_cfg, root=ROOT, costs=dict(COSTS),
        split={
            "cutoff_utc": str(cutoff),
            "earliest_evaluation_utc": EARLIEST_EVALUATION_UTC,
            "forward_only": True,
            "cache_tag": CACHE_TAG,
            "spent_cache_excluded": True,
        },
        parameters=parameters, inputs=inputs)

    delta = (round(cand_raw - base_raw, 6)
             if cand_raw is not None and base_raw is not None else None)
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "trial_id": TRIAL_ID,
        "family": FAMILY,
        "hypothesis": HYPOTHESIS,
        "symbols": [SYMBOL],
        "timeframe": timeframe,
        "cache_tag": CACHE_TAG,
        "period": summary["period"],
        "bars": int(summary["bars"]),
        "warmup_bars": int(summary["warmup_bars"]),
        "costs": dict(COSTS),
        "preregistration": PREREGISTRATION,
        "baseline_metrics": base_summary,
        "candidate_metrics": cand_summary,
        "delta_expectancy_r": delta,
        "bootstrap_candidate_mean_r": boot,
        "tick_spread_sensitivity": tick_info,
        "gates": gates,
        "candidate": bool(all_passed),
        "decision": decision,
        "verdict": verdict,
        "manifest": manifest,
    }


# --------------------------------------------------------------- collection
def _default_fetch(symbol: str, days: int, timeframe: str, tag: str):
    return bt.load_bars(symbol, days, timeframe=timeframe, force=True,
                        tag=tag)


def _default_signals(days: int) -> None:
    bt.dump_signals([SYMBOL], days, timeframe=TIMEFRAME, offline=False,
                    tag=CACHE_TAG)


def _default_load_signals(symbol: str, timeframe: str, tag: str) -> dict:
    return bt.load_signals(symbol, timeframe=timeframe, tag=tag)


def collect_trial(*, now=None, days: int | None = None,
                  cutoff: str = CUTOFF_UTC,
                  fetch_fn: Callable | None = None,
                  signals_fn: Callable | None = None,
                  load_signals_fn: Callable | None = None) -> dict:
    """Fetch fresh trial bars, build the tagged signal cache and validate it."""
    current = _now(now)
    cut = pd.Timestamp(cutoff)
    if current <= cut:
        raise RuntimeError(
            f"forward cutoff {cutoff} UTC has not passed; refusing to touch "
            f"the {CACHE_TAG} cache before fresh bars exist"
        )
    chosen_days = int(days) if days else collection_days(current, cutoff)
    if chosen_days <= 0:
        raise ValueError("days must be positive")
    fetch = fetch_fn or _default_fetch
    frame = fetch(SYMBOL, chosen_days, TIMEFRAME, CACHE_TAG)
    window_summary(frame, cutoff)
    (signals_fn or _default_signals)(chosen_days)
    cache = (load_signals_fn or _default_load_signals)(
        SYMBOL, TIMEFRAME, CACHE_TAG)
    if not isinstance(cache, dict) or "df" not in cache:
        raise ValueError("trial signal cache is missing its data frame")
    if cache.get("time_basis") != "utc":
        raise ValueError("trial signal cache is not UTC-normalised")
    sig_frame = cache["df"]
    summary = window_summary(sig_frame, cutoff)
    fresh = sig_frame.iloc[summary["start_index"]:]
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "trial_id": TRIAL_ID,
        "family": FAMILY,
        "symbol": SYMBOL,
        "timeframe": TIMEFRAME,
        "cache_tag": CACHE_TAG,
        "cutoff_utc": cutoff,
        "days": chosen_days,
        "bars": int(len(sig_frame)),
        "fresh_bars": int(summary["bars"]),
        "warmup_bars": int(summary["warmup_bars"]),
        "period": summary["period"],
        "source_basis": "utc",
        "data_fingerprint": repro.data_fingerprint(fresh),
        "bar_cache": repro.file_summary(
            bt.bars_path(SYMBOL, TIMEFRAME, CACHE_TAG), root=ROOT),
        "signal_cache": repro.file_summary(
            bt.signals_path(SYMBOL, TIMEFRAME, CACHE_TAG), root=ROOT),
        "evaluation_opens_utc": EARLIEST_EVALUATION_UTC,
    }


# ---------------------------------------------------------------- recording
def record_evaluation(report: dict, *,
                      path: str = trial_registry.DEFAULT_PATH,
                      now=None) -> dict:
    """Append the evaluated result to the pre-registered pending trial."""
    check_evaluation_open(now)
    if str(report.get("trial_id") or "") != TRIAL_ID:
        raise ValueError(
            f"report trial_id {report.get('trial_id')!r} does not match "
            f"{TRIAL_ID!r}")
    latest = {row.get("trial_id"): row
              for row in trial_registry.load_trials(path=path)}
    if TRIAL_ID not in latest:
        raise RuntimeError(
            f"pre-registered trial {TRIAL_ID} is missing from {path}")
    current = latest[TRIAL_ID]
    if str(current.get("decision") or "").lower() != "pending":
        raise RuntimeError(
            f"trial {TRIAL_ID} is already {current.get('decision')!r}; "
            f"refusing to overwrite a completed trial")
    decision = str(report.get("decision") or "").lower()
    if decision not in ("pass", "fail"):
        raise ValueError(f"invalid report decision {decision!r}")
    if bool(report.get("candidate")) != (decision == "pass"):
        raise ValueError("report candidate flag and decision disagree")
    manifest = dict(report.get("manifest") or {})
    data = dict(manifest.get("data") or {})
    symbol_data = dict(data.get(SYMBOL) or {})
    data_fingerprint = str(symbol_data.get("sha256") or "")
    code_digest = str((manifest.get("code") or {}).get("source_sha256") or "")
    registered_digest = str(current.get("code_digest") or "")
    if not code_digest:
        raise ValueError("report manifest is missing the code source digest")
    if not registered_digest or code_digest != registered_digest:
        raise RuntimeError(
            f"report code digest {code_digest!r} does not match "
            f"pre-registered code_digest {registered_digest!r}; refusing to "
            f"record an evaluation from a drifted source tree")
    metrics = {
        "bars": int(report.get("bars") or 0),
        "period": list(report.get("period") or ["", ""]),
        "baseline": report.get("baseline_metrics"),
        "candidate": report.get("candidate_metrics"),
        "delta_expectancy_r": report.get("delta_expectancy_r"),
        "bootstrap_candidate_mean_r": report.get(
            "bootstrap_candidate_mean_r"),
        "tick_spread_sensitivity": report.get("tick_spread_sensitivity"),
    }
    gate = {
        "all_required": True,
        "candidate": bool(report.get("candidate")),
        "gates": [
            {
                "name": row.get("name"),
                "required": bool(row.get("required")),
                "passed": row.get("passed"),
                "status": row.get("status"),
                "detail": row.get("detail"),
            }
            for row in (report.get("gates") or [])
        ],
        "min_closed_trades": MIN_TRADES,
        "expectancy_r_gt": 0.0,
        "beats_baseline_expectancy_r": True,
        "profit_factor_gt": MIN_PROFIT_FACTOR,
        "max_drawdown_lt_baseline": True,
        "bootstrap_ci_lower_gt": BOOTSTRAP_CI_LOWER_GT,
        "bootstrap_resamples": N_BOOTSTRAP,
        "bootstrap_seed": SEED,
        "tick_spread_sensitivity_expectancy_r_gt": 0.0,
    }
    notes = (
        f"{report.get('verdict')}. Pre-registered fresh-forward trial on "
        f"{SYMBOL} {TIMEFRAME} after {CUTOFF_UTC} UTC; research only, "
        f"config.json unchanged, live/funded disabled and AI veto "
        f"reject-only."
    )
    return trial_registry.update_trial(
        TRIAL_ID,
        {
            "metrics": metrics,
            "gate": gate,
            "period": list(report.get("period") or ["", ""]),
            "data_fingerprint": data_fingerprint,
            "code_digest": code_digest,
        },
        path=path, decision=decision, notes=notes)


# ------------------------------------------------------------------- output
def _write_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True, default=str)
        handle.write("\n")
    os.replace(tmp, path)


def _print_report(report: dict) -> None:
    print(f"trial             {report['trial_id']}")
    print(f"window            {report['period'][0]} -> {report['period'][1]} "
          f"({report['bars']} fresh bars, {report['warmup_bars']} warmup)")
    for label in ("baseline", "candidate"):
        row = report[f"{label}_metrics"]
        print(f"{label:<17} trades={row['trades']:<4} "
              f"expR={_fmt(row['expectancy_r'])} PF={row['profit_factor']:.2f} "
              f"pnl=${row['pnl']:+.2f} DD=${row['max_drawdown']:.2f}")
    print(f"delta expectancy   {_fmt(report.get('delta_expectancy_r'))}R")
    interval = report.get("bootstrap_candidate_mean_r") or {}
    print(f"95% bootstrap      [{_fmt(interval.get('low'))}, "
          f"{_fmt(interval.get('high'))}]")
    print("PRE-REGISTERED GATES")
    for gate in report["gates"]:
        mark = ("PASS" if gate["passed"] else
                "N/A" if gate["status"] == "not_applicable" else "FAIL")
        print(f"  [{mark}] {gate['name']:<40} {gate['detail']}")
    print("DECISION:", report["decision"].upper())
    print(report["verdict"])


def _load_ticks(cache: dict, stats_path: str, *, refresh: bool):
    from scripts.tick_spread_audit import fetch_tick_stats, server_zone

    if os.path.exists(stats_path) and not refresh:
        return pd.read_csv(stats_path), []
    summary = window_summary(cache.get("df"))
    start = pd.Timestamp(summary["period"][0])
    end = (pd.Timestamp(summary["period"][1])
           + pd.Timedelta(minutes=15) - pd.Timedelta(seconds=1))
    zone = server_zone(cache.get("server_timezone"))
    stats, missing = fetch_tick_stats(
        SYMBOL, start, end, chunk_hours=6.0, zone=zone)
    if missing:
        # Pre-registered protocol: a tick fetch failure must fail loudly,
        # never silently downgrade gate 7 to not_applicable.
        raise RuntimeError(
            f"tick archive fetch failed for {len(missing)} chunk(s) "
            f"(first: {missing[0]}); refusing to skip the pre-registered "
            f"tick-spread sensitivity gate"
        )
    _write_tick_csv(stats_path, stats)
    return stats, missing


def _write_tick_csv(path: str, stats: pd.DataFrame) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    stats.to_csv(path, index=False)


def _status_payload(now=None) -> dict:
    current = _now(now)
    row = registered_trial()
    bar_path = bt.bars_path(SYMBOL, TIMEFRAME, CACHE_TAG)
    signal_path = bt.signals_path(SYMBOL, TIMEFRAME, CACHE_TAG)
    expected_digest = str((row or {}).get("code_digest") or "")
    payload = {
        "as_of_utc": str(current),
        "trial_id": TRIAL_ID,
        "registered": row is not None,
        "decision": (row or {}).get("decision"),
        "source_digest_matches": bool(
            expected_digest
            and repro.source_digest(ROOT) == expected_digest),
        "cutoff_utc": CUTOFF_UTC,
        "earliest_evaluation_utc": EARLIEST_EVALUATION_UTC,
        "evaluation_open": bool(current >= _earliest_evaluation()),
        "cache_tag": CACHE_TAG,
        "bar_cache_exists": os.path.isfile(bar_path),
        "signal_cache_exists": os.path.isfile(signal_path),
    }
    if payload["bar_cache_exists"]:
        frame = pd.read_csv(bar_path)
        if "time" in frame.columns:
            frame["time"] = pd.to_datetime(frame["time"])
        try:
            summary = window_summary(frame)
        except ValueError as exc:
            payload["cache_status"] = f"not ready: {exc}"
        else:
            payload["fresh_bars"] = summary["bars"]
            payload["cache_period"] = summary["period"]
    return payload


def _prepare_evaluation_inputs(args, current: pd.Timestamp):
    """Load the pinned config/cache and fresh tick stats for evaluation."""
    cfg = load_pinned_config(args.config)
    if args.offline:
        cache = bt.load_signals(SYMBOL, TIMEFRAME, tag=CACHE_TAG)
    else:
        info = collect_trial(now=current, days=args.days)
        _write_json(COLLECTION_OUT, info)
        cache = bt.load_signals(SYMBOL, TIMEFRAME, tag=CACHE_TAG)
    check_cache_fresh(cache, now=current)
    tick_stats = None
    missing_ticks: list[str] = []
    stats_path = args.tick_stats or TICK_STATS_OUT
    if args.tick_stats:
        tick_stats = pd.read_csv(args.tick_stats)
    elif not args.offline or os.path.exists(stats_path):
        # An online evaluation always refetches the tick archive: reusing an
        # older CSV would silently grade gate 7 on a partial window.
        refresh = bool(args.refresh_ticks) or not bool(args.offline)
        tick_stats, missing_ticks = _load_ticks(
            cache, stats_path, refresh=refresh)
        if isinstance(tick_stats, pd.DataFrame) and tick_stats.empty:
            tick_stats = None
    return cfg, cache, tick_stats, missing_ticks, stats_path


# ---------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None, *, now_fn: Callable | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pre-registered London + 4-ATR XAUUSD forward trial")
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser(
        "collect", help="fetch fresh trial1 bars and rebuild signals")
    collect.add_argument("--days", type=int, default=None,
                         help="days of history to fetch (default: auto)")
    collect.add_argument("--out", default=COLLECTION_OUT)

    sub.add_parser("status", help="operational coverage status (no PnL/R)")

    evaluate_cmd = sub.add_parser(
        "evaluate", help="evaluate the trial after the pre-registered date")
    evaluate_cmd.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    evaluate_cmd.add_argument("--days", type=int, default=None)
    evaluate_cmd.add_argument("--offline", action="store_true",
                              help="use the existing trial1 cache, never MT5")
    evaluate_cmd.add_argument("--tick-stats", default=None,
                              help="cached tick-spread stats CSV")
    evaluate_cmd.add_argument("--refresh-ticks", action="store_true")
    evaluate_cmd.add_argument("--out", default=EVALUATION_OUT)
    evaluate_cmd.add_argument("--record", action="store_true",
                              help="append the result to the trial registry")
    args = parser.parse_args(argv)
    current = _now(now_fn() if now_fn is not None else None)

    if args.command == "collect":
        try:
            info = collect_trial(now=current, days=args.days)
        except (RuntimeError, ValueError, SystemExit) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        _write_json(args.out, info)
        print(f"collected {info['fresh_bars']} fresh bars "
              f"({info['period'][0]} -> {info['period'][1]}) into "
              f"tag {CACHE_TAG}; total {info['bars']}")
        print(f"status -> {args.out}")
        return 0

    if args.command == "status":
        payload = _status_payload(current)
        print(json.dumps(payload, indent=1))
        return 0

    try:
        check_evaluation_open(current)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    try:
        check_source_digest()
        cfg, cache, tick_stats, missing_ticks, stats_path = \
            _prepare_evaluation_inputs(args, current)
        report = evaluate(
            cache, cfg, tick_stats=tick_stats,
            tick_zone=cache.get("server_timezone"))
        report["tick_fetch"] = {
            "stats_path": repro.file_summary(stats_path, root=ROOT),
            "missing_chunks": len(missing_ticks),
            "used": tick_stats is not None,
        }
    except (RuntimeError, ValueError, OSError, SystemExit) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    _print_report(report)
    _write_json(args.out, report)
    print(f"\nevaluation -> {args.out}")
    if args.record:
        try:
            updated = record_evaluation(report, now=current)
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"TRIAL NOT RECORDED: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        report["trial"] = {
            "trial_id": updated["trial_id"],
            "revision": int(updated["revision"]),
            "decision": updated["decision"],
            "registry": trial_registry.DEFAULT_PATH,
        }
        _write_json(args.out, report)
        print(f"TRIAL: {updated['trial_id']} ({updated['decision']}, "
              f"revision {updated['revision']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
