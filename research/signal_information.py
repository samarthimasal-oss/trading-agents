"""Does the entry signal carry directional information?

Every study in this repository measures a *system*: entries plus stops, targets,
partials and trailing.  When a system loses it is impossible to tell from its
PnL whether the entries were informative and the exit geometry wasted them, or
whether there was never anything to extract.  This module answers that question
directly, with three tests that do not depend on the exit policy:

* **touch race** -- after a signal, does price reach +1R before -1R more often
  than the 50% a coin flip would give?  This is the PnL of the simplest possible
  symmetric bracket, so it is an upper bound on what a well-tuned exit could
  harvest from these entries.
* **drift / skill decomposition** -- regress the signed forward move on the
  trade side.  The intercept is per-trade *skill* (what both long and short
  entries earn on average); the slope is market *drift* (beta the signal
  happens to hold).  A signal that only "works" because the market fell is
  drift, not skill.
* **gross / net split** -- how much of the loss is commission and spread, and
  how much is the signal itself.

It also breaks the same tests down by symbol, side and individual agent, so a
single informative component can be found even when the ensemble is noise.

The verdict is deliberately harsh: a signal that fails the touch race cannot be
made profitable by tuning stops, targets, filters or position sizing.  It needs
a different signal.  The live runner never imports this module.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research import backtest as bt                              # noqa: E402
from research import manifest as repro                           # noqa: E402
from research import trials as trial_registry                    # noqa: E402
from research import tune                                        # noqa: E402
from research import validation                                  # noqa: E402
from research.measure_upgrade import floor_for                   # noqa: E402

ROOT = bt.ROOT
STATE = bt.STATE

FAMILY = "signal_information"
HYPOTHESIS = (
    "The live quant consensus carries directional information about the next "
    "bars: after a signal, price reaches +1R before -1R more often than chance, "
    "and the side-conditional forward move has a positive component that is "
    "not explained by market drift."
)

# Fixed before the first run.  Changing any of these is a new trial.
HORIZONS = (4, 8, 16, 32, 64)      # bars after the signal
PRIMARY_HORIZON = 16
BARRIER_R = 1.0
MAX_TOUCH_BARS = 64
MIN_EVENTS = 200
MIN_SIDE_EVENTS = 50
ALPHA = 0.05
N_BOOTSTRAP = 2000
BLOCK_SIZE = 10
SEED = 42


# ------------------------------------------------------------------ helpers
def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _mean(values) -> float | None:
    sample = [float(value) for value in values if _finite(value)]
    return sum(sample) / len(sample) if sample else None


def _num(value, fallback: float) -> float:
    """Numeric value, or ``fallback`` when it is missing (0.0 is valid)."""
    return float(value) if _finite(value) else float(fallback)


def window_indices(
    frame: pd.DataFrame,
    *,
    since: str | None = None,
    until: str | None = None,
    warmup: int = 100,
) -> tuple[int, int]:
    """Resolve a ``[start, end)`` bar window from ISO timestamps.

    ``warmup`` bars are always skipped at the front so the replay's ATR ratio
    and cooldown state are populated.  Both bounds are exclusive/inclusive in
    the intuitive way: bars strictly after ``since`` and up to ``until``.
    """
    if frame is None or len(frame) == 0:
        raise ValueError("cannot window an empty frame")
    times = pd.to_datetime(frame["time"], errors="raise")
    start = min(max(0, int(warmup)), len(frame) - 1)
    if since:
        after = np.flatnonzero((times > pd.Timestamp(since)).to_numpy())
        if after.size == 0:
            raise ValueError(f"no bars after {since}")
        start = max(start, int(after[0]))
    end = len(frame)
    if until:
        before = np.flatnonzero((times <= pd.Timestamp(until)).to_numpy())
        if before.size == 0:
            raise ValueError(f"no bars at or before {until}")
        end = int(before[-1]) + 1
    if end <= start + 1:
        raise ValueError("window has fewer than two bars")
    return start, end


def forward_returns(
    frame: pd.DataFrame,
    bar: int,
    side: int,
    horizons: Sequence[int] = HORIZONS,
) -> dict[int, float | None]:
    """Signed close-to-close move in ATR units, from the fill bar, per horizon."""
    closes = frame["close"].to_numpy(dtype=float)
    atr = (frame["atr"].to_numpy(dtype=float)
           if "atr" in frame.columns else np.full(len(frame), np.nan))
    out: dict[int, float | None] = {}
    bar = int(bar)
    if bar < 0 or bar >= len(frame) or not _finite(atr[bar]) or atr[bar] <= 0:
        return {int(h): None for h in horizons}
    scale = 1.0 / float(atr[bar])
    for horizon in horizons:
        target = bar + int(horizon)
        if target >= len(frame):
            out[int(horizon)] = None
        else:
            out[int(horizon)] = float(
                int(side) * (closes[target] - closes[bar]) * scale)
    return out


def first_touch(
    frame: pd.DataFrame,
    bar: int,
    side: int,
    entry: float,
    risk_dist: float,
    *,
    barrier: float = BARRIER_R,
    max_bars: int = MAX_TOUCH_BARS,
) -> float | None:
    """+1 if +barrier R is touched first, -1 for -barrier R, 0 for a tie.

    ``None`` means neither barrier was touched inside ``max_bars`` (censored).
    The entry bar is skipped because the fill happens at its open, so its own
    range is not a clean forward observation.
    """
    if not _finite(risk_dist) or float(risk_dist) <= 0:
        return None
    highs = frame["high"].to_numpy(dtype=float)
    lows = frame["low"].to_numpy(dtype=float)
    side = 1 if int(side) > 0 else -1
    up = float(entry) + side * float(risk_dist) * float(barrier)
    down = float(entry) - side * float(risk_dist) * float(barrier)
    stop = min(len(frame), int(bar) + 1 + max(0, int(max_bars)))
    for index in range(int(bar) + 1, stop):
        if side > 0:
            favourable = highs[index] >= up
            adverse = lows[index] <= down
        else:
            favourable = lows[index] <= up
            adverse = highs[index] >= down
        if favourable and adverse:
            return 0.0
        if favourable:
            return 1.0
        if adverse:
            return -1.0
    return None


def excursion(
    frame: pd.DataFrame,
    entry_bar: int,
    exit_bar: int,
    side: int,
    entry: float,
    risk_dist: float,
) -> tuple[float | None, float | None]:
    """Maximum favourable and adverse excursion in R over the actual hold."""
    if not _finite(risk_dist) or float(risk_dist) <= 0:
        return None, None
    first = int(entry_bar) + 1
    last = min(int(exit_bar), len(frame) - 1)
    if last < first:
        return 0.0, 0.0
    highs = frame["high"].to_numpy(dtype=float)
    lows = frame["low"].to_numpy(dtype=float)
    risk = float(risk_dist)
    if int(side) > 0:
        mfe = (float(np.max(highs[first:last + 1])) - float(entry)) / risk
        mae = (float(entry) - float(np.min(lows[first:last + 1]))) / risk
    else:
        mfe = (float(entry) - float(np.min(lows[first:last + 1]))) / risk
        mae = (float(np.max(highs[first:last + 1])) - float(entry)) / risk
    return float(mfe), float(mae)


# --------------------------------------------------------------- collection
def collect_events(
    caches: Mapping[str, dict],
    cfg: dict,
    symbols: Sequence[str],
    timeframe: str = "M15",
    *,
    since: str | None = None,
    until: str | None = None,
    warmup: int = 100,
    costs: dict | None = None,
    horizons: Sequence[int] = HORIZONS,
    barrier: float = BARRIER_R,
    max_touch_bars: int = MAX_TOUCH_BARS,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Replay the live config and describe every entry it would take."""
    agents = cfg.get("agents") or {}
    risk = cfg.get("risk") or {}
    weights = dict(tune.live_weights(cfg))
    threshold = float(agents.get("consensus_threshold", 0.3))
    dead_market = float(risk.get("dead_market_atr_ratio", 0.62))
    costs = costs or tune.resolve_costs(cfg)
    all_events: list[dict] = []
    coverage: dict[str, dict] = {}
    for symbol in symbols:
        cache = caches[symbol]
        frame = cache["df"]
        start, end = window_indices(frame, since=since, until=until,
                                    warmup=warmup)
        result = replay_fn(
            frame, settings_fn(symbol), cfg, cache["votes"], cache["confs"],
            list(cache["agents"]), weights, threshold,
            dead_market_ratio=dead_market,
            start=start, end=end, symbol=symbol, timeframe=timeframe,
            commission_per_lot=float(
                costs.get("commission_per_lot_round_turn") or 0.0),
            slippage_points=float(costs.get("slippage_points") or 0.0),
            spread_floor_points=floor_for(costs, symbol),
            start_equity=float(costs.get("start_equity") or bt.DEFAULT_EQUITY),
        )
        entries = 0
        for trade in result.get("trades") or []:
            bar = int(trade.get("entry_bar") or 0)
            side = int(trade.get("side") or 0)
            risk_dist = float(trade.get("risk_dist") or 0.0)
            if side == 0 or bar <= start or bar >= end:
                continue
            risk_usd = float(trade.get("risk_usd") or 0.0)
            net_r = trade.get("r_multiple")
            gross = trade.get("pnl_gross")
            mfe, mae = excursion(frame, bar, int(trade.get("exit_bar") or bar),
                                 side, float(trade.get("entry") or 0.0),
                                 risk_dist)
            all_events.append({
                "symbol": symbol,
                "side": side,
                "entry_bar": bar,
                "entry_time": str(trade.get("entry_time") or ""),
                "exit_time": str(trade.get("exit_time") or ""),
                "entry": float(trade.get("entry") or 0.0),
                "risk_dist": risk_dist,
                "strength": float(trade.get("strength") or 0.0),
                "confidence": float(trade.get("conf") or 0.0),
                "votes": dict(trade.get("votes") or {}),
                "touch": first_touch(frame, bar, side,
                                     float(trade.get("entry") or 0.0),
                                     risk_dist, barrier=barrier,
                                     max_bars=max_touch_bars),
                "mfe": mfe,
                "mae": mae,
                "gross_r": (float(gross) / risk_usd
                            if risk_usd > 0 and _finite(gross) else None),
                "net_r": float(net_r) if _finite(net_r) else None,
                "returns": forward_returns(frame, bar, side, horizons),
            })
            entries += 1
        coverage[symbol] = {
            "bars": int(end - start),
            "events": entries,
            "first": str(frame["time"].iloc[int(start)]),
            "last": str(frame["time"].iloc[int(end) - 1]),
            "start_index": int(start),
            "end_index": int(end),
        }
    all_events.sort(key=lambda event: (event["entry_time"], event["symbol"]))
    return {"events": all_events, "coverage": coverage}


