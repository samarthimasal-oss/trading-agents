"""Read-only data shaping for the Lean Ledger observatory.

The five-voice calculation deliberately calls the runner's own
``agents.quant`` agents on closed bars so the dashboard reflects the lean
legacy path rather than a second strategy implementation.  Every section is
best-effort: a missing terminal, journal or runner board yields an explicit
``available: false`` block with a reason, never invented numbers.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from agents import quant
from core.quotes import assess_quote, spread_limit_for
from leanboard.consensus_quality import diagnose_consensus
from leanboard.consensus_stability import diagnose_persistence

BRANCH = "simplify/agent-filters"
DASHBOARD_NAME = "The Lean Ledger"
PAPER_ONLY = True
LIVE_ENABLED = False
REPO_ROOT = Path(__file__).resolve().parent.parent
EXTERNAL_REPOS_PATH = REPO_ROOT / "docs" / "external-repos-2026-12-23.json"
LAB_CATALOG_PATH = REPO_ROOT / "docs" / "research-labs-2026-12-24.json"
VALIDATION_POLICY_PATH = REPO_ROOT / "docs" / "validation-gate-policy-2026-12-24.json"

# Defaults mirror config.example.json so a partial config still renders.
DEFAULT_AGENTS: dict[str, Any] = {
    "ema_fast": 12,
    "ema_slow": 34,
    "rsi_period": 14,
    "atr_period": 14,
    "rsi_oversold": 30,
    "rsi_overbought": 70,
    "consensus_threshold": 0.3,
    "breakout_lookback": 24,
    "atr_sl_mult": 1.5,
    "atr_tp_mult": 3.0,
    "weight_trend": 1.1,
    "weight_momentum": 0.9,
    "weight_reversion": 0.4,
    "weight_breakout": 1.0,
    "weight_pullback": 0.6,
}

VOICE_META: tuple[dict[str, str], ...] = (
    {
        "key": "trend",
        "ordinal": "01",
        "label": "Trend",
        "rule": "EMA 12/34 separation in ATR units",
        "weight_key": "weight_trend",
    },
    {
        "key": "momentum",
        "ordinal": "02",
        "label": "Momentum",
        "rule": "RSI band and six-bar thrust",
        "weight_key": "weight_momentum",
    },
    {
        "key": "reversion",
        "ordinal": "03",
        "label": "Reversion",
        "rule": "Stretch from slow EMA in ATR",
        "weight_key": "weight_reversion",
    },
    {
        "key": "breakout",
        "ordinal": "04",
        "label": "Breakout",
        "rule": "Donchian range break",
        "weight_key": "weight_breakout",
    },
    {
        "key": "pullback",
        "ordinal": "05",
        "label": "Pullback",
        "rule": "Trend pullback to EMA20",
        "weight_key": "weight_pullback",
    },
)

REMOVED_LAYERS: tuple[dict[str, str], ...] = (
    {
        "key": "dead_market",
        "title": "Dead-market ATR veto",
        "detail": "ATR ratio remains context only; it never blocks a trade.",
    },
    {
        "key": "trading_hours",
        "title": "UTC trading-hours gate",
        "detail": "No session window vetoes entries.",
    },
    {
        "key": "cooldown",
        "title": "Same-symbol cooldown",
        "detail": "No fixed re-entry timer between trades.",
    },
    {
        "key": "news",
        "title": "Legacy news blackout",
        "detail": "Not wired into the live legacy cycle.",
    },
    {
        "key": "kronos_vote",
        "title": "Kronos vote & HTF confluence",
        "detail": "Forecasts are display and scorecard telemetry only.",
    },
    {
        "key": "exit_management",
        "title": "Partial 1R, breakeven, ATR trail, time stop",
        "detail": "Positions run to broker SL/TP or opposite consensus.",
    },
)

KEPT_LAYERS: tuple[str, ...] = (
    "Five quant voices weighted into one consensus",
    "Closed-bar indicators only",
    "Quote and spread quarantine",
    "ATR stop-loss and take-profit",
    "Position, leverage, margin and equity caps",
    "Broker-side SL/TP and opposite-consensus close",
    "Guardian daily guard and independent risk governor",
    "Funded gate, dormant V2 and live refusal",
)


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: Any, digits: int = 4) -> float | None:
    number = _finite(value)
    return round(number, digits) if number is not None else None


def _clean(value: Any) -> Any:
    """Recursively make a payload JSON-safe (finite floats only)."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime,)):
        return value.isoformat()
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return number if math.isfinite(number) else None


def _safe(fn: Callable[[], Any], label: str) -> tuple[Any, str | None]:
    try:
        return fn(), None
    except Exception as exc:  # noqa: BLE001 - dashboard must survive any feed
        return None, f"{label} unavailable: {str(exc)[:240]}"


