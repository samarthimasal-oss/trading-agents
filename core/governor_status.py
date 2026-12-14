"""Read-only governor status and operator halt flags.

The governor lives inside the runner process.  Dashboards and CLIs must not
reach into it directly, so they read the persisted state file and write
one-shot flag files that the runner consumes on its next cycle.  A halt flag
never bypasses the governor: it only asks the governor to halt.
"""
from __future__ import annotations

import json
import os
import time

from core.risk_governor import limits_from_config, resolve_state_path

DEFAULT_STATE = os.path.join("state", "governor_state.json")


def resolve_state_file(cfg: dict | None = None,
                       state_file: str | None = None) -> str:
    risk = (cfg or {}).get("risk") or {}
    return resolve_state_path(
        state_file or risk.get("governor_state_file") or DEFAULT_STATE)


def _flag_path(state_file: str, name: str) -> str:
    folder = os.path.dirname(state_file) or "."
    return os.path.join(folder, name)


def status(cfg: dict | None = None, *, state_file: str | None = None,
           now: float | None = None) -> dict:
    """Normalized governor state plus the limits it is enforcing."""
    path = resolve_state_file(cfg, state_file)
    state: dict = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            state = loaded
    except FileNotFoundError:
        state = {}
    except Exception:                                # noqa: BLE001
        state = {}
    stamp = time.time() if now is None else float(now)
    lockout = float(state.get("lockout_until") or 0.0)
    limits = limits_from_config(cfg)
    return {
        "state_file": path,
        "emergency": bool(state.get("emergency")),
        "emergency_reason": state.get("emergency_reason") or "",
        "locked_out": lockout > stamp,
        "lockout_until": lockout,
        "loss_streak": int(state.get("loss_streak") or 0),
        "trades_today": int(state.get("trades_today") or 0),
        "day": state.get("day") or "",
        "day_start_equity": state.get("day_start_equity") or 0.0,
        "peak_equity": state.get("peak_equity") or 0.0,
        "pending_stop": os.path.exists(_flag_path(path, "emergency_stop.flg")),
        "pending_resume": os.path.exists(
            _flag_path(path, "emergency_resume.flg")),
        "limits": {
            "max_risk_percent_per_trade": limits.max_risk_percent_per_trade,
            "max_daily_loss_percent": limits.max_daily_loss_percent,
            "max_equity_drawdown_percent": limits.max_equity_drawdown_percent,
            "max_positions": limits.max_positions,
            "max_same_symbol": limits.max_same_symbol,
            "max_gross_leverage": limits.max_gross_leverage,
            "max_daily_trades": limits.max_daily_trades,
            "max_loss_streak": limits.max_loss_streak,
            "soft_loss_streak": limits.soft_loss_streak,
            "min_rr": limits.min_rr,
            "max_spread_points": limits.max_spread_points,
        },
    }


def request_stop(reason: str = "operator halt", *,
                 cfg: dict | None = None,
                 state_file: str | None = None) -> dict:
    path = _flag_path(resolve_state_file(cfg, state_file),
                      "emergency_stop.flg")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(reason or "operator halt")[:200])
    return {"ok": True, "flag": path,
            "note": "processed on the runner's next cycle"}


def request_resume(*, cfg: dict | None = None,
                   state_file: str | None = None) -> dict:
    path = _flag_path(resolve_state_file(cfg, state_file),
                      "emergency_resume.flg")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w", encoding="utf-8").close()
    return {"ok": True, "flag": path,
            "note": "processed on the runner's next cycle"}


__all__ = [
    "DEFAULT_STATE",
    "request_resume",
    "request_stop",
    "resolve_state_file",
    "status",
]