# ------------------------------------------------------------------- tests
def touch_summary(
    events: Sequence[dict],
    *,
    n_bootstrap: int = N_BOOTSTRAP,
    block_size: int = BLOCK_SIZE,
    seed: int = SEED,
) -> dict:
    """Win rate of a symmetric +/-1R bracket on these entries, versus 50%."""
    decisive = [event["touch"] for event in events
                if event.get("touch") is not None]
    wins = sum(1 for value in decisive if value > 0)
    losses = sum(1 for value in decisive if value < 0)
    ties = sum(1 for value in decisive if value == 0)
    values = [0.5 if value == 0 else (1.0 if value > 0 else 0.0)
              for value in decisive]
    interval = validation.bootstrap_mean_interval(
        values, n_bootstrap=n_bootstrap, confidence=1.0 - ALPHA,
        block_size=block_size, seed=seed)
    rate = interval.get("mean")
    low, high = interval.get("low"), interval.get("high")
    return {
        "n": len(decisive),
        "wins": int(wins),
        "losses": int(losses),
        "ties": int(ties),
        "censored": int(len(events) - len(decisive)),
        "rate": rate,
        "low": low,
        "high": high,
        "baseline": 0.5,
        "edge": (rate - 0.5) if rate is not None else None,
        "excludes_half": bool(low is not None and low > 0.5),
    }