def _lab_catalog_view(path: Path | None = None) -> dict[str, Any]:
    """Return the optional non-frozen lab-evidence catalog, best-effort."""
    target = Path(path) if path is not None else LAB_CATALOG_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("lab catalog must be a JSON object")
        raw_rows = raw.get("labs")
        if not isinstance(raw_rows, list):
            raise ValueError("lab catalog has no lab list")
        rows = []
        for item in raw_rows:
            if not isinstance(item, dict):
                continue
            row = {
                key: _clean(item.get(key)) for key in (
                    "id", "name", "family", "status", "verdict",
                    "holdout", "frequency", "evaluated_utc",
                    "net_cagr_pct", "sharpe", "max_drawdown_pct",
                    "t_stat", "bootstrap_ci_low_pct", "observations",
                    "gates_passed", "gates_total", "promoted",
                    "forward_trial", "retuned", "preregistration",
                    "report", "result_json", "note",
                ) if key in item
            }
            failed = item.get("failed_gates")
            if isinstance(failed, list):
                gates = []
                for gate in failed:
                    if not isinstance(gate, dict):
                        continue
                    gate_row = {
                        key: _clean(gate.get(key)) for key in (
                            "gate", "label", "threshold", "value",
                        ) if key in gate
                    }
                    if gate_row.get("gate"):
                        gates.append(gate_row)
                row["failed_gates"] = gates
            if row.get("id") and row.get("name"):
                rows.append(row)
        if not rows:
            raise ValueError("lab catalog has no valid lab rows")
        return {
            "available": True,
            "as_of": _clean(raw.get("as_of")),
            "verification": _clean(raw.get("verification")),
            "summary": _clean(raw.get("summary")),
            "reason": None,
            "rows": rows,
        }
    except Exception as exc:  # noqa: BLE001 - dossier must survive missing labs
        return {
            "available": False,
            "as_of": None,
            "verification": None,
            "summary": None,
            "reason": f"lab catalog unavailable: {str(exc)[:240]}",
            "rows": [],
        }


def _validation_policy_view(path: Path | None = None) -> dict[str, Any]:
    """Return the optional non-frozen validation-gate policy, best-effort."""
    target = Path(path) if path is not None else VALIDATION_POLICY_PATH
    empty = {
        "available": False,
        "as_of": None,
        "policy_version": None,
        "status": None,
        "summary": None,
        "verification": None,
        "report": None,
        "paper_only": True,
        "live_enabled": False,
        "auto_promotion": False,
        "live_effect": "none",
        "thresholds": [],
        "sealed": {"trial_ids": [], "until_utc": None},
        "candidate_status": {},
        "sources": [],
        "reason": None,
    }
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("validation policy must be a JSON object")
        if (raw.get("paper_only") is not True
                or raw.get("live_enabled") is not False
                or raw.get("auto_promotion") is not False
                or raw.get("live_effect") != "none"):
            raise ValueError(
                "validation policy must be paper-only with live disabled, "
                "no auto promotion and no live effect")
        raw_thresholds = raw.get("thresholds")
        if not isinstance(raw_thresholds, list):
            raise ValueError("validation policy has no threshold list")
        thresholds = []
        for item in raw_thresholds:
            if not isinstance(item, dict):
                continue
            row = {
                key: _clean(item.get(key)) for key in (
                    "id", "label", "value", "rule") if key in item
            }
            if row.get("id") and row.get("label"):
                thresholds.append(row)
        if not thresholds:
            raise ValueError("validation policy has no valid threshold rows")
        sealed_raw = raw.get("sealed") if isinstance(raw.get("sealed"), dict) else {}
        sealed_ids = [
            _clean(item) for item in (sealed_raw.get("trial_ids") or [])
            if isinstance(item, str)
        ]
        status_raw = (
            raw.get("candidate_status")
            if isinstance(raw.get("candidate_status"), dict) else {}
        )
        candidate_status = {
            key: _clean(status_raw.get(key)) for key in (
                "evaluated", "passed", "rejected", "note") if key in status_raw
        }
        sources = []
        raw_sources = raw.get("sources")
        if isinstance(raw_sources, list):
            for item in raw_sources:
                if not isinstance(item, dict):
                    continue
                row = {
                    key: _clean(item.get(key)) for key in (
                        "key", "citation", "url") if key in item
                }
                if (row.get("key") and isinstance(row.get("url"), str)
                        and row["url"].startswith("https://")):
                    sources.append(row)
        return {
            **empty,
            "available": True,
            "as_of": _clean(raw.get("as_of")),
            "policy_version": _clean(raw.get("policy_version")),
            "status": _clean(raw.get("status")),
            "summary": _clean(raw.get("summary")),
            "verification": _clean(raw.get("verification")),
            "report": _clean(raw.get("report")),
            "paper_only": raw.get("paper_only") is True,
            "live_enabled": raw.get("live_enabled") is True,
            "auto_promotion": raw.get("auto_promotion") is True,
            "live_effect": _clean(raw.get("live_effect")),
            "thresholds": thresholds,
            "sealed": {
                "trial_ids": sealed_ids,
                "until_utc": _clean(sealed_raw.get("until_utc")),
            },
            "candidate_status": candidate_status,
            "sources": sources,
            "reason": None,
        }
    except Exception as exc:  # noqa: BLE001 - dossier must survive missing policy
        return {
            **empty,
            "reason": f"validation policy unavailable: {str(exc)[:240]}",
        }


