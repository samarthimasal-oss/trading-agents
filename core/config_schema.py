"""Startup configuration validation.

The runner used to read ``config.json`` with direct key indexing, so a typo or
a missing value surfaced as a ``KeyError`` deep inside a trading cycle.  This
module fails **fast and loudly** at startup with a list of every problem, and
applies only safe defaults for optional sections.

It fails **fast and loudly** at startup with a list of every problem, and
applies only safe defaults for optional sections.  Secret *values* are never
logged.
"""
from __future__ import annotations

import math
from typing import Any

from core.risk_profile import apply_profile

TIMEFRAMES = {"M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"}


class ConfigError(ValueError):
    """Raised when ``config.json`` is structurally or numerically invalid."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Invalid configuration:\n" + "\n".join(f"  - {e}" for e in errors))


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _bool(v: Any) -> bool:
    return isinstance(v, bool)


def _str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _section(cfg: dict, name: str, errors: list[str]) -> dict:
    value = cfg.get(name)
    if not isinstance(value, dict):
        errors.append(f"{name}: must be an object")
        return {}
    return value


def _number(errors: list[str], section: dict, path: str, key: str, *,
            lo: float | None = None, hi: float | None = None,
            required: bool = True, default: float | None = None) -> None:
    value = section.get(key, default)
    if value is None:
        if required:
            errors.append(f"{path}.{key}: missing")
        return
    if not _num(value):
        errors.append(f"{path}.{key}: must be a number")
        return
    if lo is not None and value < lo:
        errors.append(f"{path}.{key}: {value} < minimum {lo}")
    if hi is not None and value > hi:
        errors.append(f"{path}.{key}: {value} > maximum {hi}")


def _integer(errors: list[str], section: dict, path: str, key: str, *,
             lo: int | None = None, hi: int | None = None,
             required: bool = True) -> None:
    value = section.get(key)
    if value is None:
        if required:
            errors.append(f"{path}.{key}: missing")
        return
    if not _int(value):
        errors.append(f"{path}.{key}: must be an integer")
        return
    if lo is not None and value < lo:
        errors.append(f"{path}.{key}: {value} < minimum {lo}")
    if hi is not None and value > hi:
        errors.append(f"{path}.{key}: {value} > maximum {hi}")


def _boolean(errors: list[str], section: dict, path: str, key: str,
             *, required: bool = False) -> None:
    if key not in section:
        if required:
            errors.append(f"{path}.{key}: missing")
        return
    if not _bool(section[key]):
        errors.append(f"{path}.{key}: must be true/false")


def _string(errors: list[str], section: dict, path: str, key: str,
            *, required: bool = True) -> None:
    if key not in section or section.get(key) in (None, ""):
        if required:
            errors.append(f"{path}.{key}: missing")
        return
    if not isinstance(section[key], str):
        errors.append(f"{path}.{key}: must be a string")


def validate_config(cfg: dict) -> dict:
    """Validate and lightly normalise ``cfg``.  Returns the same object.

    Raises :class:`ConfigError` with every problem found, not just the first.
    """
    if not isinstance(cfg, dict):
        raise ConfigError(["top level: config must be a JSON object"])

    errors: list[str] = []

    # optional sections get empty defaults so downstream code can rely on them
    for name in ("kronos", "news", "telegram", "ea", "ai"):
        cfg.setdefault(name, {})

    mt5 = _section(cfg, "mt5", errors)
    _string(errors, mt5, "mt5", "terminal_path", required=False)
    _integer(errors, mt5, "mt5", "login", lo=0, required=False)
    _integer(errors, mt5, "mt5", "timeout_ms", lo=1000, hi=600000, required=False)
    _number(errors, mt5, "mt5", "deviation_points", lo=0, hi=10000, required=False)

    trading = _section(cfg, "trading", errors)
    symbols = trading.get("symbols")
    if not isinstance(symbols, list) or not symbols:
        errors.append("trading.symbols: must be a non-empty list")
    elif not all(isinstance(s, str) and s.strip() for s in symbols):
        errors.append("trading.symbols: every entry must be a non-empty string")
    tf = trading.get("timeframe")
    if tf not in TIMEFRAMES:
        errors.append(f"trading.timeframe: {tf!r} is not one of {sorted(TIMEFRAMES)}")
    _integer(errors, trading, "trading", "magic", lo=1)
    _integer(errors, trading, "trading", "bars_history", lo=100, hi=100000)
    _number(errors, trading, "trading", "poll_seconds", lo=1, hi=3600)
    _boolean(errors, trading, "trading", "close_on_opposite")
    if not trading.get("symbol") and isinstance(symbols, list) and symbols:
        trading["symbol"] = symbols[0]
    if trading.get("symbol") and symbols and trading["symbol"] not in symbols:
        # not fatal at runtime (symbol resolution handles suffixes), but it is
        # almost certainly a configuration mistake
        errors.append("trading.symbol: must appear in trading.symbols")

    agents = _section(cfg, "agents", errors)
    for key in ("ema_fast", "ema_slow", "rsi_period", "atr_period", "breakout_lookback"):
        _integer(errors, agents, "agents", key, lo=2, hi=1000)
    for key in ("atr_sl_mult", "atr_tp_mult"):
        _number(errors, agents, "agents", key, lo=0.05, hi=50)
    for key in ("weight_trend", "weight_momentum", "weight_reversion",
                "weight_breakout", "weight_pullback", "weight_kronos"):
        _number(errors, agents, "agents", key, lo=0, hi=10, required=False)
    _number(errors, agents, "agents", "consensus_threshold", lo=0, hi=1)
    if _int(agents.get("ema_fast")) and _int(agents.get("ema_slow")):
        if agents["ema_fast"] >= agents["ema_slow"]:
            errors.append("agents.ema_fast: must be smaller than agents.ema_slow")

    risk = _section(cfg, "risk", errors)
    profile = risk.get("profile", "standard")
    if not isinstance(profile, str) or profile.strip().lower() not in ("standard", "funded"):
        errors.append("risk.profile: must be 'standard' or 'funded'")
    _number(errors, risk, "risk", "risk_percent_per_trade", lo=0, hi=5)
    _number(errors, risk, "risk", "fixed_lot", lo=0, hi=1000, required=False)
    _number(errors, risk, "risk", "max_notional_leverage_per_position", lo=0, hi=100, required=False)
    _integer(errors, risk, "risk", "max_positions", lo=1, hi=50)
    _integer(errors, risk, "risk", "max_open_same_symbol", lo=1, hi=20)
    _number(errors, risk, "risk", "reconcile_seconds", lo=10, hi=86400,
            required=False)
    _number(errors, risk, "risk", "max_daily_loss_percent", lo=0, hi=100)
    _number(errors, risk, "risk", "max_equity_drawdown_percent", lo=0, hi=100)
    _number(errors, risk, "risk", "max_spread_points", lo=0, hi=1_000_000)
    _integer(errors, risk, "risk", "funded_account_login", lo=0,
             required=False)
    _number(errors, risk, "risk", "funded_starting_balance", lo=1,
            hi=1_000_000_000, required=False)
    _string(errors, risk, "risk", "funded_validation_trial_id",
            required=False)
    boundary = risk.get("funded_day_boundary", "server")
    if boundary not in ("server", "utc"):
        errors.append("risk.funded_day_boundary: must be 'server' or 'utc'")
    per_symbol_spreads = risk.get("max_spread_points_by_symbol")
    if per_symbol_spreads is not None:
        if not isinstance(per_symbol_spreads, dict):
            errors.append("risk.max_spread_points_by_symbol: must be an object")
        else:
            for sym, limit in per_symbol_spreads.items():
                if not isinstance(sym, str) or not sym.strip():
                    errors.append("risk.max_spread_points_by_symbol: keys must be symbol names")
                    continue
                if not _num(limit) or float(limit) < 0 or float(limit) > 1_000_000:
                    errors.append(
                        f"risk.max_spread_points_by_symbol.{sym}: must be a number between 0 and 1000000"
                    )
    for key in ("breakeven_atr", "trailing_atr", "trailing_step_atr",
                "dead_market_atr_ratio", "min_gap_seconds_between_same_symbol_trades"):
        _number(errors, risk, "risk", key, lo=0, hi=1_000_000, required=False)
    _number(errors, risk, "risk", "partial_close_at_r", lo=0.1, hi=100, required=False)
    _number(errors, risk, "risk", "partial_close_pct", lo=1, hi=100, required=False)
    _number(errors, risk, "risk", "time_stop_minutes", lo=0, hi=100000, required=False)
    _boolean(errors, risk, "risk", "partial_close_enabled")
    # V2 governor limits: optional, safe defaults live in the governor itself.
    for key in ("max_gross_leverage", "max_entry_slippage_atr",
                "min_stop_atr", "max_stop_atr", "min_rr",
                "min_margin_level", "min_scale", "soft_loss_scale"):
        _number(errors, risk, "risk", key, lo=0, hi=1000, required=False)
    for key in ("max_daily_trades", "max_loss_streak", "soft_loss_streak"):
        _integer(errors, risk, "risk", key, lo=0, hi=10000, required=False)
    _number(errors, risk, "risk", "loss_streak_cooldown_hours", lo=0,
            hi=336, required=False)
    _string(errors, risk, "risk", "governor_state_file", required=False)
    hours = risk.get("trading_hours_utc")
    if not isinstance(hours, list) or len(hours) != 2 or not all(_num(h) for h in hours):
        errors.append("risk.trading_hours_utc: must be [start_hour, end_hour]")
    elif not (0 <= hours[0] < hours[1] <= 24):
        errors.append("risk.trading_hours_utc: require 0 <= start < end <= 24")

    kronos = cfg.get("kronos") or {}
    _boolean(errors, kronos, "kronos", "enabled")
    if kronos.get("enabled", False):
        _integer(errors, kronos, "kronos", "ensemble_runs", lo=1, hi=10)
        _number(errors, kronos, "kronos", "min_agreement", lo=0, hi=1)
        _integer(errors, kronos, "kronos", "lookback", lo=60, hi=100000)
        _integer(errors, kronos, "kronos", "pred_len", lo=1, hi=512)
        _integer(errors, kronos, "kronos", "max_context", lo=64, hi=100000, required=False)
        _number(errors, kronos, "kronos", "max_path_move_atr", lo=0.5, hi=100,
                required=False)
        tfs = kronos.get("timeframes")
        if tfs is not None and (not isinstance(tfs, list) or not all(isinstance(x, str) for x in tfs)):
            errors.append("kronos.timeframes: must be a list of timeframe strings")

    news = cfg.get("news") or {}
    _boolean(errors, news, "news", "enabled")
    _number(errors, news, "news", "window_before_min", lo=0, hi=1440, required=False)
    _number(errors, news, "news", "window_after_min", lo=0, hi=1440, required=False)

    telegram = cfg.get("telegram") or {}
    _boolean(errors, telegram, "telegram", "enabled")
    if telegram.get("enabled"):
        if not (telegram.get("bot_token") or telegram.get("token_file")):
            errors.append("telegram: enabled but bot_token and token_file are both empty")

    ea = cfg.get("ea") or {}
    _boolean(errors, ea, "ea", "enabled")
    _boolean(errors, ea, "ea", "allow_live")
    host = ea.get("host", "127.0.0.1")
    if not isinstance(host, str) or not host.strip():
        errors.append("ea.host: must be a non-empty string")
    elif host not in ("127.0.0.1", "localhost", "::1"):
        errors.append("ea.host: v1 supports loopback only (127.0.0.1/localhost/::1)")
    _integer(errors, ea, "ea", "port", lo=1, hi=65535, required=False)
    _integer(errors, ea, "ea", "heartbeat_ms", lo=250, hi=60000, required=False)
    _number(errors, ea, "ea", "ack_timeout_seconds", lo=1, hi=120, required=False)
    _number(errors, ea, "ea", "disconnect_grace_seconds", lo=5, hi=600,
            required=False)
    _string(errors, ea, "ea", "token_file", required=False)

    strategies = cfg.get("strategies")
    if strategies is not None:
        if not isinstance(strategies, dict):
            errors.append("strategies: must be an object")
        else:
            _boolean(errors, strategies, "strategies", "enabled")
            _number(errors, strategies, "strategies", "min_confidence", lo=0, hi=1,
                    required=False)
            _number(errors, strategies, "strategies", "min_rr", lo=0, hi=10,
                    required=False)
            _integer(errors, strategies, "strategies", "max_signals_per_bar",
                     lo=1, hi=20, required=False)
            _boolean(errors, strategies, "strategies", "allow_opposite_directions")
            _boolean(errors, strategies, "strategies", "live_enabled")
            _number(errors, strategies, "strategies", "cooldown_seconds",
                    lo=0, hi=86400, required=False)
            _string(errors, strategies, "strategies", "promotion_file",
                    required=False)
            live_engines = strategies.get("live_engines")
            known_live = {"trend", "breakout", "smc", "momentum",
                          "mean_reversion"}
            if live_engines is not None:
                if not isinstance(live_engines, list) or not all(
                        isinstance(name, str) and name.strip()
                        for name in live_engines):
                    errors.append(
                        "strategies.live_engines: must be a list of engine names")
                else:
                    for name in live_engines:
                        if name not in known_live:
                            errors.append(
                                f"strategies.live_engines: unknown engine {name!r}")
            weights = strategies.get("weights")
            if weights is not None and not isinstance(weights, dict):
                errors.append("strategies.weights: must be an object")
            elif isinstance(weights, dict):
                for name, weight in weights.items():
                    if not _num(weight) or float(weight) < 0 or float(weight) > 10:
                        errors.append(
                            f"strategies.weights.{name}: must be between 0 and 10")
            engines = strategies.get("engines")
            known = {"trend", "breakout", "smc", "momentum", "mean_reversion"}
            if engines is not None and not isinstance(engines, dict):
                errors.append("strategies.engines: must be an object")
            elif isinstance(engines, dict):
                for name, params in engines.items():
                    if name not in known:
                        errors.append(f"strategies.engines.{name}: unknown strategy")
                        continue
                    if not isinstance(params, dict):
                        errors.append(f"strategies.engines.{name}: must be an object")
                        continue
                    _boolean(errors, params, f"strategies.engines.{name}", "enabled")
            replay = strategies.get("replay")
            if replay is not None:
                if not isinstance(replay, dict):
                    errors.append("strategies.replay: must be an object")
                else:
                    for key in ("spread_points", "slippage_points", "point"):
                        _number(errors, replay, "strategies.replay", key,
                                lo=0, hi=1_000_000, required=False)
                    _integer(errors, replay, "strategies.replay", "digits",
                             lo=0, hi=10, required=False)
                    _integer(errors, replay, "strategies.replay", "warmup_bars",
                             lo=1, hi=100000, required=False)
                    _integer(errors, replay, "strategies.replay",
                             "max_open_positions", lo=1, hi=100, required=False)

    ai = cfg.get("ai") or {}
    _boolean(errors, ai, "ai", "enabled")
    _boolean(errors, ai, "ai", "fail_closed")
    _number(errors, ai, "ai", "threshold", lo=0, hi=1, required=False)
    _number(errors, ai, "ai", "min_oos_auc", lo=0, hi=1, required=False)
    _string(errors, ai, "ai", "model_path", required=False)
    _string(errors, ai, "ai", "metadata_path", required=False)

    backtest = cfg.get("backtest")
    if backtest is not None:
        if not isinstance(backtest, dict):
            errors.append("backtest: must be an object")
        else:
            _number(errors, backtest, "backtest", "start_equity", lo=1,
                    hi=1_000_000_000, required=False)
            _integer(errors, backtest, "backtest", "bars_history", lo=100,
                     hi=100000, required=False)
            for key in ("commission_per_lot_round_turn", "slippage_points",
                        "spread_points"):
                _number(errors, backtest, "backtest", key, lo=0,
                        hi=1_000_000, required=False)
            floors = backtest.get("spread_points_by_symbol")
            if floors is not None:
                if not isinstance(floors, dict):
                    errors.append("backtest.spread_points_by_symbol: must be an object")
                else:
                    for sym, floor in floors.items():
                        if not isinstance(sym, str) or not sym.strip():
                            errors.append(
                                "backtest.spread_points_by_symbol: keys must be symbol names")
                            continue
                        if not _num(floor) or float(floor) < 0 or float(floor) > 1_000_000:
                            errors.append(
                                f"backtest.spread_points_by_symbol.{sym}: "
                                "must be a number between 0 and 1000000")

    logging_cfg = _section(cfg, "logging", errors)
    _string(errors, logging_cfg, "logging", "db_file")
    _string(errors, logging_cfg, "logging", "log_file")

    if errors:
        raise ConfigError(errors)

    # Funded mode is enforced here, not only in the runner: every caller that
    # validates a config (CLI, API settings, tuner) gets the tightened limits.
    apply_profile(cfg)
    return cfg