def _bootstrap_skill(
    sides: np.ndarray,
    values: np.ndarray,
    *,
    n_bootstrap: int,
    block_size: int,
    seed: int,
) -> dict:
    """Block-bootstrap the common edge of long and short entries.

    ``skill = (mean_long + mean_short) / 2`` is the intercept of a regression of
    the signed move on the trade side.  ``drift = (mean_long - mean_short) / 2``
    is the slope: the market's own direction, which a signal can hold without
    having any forecasting ability.
    """
    n = int(values.size)
    if n < 2:
        return {"low": None, "high": None, "p": None}
    rng = np.random.default_rng(int(seed))
    stats = np.empty(max(1, int(n_bootstrap)), dtype=float)
    for index in range(stats.size):
        sample = validation.block_indices(n, block_size, rng)
        side_sample = sides[sample]
        value_sample = values[sample]
        long_mask = side_sample > 0
        short_mask = side_sample < 0
        if not long_mask.any() or not short_mask.any():
            stats[index] = np.nan
        else:
            stats[index] = 0.5 * (float(value_sample[long_mask].mean())
                                  + float(value_sample[short_mask].mean()))
    finite = stats[np.isfinite(stats)]
    if finite.size == 0:
        return {"low": None, "high": None, "p": None}
    alpha = ALPHA / 2.0
    return {
        "low": float(np.quantile(finite, alpha)),
        "high": float(np.quantile(finite, 1.0 - alpha)),
        "p": float((1.0 + float(np.sum(finite <= 0.0)))
                   / (1.0 + finite.size)),
    }