def load_research_dossier(path: Path | None = None,
                          labs_path: Path | None = None,
                          policy_path: Path | None = None) -> dict[str, Any]:
    """Load the curated research verdict and vetted repository catalog.

    The catalog is metadata only: links, license labels and a short pattern
    note. No repository contents are executed or imported here. The optional
    lab catalog surfaces the separate pre-registered lab results without
    reading trial data or executing anything. The optional validation-gate
    policy lists fixed research thresholds only; it never enables live trading.
    """
    target = Path(path) if path is not None else EXTERNAL_REPOS_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("research dossier must be a JSON object")
    raw_repos = raw.get("repos")
    if not isinstance(raw_repos, list):
        raise ValueError("research dossier has no repository list")
    repos = []
    for item in raw_repos:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if not url.startswith("https://github.com/"):
            continue
        row = {
            key: _clean(item.get(key)) for key in (
                "name", "url", "license", "stars", "updated", "category",
                "pattern", "decision", "fit",
            ) if key in item
        }
        if row.get("name"):
            repos.append(row)
    if not repos:
        raise ValueError("research dossier has no valid GitHub repositories")
    trials_raw = raw.get("trials") if isinstance(raw.get("trials"), dict) else {}
    trials = {
        key: _clean(trials_raw.get(key)) for key in (
            "passed", "failed", "pending", "pending_until_utc",
        ) if key in trials_raw
    }
    return {
        "as_of": _clean(raw.get("as_of")),
        "verification": _clean(raw.get("verification")),
        "verdict": str(raw.get("verdict") or "KNOWN"),
        "summary": _clean(raw.get("summary")),
        "trials": trials,
        "report": _clean(raw.get("report")),
        "labs": _lab_catalog_view(labs_path),
        "validation_gate": _validation_policy_view(policy_path),
        "repos": repos,
    }


def _section(config: dict, name: str) -> dict:
    value = config.get(name) if isinstance(config, dict) else None
    return value if isinstance(value, dict) else {}


def _configured_symbols(config: dict) -> list[str]:
    trading = _section(config, "trading")
    raw = trading.get("symbols")
    if isinstance(raw, list):
        symbols = [str(s).strip().upper() for s in raw if str(s).strip()]
    else:
        symbols = []
    if not symbols:
        single = str(trading.get("symbol") or "XAUUSD").strip().upper()
        symbols = [single] if single else ["XAUUSD"]
    return list(dict.fromkeys(symbols))


def _agent_conf(config: dict) -> dict[str, Any]:
    agents = dict(DEFAULT_AGENTS)
    float_keys = {"consensus_threshold", "atr_sl_mult", "atr_tp_mult"}
    for key, value in _section(config, "agents").items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        agents[key] = number if key.startswith("weight_") or key in float_keys else int(number)
    # Keys used by quant.enrich must stay integer periods; RSI bands stay floats.
    for key in ("ema_fast", "ema_slow", "rsi_period", "atr_period",
                "breakout_lookback", "rsi_oversold", "rsi_overbought"):
        try:
            agents[key] = float(agents[key]) if key in (
                "rsi_oversold", "rsi_overbought") else int(agents[key])
        except (TypeError, ValueError):
            agents[key] = DEFAULT_AGENTS[key]
    return agents


def _active_limits(risk_cfg: dict) -> dict:
    """Whitelist the risk limits that still act in the lean path."""
    keys = (
        "profile", "risk_percent_per_trade", "fixed_lot",
        "max_notional_leverage_per_position", "max_positions",
        "max_open_same_symbol", "max_spread_points",
        "max_spread_points_by_symbol", "max_daily_loss_percent",
        "max_equity_drawdown_percent",
    )
    return {key: _clean(risk_cfg.get(key)) for key in keys if key in risk_cfg}


def _trial_view(raw: Any, error: str | None) -> dict:
    if not isinstance(raw, dict):
        return {
            "available": False,
            "reason": error or "trial status unavailable",
            "decision": "unknown",
        }
    return {
        "available": bool(raw.get("available", True)) and not error,
        "registered": raw.get("registered"),
        "decision": raw.get("decision") or "unknown",
        "trial_id": raw.get("trial_id"),
        "cutoff_utc": raw.get("cutoff_utc"),
        "earliest_evaluation_utc": raw.get("earliest_evaluation_utc"),
        "evaluation_open": raw.get("evaluation_open"),
        "reason": error,
    }


def _journal_view(services: Any) -> dict:
    stats_raw, stats_err = _safe(lambda: services.journal.stats(), "journal")
    stats = stats_raw if isinstance(stats_raw, dict) else {}
    available = (stats.get("available") is not False) and stats_err is None
    reason = stats_err or stats.get("reason")
    payload: dict[str, Any] = {
        "available": available,
        "reason": None if available else (reason or "journal unavailable"),
        "stats": {
            key: _clean(stats.get(key)) for key in (
                "decisions", "executed", "filled_orders", "equity_points",
                "fill_requests", "filled_fills", "avg_slippage_points",
                "p90_slippage_points", "avg_latency_ms",
            ) if key in stats
        } if available else {},
        "decisions": [],
        "events": [],
    }
    if not available:
        return payload
    decisions_raw, decisions_err = _safe(
        lambda: services.journal.decisions(limit=10), "decisions")
    events_raw, events_err = _safe(
        lambda: services.journal.events(limit=10), "events")
    if decisions_err or events_err:
        payload["reason"] = decisions_err or events_err
        payload["available"] = False
        return payload
    if isinstance(decisions_raw, list):
        payload["decisions"] = [
            {
                key: _clean(row.get(key)) for key in (
                    "ts", "symbol", "action", "direction", "volume",
                    "price", "sl", "tp", "confidence", "reason",
                    "executed", "setup_id", "strategy",
                ) if key in row
            }
            for row in decisions_raw[:10] if isinstance(row, dict)
        ]
    if isinstance(events_raw, list):
        payload["events"] = [
            {
                key: _clean(row.get(key)) for key in (
                    "ts", "kind", "symbol", "detail", "retcode",
                    "price", "volume",
                ) if key in row
            }
            for row in events_raw[:10] if isinstance(row, dict)
        ]
    return payload


