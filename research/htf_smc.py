"""Pre-registered XAUUSD H4-alignment study for the SMC engine.

The SMC engine already trades a liquidity sweep, displacement and a
fair-value-gap / order-block zone.  This study asks one question only: does
requiring the completed H4 EMA(20/50) trend to agree with the setup improve
the holdout result?  Nothing is tuned; the filter is either on or off.

The holdout is the frozen forward window strictly after the last bar of the
training cache (2026-10-26 19:15 UTC).  Costs are the replay spread floor
(20 points), slippage (2 points per fill) and a $7/lot round-turn commission
converted to price with a 100 oz contract.

Usage:
  python -m research.htf_smc preregister
  python -m research.htf_smc run --record

``preregister`` appends a pending trial to the registry before the holdout is
evaluated.  ``run --record`` appends a revision with the result.  Neither
command changes the live configuration.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timezone
from typing import Iterable

import numpy as np
import pandas as pd

from research import manifest
from research.trials import (DEFAULT_PATH as TRIALS_PATH, load_trials,
                             new_trial, register_trial, update_trial)
from strategies.replay import ReplayConfig, run_replay
from strategies.smc import SmcStrategy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FWD_CACHE = os.path.join(ROOT, "state", "bt_XAUUSD_fwd.csv")
OUT = os.path.join(ROOT, "state", "htf_smc_trial.json")
CUTOFF = "2026-10-26 19:15:00"
FAMILY = "xauusd_htf_smc"
HYPOTHESIS = (
    "On XAUUSD M15, SMC liquidity-sweep + displacement entries aligned with "
    "the completed H4 EMA(20/50) trend have positive net expectancy after "
    "spread, slippage and commission in the frozen forward window, and "
    "outperform the same SMC entries without the H4 filter."
)
PRIMARY = "aligned"
COMMISSION_PER_LOT = 7.0
CONTRACT_SIZE = 100.0
SPREAD_POINTS = 20.0
SLIPPAGE_POINTS = 2.0
POINT = 0.01
SEED = 42
N_BOOTSTRAP = 2000
BLOCK_SIZE = 10
MIN_TRADES = 100
ALPHA = 0.05

PREREGISTRATION = {
    "family": FAMILY,
    "hypothesis": HYPOTHESIS,
    "cutoff_utc": CUTOFF,
    "window": "M15 bars strictly after the frozen 7,980-bar training cache",
    "min_trades": MIN_TRADES,
    "alpha": ALPHA,
    "n_bootstrap": N_BOOTSTRAP,
    "block_size": BLOCK_SIZE,
    "seed": SEED,
    "primary_symbol": "XAUUSD",
    "return_metric": ("net r_multiple after spread, slippage and "
                      "round-turn commission"),
    "costs": {
        "spread_points": SPREAD_POINTS,
        "slippage_points": SLIPPAGE_POINTS,
        "commission_per_lot_round_turn": COMMISSION_PER_LOT,
        "contract_size": CONTRACT_SIZE,
    },
    "htf": {
        "timeframe": "H4",
        "fast_ema": 20,
        "slow_ema": 50,
        "rule": "only the previous completed H4 bucket is visible",
    },
    "strategy": "SMC defaults; htf_filter toggled true/false, no other change",
    "decision_rule": (
        "pass only if the aligned holdout has >=100 trades, net R > 0, "
        "PF(R) > 1, the 95% circular block-bootstrap interval for mean R "
        "excludes zero, and aligned mean R > unaligned mean R"
    ),
}


def _cutoff_ts() -> float:
    return datetime.strptime(CUTOFF, "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone.utc).timestamp()


def load_bars() -> pd.DataFrame:
    if not os.path.isfile(FWD_CACHE):
        raise SystemExit(f"missing frozen cache: {FWD_CACHE}")
    frame = pd.read_csv(FWD_CACHE)
    stamps = pd.to_datetime(frame["time"], utc=True, errors="coerce")
    try:
        frame["time"] = stamps.astype("datetime64[s, UTC]").astype("int64")
    except (TypeError, ValueError):
        frame["time"] = stamps.astype("int64") // 1_000_000_000
    frame = frame.dropna(subset=["time"]).sort_values("time").reset_index(drop=True)
    if frame.empty:
        raise SystemExit(f"empty cache: {FWD_CACHE}")
    return frame


def _stamp(value: float) -> str:
    return datetime.fromtimestamp(float(value), tz=timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S")


def _commission_r(risk_price: float) -> float:
    if not math.isfinite(risk_price) or risk_price <= 0:
        return 0.0
    return (COMMISSION_PER_LOT / CONTRACT_SIZE) / float(risk_price)


def _net_r(trade) -> float:
    return float(trade.r_net) - _commission_r(float(trade.risk_price))


def _metrics(values: Iterable[float]) -> dict:
    r = np.asarray(list(values), dtype=float)
    r = r[np.isfinite(r)]
    if r.size == 0:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate": 0.0,
                "net_r": 0.0, "avg_r": 0.0, "profit_factor": 0.0,
                "max_drawdown_r": 0.0}
    wins = r[r > 0]
    losses = r[r < 0]
    gross_win = float(wins.sum()) if wins.size else 0.0
    gross_loss = float(-losses.sum()) if losses.size else 0.0
    cumulative = np.cumsum(r)
    peak = np.maximum.accumulate(np.concatenate([[0.0], cumulative]))[1:]
    return {
        "trades": int(r.size),
        "wins": int(wins.size),
        "losses": int(losses.size),
        "win_rate": round(float(wins.size / r.size * 100.0), 2),
        "net_r": round(float(r.sum()), 4),
        "avg_r": round(float(r.mean()), 6),
        "profit_factor": (round(gross_win / gross_loss, 4)
                          if gross_loss > 0 else
                          (float("inf") if gross_win > 0 else 0.0)),
        "max_drawdown_r": round(float(max(0.0, (peak - cumulative).max())), 4),
    }


def _bootstrap(values: list[float], *, seed: int = SEED,
               n: int = N_BOOTSTRAP, block: int = BLOCK_SIZE) -> tuple[float, float]:
    r = np.asarray(values, dtype=float)
    if r.size == 0:
        return 0.0, 0.0
    rng = np.random.default_rng(seed)
    block = max(1, min(int(block), r.size))
    blocks = int(math.ceil(r.size / block))
    means = np.empty(int(n), dtype=float)
    for i in range(int(n)):
        starts = rng.integers(0, r.size, size=blocks)
        sample = np.concatenate([
            np.take(r, np.arange(start, start + block), mode="wrap")
            for start in starts
        ])[:r.size]
        means[i] = sample.mean()
    low, high = np.percentile(means, [100.0 * ALPHA / 2.0,
                                      100.0 * (1.0 - ALPHA / 2.0)])
    return float(low), float(high)


def run_variant(frame: pd.DataFrame, *, htf_filter: bool) -> dict:
    engine = SmcStrategy({"htf_filter": htf_filter, "htf_timeframe": "h4"})
    replay = ReplayConfig(
        symbol="XAUUSD", timeframe="M15", point=POINT, digits=2,
        spread_points=SPREAD_POINTS, slippage_points=SLIPPAGE_POINTS,
        warmup_bars=210, max_open_positions=1, risk_per_trade=1.0,
    )
    result = run_replay(frame, None, replay=replay, strategies={"smc": engine})
    cutoff = _cutoff_ts()
    trades = [trade for trade in result.trades if trade.entry_time > cutoff]
    values = [_net_r(trade) for trade in trades]
    return {
        "metrics": _metrics(values),
        "values": values,
        "trades": trades,
    }


def evaluate() -> dict:
    frame = load_bars()
    aligned = run_variant(frame, htf_filter=True)
    unaligned = run_variant(frame, htf_filter=False)
    low, high = _bootstrap(aligned["values"])
    delta = aligned["metrics"]["avg_r"] - unaligned["metrics"]["avg_r"]
    gates = [
        {"name": "min_trades", "passed": aligned["metrics"]["trades"] >= MIN_TRADES},
        {"name": "positive_net_r", "passed": aligned["metrics"]["net_r"] > 0},
        {"name": "profit_factor_r", "passed": aligned["metrics"]["profit_factor"] > 1},
        {"name": "interval_excludes_zero", "passed": low > 0},
        {"name": "beats_unaligned", "passed": delta > 0},
    ]
    decision = "pass" if all(gate["passed"] for gate in gates) else "fail"
    return {
        "family": FAMILY,
        "hypothesis": HYPOTHESIS,
        "cutoff_utc": CUTOFF,
        "period": [_stamp(_cutoff_ts()), _stamp(frame["time"].iloc[-1])],
        "bars": int((frame["time"] > _cutoff_ts()).sum()),
        "costs": PREREGISTRATION["costs"],
        "aligned": aligned["metrics"],
        "unaligned": unaligned["metrics"],
        "delta_avg_r": round(float(delta), 6),
        "interval_low": round(low, 6),
        "interval_high": round(high, 6),
        "gates": gates,
        "decision": decision,
    }


def _config() -> dict:
    return {
        "preregistration": PREREGISTRATION,
        "replay": {
            "symbol": "XAUUSD", "timeframe": "M15", "point": POINT,
            "spread_points": SPREAD_POINTS,
            "slippage_points": SLIPPAGE_POINTS,
            "commission_per_lot_round_turn": COMMISSION_PER_LOT,
            "contract_size": CONTRACT_SIZE, "warmup_bars": 210,
            "max_open_positions": 1,
        },
    }


def _new_pending(frame: pd.DataFrame) -> dict:
    return new_trial(
        hypothesis=HYPOTHESIS,
        family=FAMILY,
        symbols=["XAUUSD"],
        timeframe="M15",
        period=[_stamp(_cutoff_ts()), _stamp(frame["time"].iloc[-1])],
        data_fingerprint=manifest.data_fingerprint(frame),
        code_digest=manifest.source_digest(ROOT),
        config=_config(),
        seeds=[SEED],
        decision="pending",
        notes=("PRE-REGISTERED before the holdout was evaluated. Research only; "
               "the live configuration is unchanged."),
    )


def preregister() -> dict:
    frame = load_bars()
    trial = _new_pending(frame)
    register_trial(trial, path=TRIALS_PATH)
    print(f"registered pending trial: {trial['trial_id']}")
    return trial


def _pending_trial() -> dict:
    latest = load_trials(path=TRIALS_PATH)
    for trial in reversed(latest):
        if trial.get("family") == FAMILY and trial.get("decision") == "pending":
            return trial
    raise SystemExit("no pending xauusd_htf_smc trial; run preregister first")


def record(result: dict, *, pending: dict) -> dict:
    metrics = {
        "aligned": result["aligned"],
        "unaligned": result["unaligned"],
        "delta_avg_r": result["delta_avg_r"],
        "interval_low": result["interval_low"],
        "interval_high": result["interval_high"],
    }
    gate = {
        "alpha": ALPHA,
        "gates": result["gates"],
        "min_trades": MIN_TRADES,
        "primary": PRIMARY,
    }
    notes = ("PASS - research evidence only; the live configuration is "
             "unchanged and the engine is not promoted."
             if result["decision"] == "pass" else
             "FAIL - the H4-aligned SMC variant did not clear every "
             "pre-registered gate. Research only; live unchanged.")
    updated = update_trial(
        pending["trial_id"],
        {"metrics": metrics, "gate": gate, "period": result["period"],
         "data_fingerprint": manifest.data_fingerprint(load_bars()),
         "code_digest": manifest.source_digest(ROOT)},
        decision=result["decision"], notes=notes, path=TRIALS_PATH,
    )
    return updated


def _print_report(result: dict) -> None:
    print(f"window            {result['period'][0]} -> {result['period'][1]} "
          f"({result['bars']} bars)")
    for name in ("aligned", "unaligned"):
        m = result[name]
        print(f"{name:<17} trades={m['trades']:<4} netR={m['net_r']:+.2f} "
              f"avgR={m['avg_r']:+.4f} PF={m['profit_factor']:.2f} "
              f"win={m['win_rate']:.1f}% DD={m['max_drawdown_r']:.1f}R")
    print(f"delta avgR        {result['delta_avg_r']:+.4f}")
    print(f"bootstrap 95%     [{result['interval_low']:+.4f}, "
          f"{result['interval_high']:+.4f}]")
    for gate in result["gates"]:
        print(f"gate {gate['name']:<22} {'PASS' if gate['passed'] else 'FAIL'}")
    print(f"decision          {result['decision'].upper()}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["preregister", "run"])
    parser.add_argument("--record", action="store_true",
                        help="append the result as a trial revision")
    args = parser.parse_args(argv)
    if args.command == "preregister":
        preregister()
        return 0
    pending = _pending_trial() if args.record else None
    result = evaluate()
    _print_report(result)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, sort_keys=True)
    if args.record:
        updated = record(result, pending=pending)
        print(f"recorded revision {updated['revision']} "
              f"decision={updated['decision']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