def decompose(
    events: Sequence[dict],
    horizon: int,
    *,
    n_bootstrap: int = N_BOOTSTRAP,
    block_size: int = BLOCK_SIZE,
    seed: int = SEED,
) -> dict:
    """Split the signed forward move into skill (intercept) and drift (slope)."""
    sides: list[int] = []
    values: list[float] = []
    for event in events:
        value = (event.get("returns") or {}).get(int(horizon))
        if _finite(value):
            sides.append(1 if int(event.get("side") or 0) > 0 else -1)
            values.append(float(value))
    side_array = np.asarray(sides, dtype=int)
    value_array = np.asarray(values, dtype=float)
    n_long = int(np.sum(side_array > 0))
    n_short = int(np.sum(side_array < 0))
    mean_long = (float(value_array[side_array > 0].mean())
                 if n_long else None)
    mean_short = (float(value_array[side_array < 0].mean())
                  if n_short else None)
    evaluable = (n_long >= MIN_SIDE_EVENTS and n_short >= MIN_SIDE_EVENTS)
    out = {
        "horizon": int(horizon),
        "n": int(value_array.size),
        "n_long": n_long,
        "n_short": n_short,
        "mean_long": mean_long,
        "mean_short": mean_short,
        "skill": ((mean_long + mean_short) / 2.0
                  if mean_long is not None and mean_short is not None else None),
        "drift": ((mean_long - mean_short) / 2.0
                  if mean_long is not None and mean_short is not None else None),
        "low": None,
        "high": None,
        "p": None,
        "evaluable": bool(evaluable),
    }
    if evaluable:
        interval = _bootstrap_skill(
            side_array, value_array, n_bootstrap=n_bootstrap,
            block_size=block_size, seed=seed)
        out.update({"low": interval["low"], "high": interval["high"],
                    "p": interval["p"]})
    return out


def cost_summary(events: Sequence[dict]) -> dict:
    """Commission and spread versus the signal's own gross expectancy."""
    gross = [event["gross_r"] for event in events if _finite(event.get("gross_r"))]
    net = [event["net_r"] for event in events if _finite(event.get("net_r"))]
    gross_mean, net_mean = _mean(gross), _mean(net)
    cost = (gross_mean - net_mean
            if gross_mean is not None and net_mean is not None else None)
    return {
        "n": len(net),
        "gross_r": gross_mean,
        "net_r": net_mean,
        "cost_r": cost,
        "cost_share_of_gross_loss": (
            cost / abs(gross_mean)
            if cost is not None and gross_mean is not None and gross_mean < 0
            else None),
    }


def _subset(events: Sequence[dict], predicate: Callable[[dict], bool]) -> list[dict]:
    return [event for event in events if predicate(event)]