def _positions_view(services: Any, magic: Any) -> dict:
    raw, error = _safe(lambda: services.mt5.positions(magic=magic), "positions")
    if error or not isinstance(raw, list):
        return {"available": False, "reason": error or "positions unavailable", "rows": []}
    rows = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        rows.append({
            key: _clean(row.get(key)) for key in (
                "ticket", "symbol", "side", "type", "volume", "price_open",
                "price_current", "sl", "tp", "profit", "swap", "time",
            ) if key in row
        })
    return {"available": True, "reason": None, "rows": rows}


def _quote_summary(services: Any, symbol: str, risk_cfg: dict) -> dict:
    raw, error = _safe(lambda: services.mt5.quote(symbol), f"{symbol} quote")
    if error or not isinstance(raw, dict):
        return {
            "symbol": symbol, "available": False,
            "reason": error or "quote unavailable",
            "ok": False, "spread_points": None, "limit_points": None,
            "bid": None, "ask": None, "digits": None,
        }
    limit = spread_limit_for(symbol, risk_cfg)
    point = _finite(raw.get("point")) or 0.0
    verdict = assess_quote(
        raw.get("bid"), raw.get("ask"), point,
        max_spread_points=limit,
    )
    bid = _finite(raw.get("bid"))
    ask = _finite(raw.get("ask"))
    digits = raw.get("digits")
    return {
        "symbol": symbol,
        "available": True,
        "ok": bool(verdict.valid),
        "reason": verdict.reason or None,
        "bid": bid,
        "ask": ask,
        "price": bid if bid is not None else ask,
        "point": point,
        "digits": int(digits) if isinstance(digits, (int, float)) and not isinstance(digits, bool) else None,
        "spread_points": _round(verdict.spread_points, 2),
        "limit_points": _round(limit, 2),
        "quote_time": _finite(raw.get("time")),
    }


def _cost_hurdle(
    feed: dict[str, Any],
    direction: int,
    stop_distance: float | None,
    target_distance: float | None,
    atr_now: float,
) -> dict[str, Any]:
    """Express the live quote spread relative to the ATR trade geometry.

    This is an entry-side quote-spread hurdle only.  It deliberately does not
    add commission, slippage, swap or exit-side costs and it is not a gate.
    """
    base = {
        "available": False,
        "reason": None,
        "is_gate": False,
        "excludes": "commission, slippage, swap and exit-side costs",
    }
    if not direction:
        return {**base, "reason": "no directional consensus"}
    if not feed.get("ok"):
        return {**base, "reason": "feed is quarantined"}
    spread_points = _finite(feed.get("spread_points"))
    point = _finite(feed.get("point"))
    stop = _finite(stop_distance)
    target = _finite(target_distance)
    atr_value = _finite(atr_now)
    if (
        spread_points is None or spread_points < 0
        or point is None or point <= 0
    ):
        return {**base, "reason": "quote spread or point size unavailable"}
    if stop is None or stop <= 0 or target is None or target <= 0:
        return {**base, "reason": "ATR geometry unavailable"}
    spread_price = spread_points * point
    return {
        **base,
        "available": True,
        "spread_points": _round(spread_points, 2),
        "spread_price": _round(spread_price, 6),
        "spread_to_stop_pct": _round(spread_price / stop * 100.0, 2),
        "spread_to_target_pct": _round(spread_price / target * 100.0, 2),
        "spread_to_atr_pct": (
            _round(spread_price / atr_value * 100.0, 2)
            if atr_value is not None and atr_value > 0 else None
        ),
        "spread_fraction_of_stop_r": _round(spread_price / stop, 4),
    }


def _limits_and_guard(raw: Any, error: str | None) -> dict:
    if not isinstance(raw, dict):
        return {
            "available": False,
            "reason": error or "risk snapshot unavailable",
            "limits": {}, "guardian": {}, "governor": {},
        }
    guardian = raw.get("guardian") if isinstance(raw.get("guardian"), dict) else {}
    governor = raw.get("governor") if isinstance(raw.get("governor"), dict) else {}
    governor_safe = {
        key: _clean(governor.get(key)) for key in (
            "available", "emergency", "emergency_reason", "locked_out",
            "lockout_until", "loss_streak", "trades_today", "day",
            "pending_stop", "pending_resume",
        ) if key in governor
    }
    if isinstance(governor.get("limits"), dict):
        governor_safe["limits"] = {
            key: _clean(governor["limits"].get(key)) for key in (
                "max_risk_percent_per_trade", "max_daily_loss_percent",
                "max_equity_drawdown_percent", "max_positions",
                "max_same_symbol", "max_gross_leverage", "max_daily_trades",
                "max_loss_streak", "min_rr", "max_spread_points",
            ) if key in governor["limits"]
        }
    if governor.get("error"):
        governor_safe["error"] = str(governor.get("error"))[:240]
    guardian_safe = {
        key: _clean(guardian.get(key)) for key in (
            "available", "day", "day_start_equity", "halted_day",
            "halt_reason", "halted_at", "updated", "reason",
        ) if key in guardian
    }
    return {
        "available": True,
        "reason": error,
        "day": raw.get("day"),
        "daily_pnl": _round(raw.get("daily_pnl"), 2),
        "daily_pnl_source": raw.get("daily_pnl_source"),
        "daily_loss_limit_usd": _round(raw.get("daily_loss_limit_usd"), 2),
        "peak_equity": _round(raw.get("peak_equity"), 2),
        "drawdown_from_peak_pct": _round(raw.get("drawdown_from_peak_pct"), 2),
        "open_positions": raw.get("open_positions"),
        "limits": _active_limits(_section({"risk": raw.get("limits")}, "risk")),
        "guardian": guardian_safe,
        "governor": governor_safe,
    }