def analyze(
    events: Sequence[dict],
    *,
    horizons: Sequence[int] = HORIZONS,
    primary: int = PRIMARY_HORIZON,
    n_bootstrap: int = N_BOOTSTRAP,
    block_size: int = BLOCK_SIZE,
    seed: int = SEED,
) -> dict:
    """Run the touch race and decomposition pooled and on every slice."""
    rows = {
        str(int(horizon)): decompose(
            events, int(horizon), n_bootstrap=n_bootstrap,
            block_size=block_size, seed=seed)
        for horizon in horizons
    }
    touch = touch_summary(events, n_bootstrap=n_bootstrap,
                          block_size=block_size, seed=seed)
    costs = cost_summary(events)
    symbols = sorted({str(event.get("symbol") or "") for event in events})
    by_symbol = {
        symbol: {
            "events": len(subset),
            "touch": touch_summary(subset, n_bootstrap=n_bootstrap,
                                   block_size=block_size, seed=seed),
            "primary": decompose(subset, primary, n_bootstrap=n_bootstrap,
                                 block_size=block_size, seed=seed),
            "costs": cost_summary(subset),
        }
        for symbol in symbols
        for subset in (_subset(events,
                               lambda event, name=symbol:
                               str(event.get("symbol") or "") == name),)
    }
    by_side = {
        name: {
            "events": len(subset),
            "touch": touch_summary(subset, n_bootstrap=n_bootstrap,
                                   block_size=block_size, seed=seed),
            "primary": decompose(subset, primary, n_bootstrap=n_bootstrap,
                                 block_size=block_size, seed=seed),
            "costs": cost_summary(subset),
        }
        for name, side in (("long", 1), ("short", -1))
        for subset in (_subset(events,
                               lambda event, wanted=side:
                               int(event.get("side") or 0) == wanted),)
    }
    agents = sorted({str(name) for event in events
                     for name in (event.get("votes") or {})})
    by_agent = {}
    for agent in agents:
        subset = _subset(
            events,
            lambda event, name=agent:
            int((event.get("votes") or {}).get(name) or 0)
            == int(event.get("side") or 0))
        by_agent[agent] = {
            "events": len(subset),
            "touch": touch_summary(subset, n_bootstrap=n_bootstrap,
                                   block_size=block_size, seed=seed),
            "primary": decompose(subset, primary, n_bootstrap=n_bootstrap,
                                 block_size=block_size, seed=seed),
        }
    analysis = {
        "events": len(events),
        "touch": touch,
        "horizons": rows,
        "primary_horizon": int(primary),
        "costs": costs,
        "by_symbol": by_symbol,
        "by_side": by_side,
        "by_agent": by_agent,
        "mfe_mean": _mean([event.get("mfe") for event in events]),
        "mae_mean": _mean([event.get("mae") for event in events]),
    }
    analysis["gates"] = information_gates(analysis)
    analysis["verdict"] = information_verdict(analysis)
    return analysis


def information_gates(analysis: dict) -> list[dict]:
    """The two pre-registered economic gates, plus the sample floor.

    The skill gate reads only the pre-registered primary horizon.  The other
    horizons are descriptive: taking the best of five would be a
    multiple-comparison win, not evidence.
    """
    touch = analysis.get("touch") or {}
    primary = (analysis.get("horizons")
               or {}).get(str(int(analysis.get("primary_horizon")
                                  or PRIMARY_HORIZON))) or {}
    skill_ok = bool(primary.get("evaluable")
                    and _num(primary.get("low"), -99.0) > 0)
    return [
        {"name": "min_events", "passed": int(analysis.get("events") or 0) >= MIN_EVENTS,
         "detail": f"{int(analysis.get('events') or 0)} events >= {MIN_EVENTS}"},
        {"name": "touch_race", "passed": bool(touch.get("excludes_half")),
         "detail": ("95%% low %.4f > 0.5" % float(touch["low"])
                    if touch.get("low") is not None else "no interval")},
        {"name": "side_skill", "passed": skill_ok,
         "detail": ("primary horizon %s: low %+.4fR > 0"
                    % (primary.get("horizon"), float(primary["low"]))
                    if primary.get("evaluable")
                    else "primary horizon not evaluable")},
    ]


def information_verdict(analysis: dict) -> str:
    """One of INFORMATIVE, INFORMATIVE (exit-dependent), DRIFT ONLY,
    NO INFORMATION or INCONCLUSIVE."""
    if int(analysis.get("events") or 0) < MIN_EVENTS:
        return "INCONCLUSIVE"
    touch = analysis.get("touch") or {}
    primary = (analysis.get("horizons")
               or {}).get(str(int(analysis.get("primary_horizon")
                                  or PRIMARY_HORIZON))) or {}
    skill_ok = bool(primary.get("evaluable")
                    and _num(primary.get("low"), -99.0) > 0)
    touch_ok = bool(touch.get("excludes_half"))
    if touch_ok and skill_ok:
        return "INFORMATIVE"
    if skill_ok:
        return "INFORMATIVE (exit-dependent)"
    if touch_ok:
        return "DRIFT ONLY"
    return "NO INFORMATION"


# ------------------------------------------------------------------ report
def run_test(
    caches: Mapping[str, dict],
    cfg: dict,
    *,
    symbols: Sequence[str] | None = None,
    timeframe: str = "M15",
    since: str | None = None,
    until: str | None = None,
    warmup: int = 100,
    tag: str | None = None,
    costs: dict | None = None,
    horizons: Sequence[int] = HORIZONS,
    replay_fn: Callable = bt.replay,
    settings_fn: Callable = bt.symbol_settings,
) -> dict:
    """Run the information tests and return a dashboard-ready report."""
    symbols = [str(symbol).upper() for symbol in (symbols or sorted(caches))]
    costs = costs or tune.resolve_costs(cfg)
    collected = collect_events(
        caches, cfg, symbols, timeframe, since=since, until=until,
        warmup=warmup, costs=costs, horizons=horizons, replay_fn=replay_fn,
        settings_fn=settings_fn)
    analysis = analyze(collected["events"], horizons=horizons)
    coverage = collected["coverage"]
    firsts = [str(row["first"]) for row in coverage.values() if row.get("first")]
    lasts = [str(row["last"]) for row in coverage.values() if row.get("last")]
    data = {
        symbol: repro.data_summary(
            caches[symbol]["df"],
            source_path=bt.bars_path(symbol, timeframe, tag=tag), root=ROOT)
        for symbol in symbols
    }
    inputs = {
        "symbol_settings": repro.file_summary(
            os.path.join(STATE, "bt_settings.json"), root=ROOT),
        **{f"{symbol}_signal_cache": repro.file_summary(
            bt.signals_path(symbol, timeframe, tag=tag), root=ROOT)
            for symbol in symbols},
    }
    manifest = repro.build_manifest(
        timeframe=timeframe, symbols=symbols, data=data, config=cfg, root=ROOT,
        costs=costs,
        split={"since": since, "until": until, "warmup": int(warmup),
               "holdout_excluded": True},
        parameters={
            "family": FAMILY,
            "horizons": [int(horizon) for horizon in horizons],
            "primary_horizon": PRIMARY_HORIZON,
            "barrier_r": BARRIER_R,
            "max_touch_bars": MAX_TOUCH_BARS,
            "min_events": MIN_EVENTS,
            "min_side_events": MIN_SIDE_EVENTS,
            "alpha": ALPHA,
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
            "quant_only": True,
        },
        inputs=inputs)
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "family": FAMILY,
        "hypothesis": HYPOTHESIS,
        "timeframe": timeframe,
        "symbols": symbols,
        "window": {"since": since, "until": until, "warmup": int(warmup)},
        "period": [min(firsts), max(lasts)] if firsts and lasts else ["", ""],
        "preregistration": {
            "family": FAMILY,
            "hypothesis": HYPOTHESIS,
            "horizons": [int(horizon) for horizon in horizons],
            "barrier_r": BARRIER_R,
            "max_touch_bars": MAX_TOUCH_BARS,
            "min_events": MIN_EVENTS,
            "min_side_events": MIN_SIDE_EVENTS,
            "alpha": ALPHA,
            "n_bootstrap": N_BOOTSTRAP,
            "block_size": BLOCK_SIZE,
            "seed": SEED,
            "gates": ["touch_race", "side_skill"],
            "decision_rule": (
                "INFORMATIVE only when the touch-race interval clears 50% and "
                "the pre-registered primary horizon's skill interval clears "
                "zero; the other horizons are descriptive because taking the "
                "best of five would be a multiple-comparison win.  A signal "
                "that fails the touch race cannot be made profitable by "
                "tuning exits, filters or sizing."),
        },
        "coverage": coverage,
        **analysis,
        "manifest": manifest,
    }


def _decision(report: dict) -> str:
    verdict = str(report.get("verdict") or "")
    if verdict == "INCONCLUSIVE":
        return "inconclusive"
    return "pass" if verdict.startswith("INFORMATIVE") else "fail"