def build_board(services: Any, *, now: float | None = None) -> dict:
    """Assemble the read-only account, risk, trial and journal snapshot."""
    clock = float(now if now is not None else time.time())
    config_raw, config_err = _safe(lambda: services.config.raw(), "config")
    config = config_raw if isinstance(config_raw, dict) else {}
    trading = _section(config, "trading")
    risk_cfg = _section(config, "risk")
    agent_cfg = _agent_conf(config)
    symbols = _configured_symbols(config)
    timeframe = str(trading.get("timeframe") or "M15").upper()
    default_symbol = str(trading.get("symbol") or symbols[0]).upper()
    if default_symbol not in symbols:
        default_symbol = symbols[0]

    risk_raw, risk_err = _safe(lambda: services.risk.snapshot(), "risk snapshot")
    risk = _limits_and_guard(risk_raw, risk_err)
    risk = _clean(risk)

    account_raw = risk_raw.get("account") if isinstance(risk_raw, dict) else None
    account_err = risk_err if not isinstance(account_raw, dict) else None
    if account_raw is None:
        fallback, fallback_err = _safe(lambda: services.mt5.account(), "account")
        account_raw = fallback if isinstance(fallback, dict) else None
        account_err = fallback_err or account_err
    account = {
        "available": isinstance(account_raw, dict),
        "reason": None if isinstance(account_raw, dict) else (account_err or "account unavailable"),
        "currency": (account_raw or {}).get("currency") if isinstance(account_raw, dict) else None,
        "balance": _round((account_raw or {}).get("balance"), 2),
        "equity": _round((account_raw or {}).get("equity"), 2),
        "margin": _round((account_raw or {}).get("margin"), 2),
        "free_margin": _round((account_raw or {}).get("free_margin"), 2),
        "profit": _round((account_raw or {}).get("profit"), 2),
    }

    runner_raw = risk_raw.get("runner") if isinstance(risk_raw, dict) else None
    if not isinstance(runner_raw, dict):
        runner_raw, _ = _safe(lambda: services.runner.status(), "runner")
    runner = {
        key: _clean((runner_raw or {}).get(key)) for key in (
            "mode", "pid", "started", "stale", "reason",
        ) if isinstance(runner_raw, dict) and key in runner_raw
    }
    if not runner:
        runner = {"mode": "unknown", "pid": None, "started": None, "stale": True}

    bridge_raw, bridge_err = _safe(lambda: services.bridge_check(), "EA bridge")
    bridge_src = bridge_raw if isinstance(bridge_raw, dict) else {}
    bridge = {
        "listening": bool(bridge_src.get("listening")),
        "host": bridge_src.get("host"),
        "port": bridge_src.get("port"),
        "detail": bridge_src.get("detail") or bridge_err,
    }

    trial_raw, trial_err = _safe(lambda: services.trial.status(), "trial status")
    trial = _trial_view(trial_raw, trial_err)

    magic = trading.get("magic")
    if not isinstance(magic, int) or isinstance(magic, bool):
        magic = 0

    positions = _positions_view(services, magic)
    journal = _journal_view(services)

    research_raw, research_err = _safe(load_research_dossier, "research dossier")
    if isinstance(research_raw, dict):
        research = {**research_raw, "available": True, "reason": None}
    else:
        research = {
            "available": False,
            "reason": research_err or "research dossier unavailable",
            "as_of": None,
            "verification": None,
            "verdict": "UNKNOWN",
            "summary": None,
            "trials": {},
            "report": None,
            "labs": {
                "available": False,
                "as_of": None,
                "verification": None,
                "summary": None,
                "reason": "research dossier unavailable",
                "rows": [],
            },
            "repos": [],
        }

    symbol_rows = [
        _quote_summary(services, symbol, risk_cfg) for symbol in symbols
    ]

    return _clean({
        "ok": True,
        "generated_at": clock,
        "generated_at_iso": datetime.fromtimestamp(clock, timezone.utc).isoformat(),
        "meta": {
            "name": DASHBOARD_NAME,
            "branch": BRANCH,
            "paper_only": PAPER_ONLY,
            "live_enabled": LIVE_ENABLED,
            "read_only": True,
            "refresh_seconds": 5,
            "config_source": "config.json",
            "config_warning": config_err,
            "timeframe": timeframe,
            "symbols": symbols,
            "selected_symbol": default_symbol,
            "timezone": "UTC",
        },
        "account": account,
        "runner": runner,
        "bridge": bridge,
        "risk": risk,
        "positions": positions,
        "symbols": symbol_rows,
        "trial": trial,
        "journal": journal,
        "research": research,
        "engine": {
            "consensus_threshold": _round(agent_cfg.get("consensus_threshold"), 4),
            "atr_sl_mult": _round(agent_cfg.get("atr_sl_mult"), 4),
            "atr_tp_mult": _round(agent_cfg.get("atr_tp_mult"), 4),
            "agents": [
                {
                    "key": meta["key"],
                    "ordinal": meta["ordinal"],
                    "label": meta["label"],
                    "rule": meta["rule"],
                    "weight": _round(agent_cfg.get(meta["weight_key"]), 4),
                }
                for meta in VOICE_META
            ],
            "removed_layers": [dict(item) for item in REMOVED_LAYERS],
            "kept_layers": list(KEPT_LAYERS),
        },
    })