def trial_from_report(report: dict, *, created_at: str | None = None) -> dict:
    """Build a schema-valid registry trial from an information report."""
    manifest = dict(report.get("manifest") or {})
    data = dict(manifest.get("data") or {})
    symbols = [str(symbol).upper()
               for symbol in (report.get("symbols") or data)]
    data_fingerprint = repro.sha256_value({
        symbol: (data.get(symbol) or {}).get("sha256") for symbol in symbols})
    code_digest = str((manifest.get("code") or {}).get("source_sha256") or "")
    touch = report.get("touch") or {}
    rows = [row for row in (report.get("horizons") or {}).values()
            if row.get("evaluable")]
    best = max(rows, key=lambda row: _num(row.get("low"), -99.0),
               default={})
    costs = report.get("costs") or {}
    created = str(created_at or time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime()))
    run_digest = repro.sha256_value({
        "data": data_fingerprint,
        "code": code_digest,
        "generated": report.get("generated"),
        "window": report.get("window"),
        "touch": touch.get("rate"),
        "best_horizon": best.get("horizon"),
        "costs": report.get("costs"),
    })[:8]
    trial_id = (f"{trial_registry.make_trial_id(hypothesis=HYPOTHESIS, family=FAMILY, created_at=created)}"
                f"-{run_digest}")
    return trial_registry.new_trial(
        trial_id=trial_id,
        created_at=created,
        hypothesis=HYPOTHESIS,
        family=FAMILY,
        symbols=symbols or ["XAUUSD"],
        timeframe=str(report.get("timeframe") or "M15"),
        period=list(report.get("period") or ["", ""]),
        data_fingerprint=data_fingerprint,
        code_digest=code_digest,
        config={
            "preregistration": report.get("preregistration"),
            "costs": report.get("costs"),
            "window": report.get("window"),
            "symbols": symbols,
        },
        seeds=[SEED],
        metrics={
            "events": int(report.get("events") or 0),
            "touch_rate": touch.get("rate"),
            "touch_low": touch.get("low"),
            "touch_edge": touch.get("edge"),
            "best_horizon": best.get("horizon"),
            "best_skill": best.get("skill"),
            "best_skill_low": best.get("low"),
            "best_drift": best.get("drift"),
            "gross_r": costs.get("gross_r"),
            "net_r": costs.get("net_r"),
        },
        gate={
            "alpha": ALPHA,
            "min_events": MIN_EVENTS,
            "gates": [{"name": gate.get("name"),
                       "passed": bool(gate.get("passed"))}
                      for gate in (report.get("gates") or [])],
        },
        decision=_decision(report),
        notes=(f"{report.get('verdict')}. Research evidence only; the live "
               f"strategy and config are unchanged."),
    )


def record_report(report: dict, *, path: str = trial_registry.DEFAULT_PATH,
                  created_at: str | None = None) -> dict:
    """Append a run, or add a revision when the same run id repeats."""
    trial = trial_from_report(report, created_at=created_at)
    existing = {row.get("trial_id")
                for row in trial_registry.load_trials(path=path)}
    if trial["trial_id"] not in existing:
        return trial_registry.register_trial(trial, path=path)
    return trial_registry.update_trial(
        trial["trial_id"],
        {"metrics": trial["metrics"], "gate": trial["gate"],
         "config": trial["config"], "notes": trial["notes"]},
        path=path, decision=trial["decision"])


# ---------------------------------------------------------------------- CLI
def _print_report(report: dict) -> None:
    print(f"\nwindow: {report['period'][0]} -> {report['period'][1]} "
          f"({report.get('timeframe')})")
    print(f"events: {report['events']}")
    touch = report["touch"]
    print(f"\ntouch race +/-1R: {touch['wins']}W {touch['losses']}L "
          f"{touch['ties']}T {touch['censored']} censored")
    if touch["rate"] is None:
        print("  no decisive events")
    else:
        print("  rate %.4f  95%% [%.4f, %.4f]  baseline 0.500  edge %+.4f" % (
            float(touch["rate"]), float(touch["low"]),
            float(touch["high"]), float(touch["edge"])))
    print(f"\n{'h':>3} {'n':>5} {'long':>5} {'short':>5} "
          f"{'skill':>8} {'low':>8} {'high':>8} {'drift':>8}")
    for key in sorted(report["horizons"], key=int):
        row = report["horizons"][key]
        print("%3s %5d %5d %5d %8s %8s %8s %8s%s" % (
            key, row["n"], row["n_long"], row["n_short"],
            ("%+.3f" % row["skill"]) if row["skill"] is not None else "n/a",
            ("%+.3f" % row["low"]) if row["low"] is not None else "n/a",
            ("%+.3f" % row["high"]) if row["high"] is not None else "n/a",
            ("%+.3f" % row["drift"]) if row["drift"] is not None else "n/a",
            "" if row["evaluable"] else "  (below min side sample)"))
    costs = report["costs"]
    print("\ngross %sR  net %sR  cost %sR per trade" % (
        ("%+.4f" % costs["gross_r"]) if costs["gross_r"] is not None else "n/a",
        ("%+.4f" % costs["net_r"]) if costs["net_r"] is not None else "n/a",
        ("%+.4f" % costs["cost_r"]) if costs["cost_r"] is not None else "n/a"))
    print(f"\n{'agent':<10} {'n':>5} {'touch':>6} {'low':>6} {'skill':>8} {'low':>8}")
    for agent, row in sorted(report["by_agent"].items()):
        touch_row = row["touch"]
        primary = row["primary"]
        print("%-10s %5d %6s %6s %8s %8s" % (
            agent, row["events"],
            ("%.3f" % touch_row["rate"]) if touch_row["rate"] is not None else "n/a",
            ("%.3f" % touch_row["low"]) if touch_row["low"] is not None else "n/a",
            ("%+.3f" % primary["skill"]) if primary["skill"] is not None else "n/a",
            ("%+.3f" % primary["low"]) if primary["low"] is not None else "n/a"))
    print("\nGATES")
    for gate in report["gates"]:
        print("  [%s] %-14s %s" % ("PASS" if gate["passed"] else "FAIL",
                                   gate["name"], gate["detail"]))
    print(f"\nVERDICT: {report['verdict']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Test whether the live entries carry directional "
                    "information, independent of the exit policy")
    parser.add_argument("--timeframe", type=str, default=None,
                        help="default: trading.timeframe from config")
    parser.add_argument("--symbols", type=str, default=None,
                        help="default: trading.symbols from config")
    parser.add_argument("--tag", type=str, default=None,
                        help="cache tag, e.g. fwd or h1")
    parser.add_argument("--since", type=str, default=None,
                        help="first bar strictly after this UTC timestamp")
    parser.add_argument("--until", type=str, default=None,
                        help="last bar at or before this UTC timestamp")
    parser.add_argument("--warmup", type=int, default=100)
    parser.add_argument("--days", type=int, default=230,
                        help="days used only when a signal cache is missing")
    parser.add_argument("--offline", action="store_true",
                        help="build a missing cache from the CSV, never MT5")
    parser.add_argument("--commission", type=float, default=None)
    parser.add_argument("--slippage-points", type=float, default=None)
    parser.add_argument("--spread-points", type=float, default=None)
    parser.add_argument("--start-equity", type=float, default=None)
    parser.add_argument("--register-trial", action="store_true",
                        help="append this test to the research trial registry")
    parser.add_argument("--trial-path", type=str,
                        default=trial_registry.DEFAULT_PATH)
    parser.add_argument("--out", type=str,
                        default=os.path.join(STATE, "signal_information.json"))
    args = parser.parse_args(argv)

    config_path = os.path.join(ROOT, "config.json")
    with open(config_path, encoding="utf-8") as handle:
        cfg = json.load(handle)
    timeframe = str(args.timeframe or cfg["trading"].get("timeframe")
                    or "M15").upper()
    symbols = ([symbol.strip().upper()
                for symbol in args.symbols.split(",") if symbol.strip()]
               if args.symbols else
               [str(symbol).upper() for symbol in cfg["trading"]["symbols"]])

    caches: dict[str, dict] = {}
    for symbol in symbols:
        try:
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe,
                                             tag=args.tag)
        except SystemExit:
            print(f"building signal cache for {symbol} {timeframe} ...",
                  flush=True)
            bt.dump_signals([symbol], args.days, timeframe=timeframe,
                            offline=args.offline, tag=args.tag)
            caches[symbol] = bt.load_signals(symbol, timeframe=timeframe,
                                             tag=args.tag)

    costs = tune.resolve_costs(
        cfg, commission=args.commission, slippage_points=args.slippage_points,
        spread_points=args.spread_points, start_equity=args.start_equity)
    report = run_test(
        caches, cfg, symbols=symbols, timeframe=timeframe, since=args.since,
        until=args.until, warmup=args.warmup, tag=args.tag, costs=costs)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    _print_report(report)
    print(f"\nreport -> {os.path.relpath(args.out, ROOT)}")
    if args.register_trial:
        trial = record_report(report, path=args.trial_path)
        print(f"\nTRIAL: {trial['trial_id']} ({trial['decision']}, "
              f"revision {trial['revision']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