def _direction_label(direction: int) -> str:
    return "LONG" if direction > 0 else "SHORT" if direction < 0 else "FLAT"


def _build_closed_frame(bars: list[dict], agent_cfg: dict) -> tuple[pd.DataFrame | None, str | None]:
    """Return an enriched frame of closed bars, mirroring the runner slice."""
    if not isinstance(bars, list) or len(bars) < 2:
        return None, "not enough bars returned by the data feed"
    raw_closed = bars[:-1]  # the last row is the still-forming candle
    try:
        frame = pd.DataFrame(raw_closed)
        needed_cols = {"time", "open", "high", "low", "close"}
        if not needed_cols.issubset(frame.columns):
            return None, "candle data is missing OHLC fields"
        frame = frame.copy()
        for col in ("open", "high", "low", "close"):
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        frame["time"] = pd.to_datetime(
            pd.to_numeric(frame["time"], errors="coerce"), unit="s", utc=True)
        frame = frame.dropna(subset=["time", "open", "high", "low", "close"])
        if frame.empty:
            return None, "closed candles could not be parsed"
        frame = frame.drop_duplicates(subset=["time"]).set_index("time").sort_index()
        needed = max(
            int(agent_cfg.get("ema_slow", 34)),
            int(agent_cfg.get("rsi_period", 14)),
            int(agent_cfg.get("atr_period", 14)),
            230,
        )
        if len(frame) < needed:
            return None, (
                f"need at least {needed} closed bars for the five voices; "
                f"got {len(frame)}"
            )
        enriched = quant.enrich(frame, agent_cfg)
        if enriched.isna().tail(1).any(axis=None):
            return None, "indicator warm-up produced missing values"
        return enriched, None
    except Exception as exc:  # noqa: BLE001
        return None, f"could not build closed-bar frame: {str(exc)[:200]}"


def compute_voices(
    bars: list[dict],
    agent_cfg: dict,
    *,
    quote: dict | None = None,
    risk_cfg: dict | None = None,
    symbol: str = "",
) -> dict:
    """Compute the five voices and consensus using the runner's own math.

    ``bars`` is the raw candle series exactly as returned by the client: the
    last row is treated as the forming candle and excluded, matching
    ``runner.py``.  This function is pure and returns safe JSON values.
    """
    conf = _agent_conf({"agents": agent_cfg or {}})
    risk = risk_cfg if isinstance(risk_cfg, dict) else {}
    frame, frame_error = _build_closed_frame(bars, conf)
    if frame is None:
        return {
            "available": False,
            "symbol": symbol,
            "reason": frame_error,
            "voices": [],
            "candles": [],
            "consensus_quality": {"available": False, "reason": frame_error},
            "consensus_persistence": {"available": False, "reason": frame_error},
            "cost_hurdle": {"available": False, "reason": frame_error},
            "geometry": {"available": False, "reason": frame_error},
        }

    threshold = float(conf["consensus_threshold"])
    signals = [agent.analyze(frame, conf) for agent in quant.AGENTS]
    consensus = quant.build_consensus(signals, threshold)
    quality = diagnose_consensus(signals, threshold)
    persistence = diagnose_persistence(frame, conf, threshold)
    row = frame.iloc[-1]
    atr_now = float(row["atr"]) if _finite(row.get("atr")) is not None else 0.0
    atr_slow = (float(frame["atr"].tail(96).median())
                if len(frame) >= 96 else atr_now)
    atr_ratio = atr_now / max(atr_slow, 1e-12) if atr_now else None

    quote_data = quote if isinstance(quote, dict) else {}
    feed_quote, quote_error = (quote_data, None) if quote_data else ({}, "quote unavailable")
    limit = spread_limit_for(symbol, risk)
    point = _finite(feed_quote.get("point")) or 0.0
    digits_raw = feed_quote.get("digits")
    digits = int(digits_raw) if isinstance(digits_raw, (int, float)) and not isinstance(digits_raw, bool) else 2
    if quote_error is None:
        verdict = assess_quote(
            feed_quote.get("bid"), feed_quote.get("ask"), point,
            max_spread_points=limit,
        )
        feed = {
            "ok": bool(verdict.valid),
            "reason": verdict.reason or None,
            "bid": _finite(feed_quote.get("bid")),
            "ask": _finite(feed_quote.get("ask")),
            "spread_points": _round(verdict.spread_points, 2),
            "limit_points": _round(limit, 2),
            "point": point,
            "digits": digits,
        }
    else:
        feed = {
            "ok": False, "reason": quote_error, "bid": None, "ask": None,
            "spread_points": None, "limit_points": _round(limit, 2),
            "point": None, "digits": digits,
        }

    voice_rows = []
    by_name = {signal.name: signal for signal in signals}
    for meta in VOICE_META:
        signal = by_name.get(meta["key"])
        if signal is None:
            continue
        direction = int(signal.direction)
        weight = _finite(signal.weight) or 0.0
        confidence = _finite(signal.confidence) or 0.0
        voice_rows.append({
            "key": meta["key"],
            "ordinal": meta["ordinal"],
            "label": meta["label"],
            "rule": meta["rule"],
            "direction": direction,
            "direction_label": _direction_label(direction),
            "weight": _round(weight, 3),
            "confidence": _round(confidence, 3),
            "confidence_pct": _round(max(0.0, min(1.0, confidence)) * 100.0, 1),
            "contribution": _round(weight * confidence * direction, 4),
            "reason": str(signal.reason or ""),
        })

    direction = int(consensus.direction)
    if not feed["ok"]:
        decision = {
            "state": "blocked",
            "label": "FEED QUARANTINED",
            "reason": f"quote quarantined: {feed['reason']}",
            "would_trade": False,
        }
    elif direction == 0:
        decision = {
            "state": "none",
            "label": "NO CONSENSUS",
            "reason": (
                f"weighted strength {consensus.strength:+.3f} is inside the "
                f"±{threshold:.2f} threshold"
            ),
            "would_trade": False,
        }
    else:
        decision = {
            "state": "signal",
            "label": f"{_direction_label(direction)} CONSENSUS",
            "reason": (
                f"weighted strength {consensus.strength:+.3f} clears the "
                f"±{threshold:.2f} threshold; the runner's risk gate is next"
            ),
            "would_trade": False,
        }

    closes = [float(v) for v in frame["close"].tolist()]
    ema_fast = [float(v) for v in frame["ema_fast"].tolist()]
    ema_slow = [float(v) for v in frame["ema_slow"].tolist()]
    chart_rows = []
    for idx in range(max(0, len(frame) - 64), len(frame)):
        stamp = frame.index[idx]
        chart_rows.append({
            "time": float(stamp.timestamp()),
            "open": _round(frame["open"].iloc[idx], 6),
            "high": _round(frame["high"].iloc[idx], 6),
            "low": _round(frame["low"].iloc[idx], 6),
            "close": _round(closes[idx], 6),
            "ema_fast": _round(ema_fast[idx], 6),
            "ema_slow": _round(ema_slow[idx], 6),
        })

    last_close = float(row["close"])
    stop_distance = _round(atr_now * float(conf["atr_sl_mult"]), 6)
    target_distance = _round(atr_now * float(conf["atr_tp_mult"]), 6)
    geometry: dict[str, Any] = {
        "available": bool(direction != 0 and atr_now > 0 and feed["ok"]),
        "reason": None,
        "reference_label": "last closed close",
        "reference": _round(last_close, 6),
        "stop_distance": stop_distance,
        "target_distance": target_distance,
        "rr": _round(
            float(conf["atr_tp_mult"]) / float(conf["atr_sl_mult"]), 3
        ) if float(conf["atr_sl_mult"]) else None,
        "stop": None,
        "target": None,
        "direction": direction,
    }
    if direction == 0:
        geometry["reason"] = "no directional consensus, so no ATR geometry is drawn"
    elif not feed["ok"]:
        geometry["reason"] = "feed is quarantined"
    elif stop_distance is None or target_distance is None or atr_now <= 0:
        geometry["reason"] = "ATR unavailable"
    else:
        if direction > 0:
            geometry["stop"] = _round(last_close - stop_distance, 6)
            geometry["target"] = _round(last_close + target_distance, 6)
        else:
            geometry["stop"] = _round(last_close + stop_distance, 6)
            geometry["target"] = _round(last_close - target_distance, 6)
    cost_hurdle = _cost_hurdle(
        feed, direction, stop_distance, target_distance, atr_now,
    )

    bar_time = float(frame.index[-1].timestamp())
    forming_time = _finite(bars[-1].get("time"))
    tally = {
        "long": sum(1 for v in voice_rows if v["direction"] > 0),
        "short": sum(1 for v in voice_rows if v["direction"] < 0),
        "flat": sum(1 for v in voice_rows if v["direction"] == 0),
    }

    return _clean({
        "available": True,
        "symbol": symbol,
        "computed_at": time.time(),
        "source": "closed-bar read-only recompute with agents.quant",
        "closed_bars_only": True,
        "last_closed_ts": bar_time,
        "forming_ts": forming_time,
        "bars_closed": len(frame),
        "feed": feed,
        "indicators": {
            "close": _round(last_close, 6),
            "ema_fast": _round(row.get("ema_fast"), 6),
            "ema_slow": _round(row.get("ema_slow"), 6),
            "rsi": _round(row.get("rsi"), 2),
            "atr": _round(atr_now, 6),
            "atr_ratio": _round(atr_ratio, 3),
        },
        "voices": voice_rows,
        "tally": tally,
        "consensus": {
            "direction": direction,
            "direction_label": _direction_label(direction),
            "strength": _round(consensus.strength, 4),
            "confidence": _round(consensus.confidence, 4),
            "confidence_pct": _round(consensus.confidence * 100.0, 1),
            "threshold": _round(threshold, 4),
            "passed": direction != 0,
            "formula": "tanh(sum(weight * confidence * direction))",
        },
        "consensus_quality": quality,
        "consensus_persistence": persistence,
        "decision": decision,
        "geometry": geometry,
        "cost_hurdle": cost_hurdle,
        "candles": chart_rows,
        "chart_meta": {
            "ema_fast": int(conf["ema_fast"]),
            "ema_slow": int(conf["ema_slow"]),
            "bars": len(chart_rows),
            "timeframe": None,
        },
    })


def _runner_board(services: Any, symbol: str) -> dict:
    snap, error = _safe(lambda: services.committee.snapshot(), "runner board")
    if error or not isinstance(snap, dict):
        return {"available": False, "stale": True, "reason": error or "runner board unavailable"}
    if not snap.get("available"):
        return {
            "available": False,
            "stale": True,
            "reason": snap.get("reason") or "runner board unavailable",
        }
    row = (snap.get("symbols") or {}).get(symbol)
    if not isinstance(row, dict):
        return {
            "available": False,
            "stale": bool(snap.get("stale")),
            "reason": f"runner board has no entry for {symbol}",
            "age_seconds": _round(snap.get("age_seconds"), 1),
        }
    m = {
        "available": True,
        "stale": bool(snap.get("stale")),
        "age_seconds": _round(snap.get("age_seconds"), 1),
        "warning": snap.get("warning"),
        "mode": snap.get("mode"),
        "row": {
            key: _clean(row.get(key)) for key in (
                "price", "atr", "spread", "regime", "direction", "strength",
                "confidence", "action", "why", "agents",
                "kronos_direction", "kronos_summary", "kronos_agreement",
                "kronos_runs",
            ) if key in row
        },
    }
    return m


def build_symbol_view(
    services: Any,
    symbol: str,
    *,
    now: float | None = None,
    bars_count: int = 400,
) -> dict:
    """Build the five-voice, chart, ATR geometry and runner-board view."""
    clock = float(now if now is not None else time.time())
    symbol = str(symbol or "").strip().upper()
    config_raw, config_err = _safe(lambda: services.config.raw(), "config")
    config = config_raw if isinstance(config_raw, dict) else {}
    trading = _section(config, "trading")
    risk_cfg = _section(config, "risk")
    agent_cfg = _agent_conf(config)
    timeframe = str(trading.get("timeframe") or "M15").upper()
    digits = 2

    quote_raw, quote_error = _safe(lambda: services.mt5.quote(symbol), f"{symbol} quote")
    quote = quote_raw if isinstance(quote_raw, dict) else None
    if isinstance(quote_raw, dict) and quote_raw.get("digits") is not None:
        try:
            digits = int(quote_raw.get("digits"))
        except (TypeError, ValueError):
            digits = 2

    bars_raw, bars_error = _safe(
        lambda: services.mt5.candles(symbol, timeframe, int(bars_count)),
        f"{symbol} candles",
    )
    if bars_error or not isinstance(bars_raw, list):
        view = {
            "available": False,
            "symbol": symbol,
            "timeframe": timeframe,
            "computed_at": clock,
            "reason": bars_error or "candle feed unavailable",
            "quote_error": quote_error,
        }
    else:
        view = compute_voices(
            bars_raw, agent_cfg, quote=quote, risk_cfg=risk_cfg, symbol=symbol,
        )
        view["timeframe"] = timeframe
        view["computed_at"] = clock
        view["chart_meta"]["timeframe"] = timeframe
        if quote_error:
            view.setdefault("feed", {})["reason"] = quote_error
        if view.get("available"):
            view["digits"] = digits
            # Re-round display levels to the broker's digit precision.
            for key in ("close", "ema_fast", "ema_slow", "atr"):
                value = view["indicators"].get(key)
                if value is not None:
                    view["indicators"][key] = round(float(value), digits + 2)
            if view.get("geometry"):
                for key in ("reference", "stop", "target"):
                    value = view["geometry"].get(key)
                    if value is not None:
                        view["geometry"][key] = round(float(value), digits)
    view["config_warning"] = config_err
    view["runner_board"] = _runner_board(services, symbol)
    board_row = view["runner_board"].get("row") if isinstance(view["runner_board"], dict) else None
    if isinstance(board_row, dict) and (
        board_row.get("kronos_summary") or board_row.get("kronos_direction") is not None
    ):
        view["kronos"] = {
            "available": True,
            "direction": board_row.get("kronos_direction"),
            "summary": board_row.get("kronos_summary"),
            "agreement": board_row.get("kronos_agreement"),
            "runs": board_row.get("kronos_runs"),
            "display_only": True,
        }
    else:
        view["kronos"] = {
            "available": False,
            "reason": "no runner Kronos telemetry yet; forecasts never vote in the lean path",
            "display_only": True,
        }
    return _clean(view)
