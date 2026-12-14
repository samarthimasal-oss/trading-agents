"""Read-only funded-account status: buffers, drawdown, gate and verdict.

This is the operator's pre-flight view.  It never sends an order and never
changes guardian state.  ``main.py funded-status`` prints it; the same data can
be exposed by the dashboard/API.

The status deliberately reports the **binding** limit: the account is
``BLOCKED`` when the live gate refuses, when the daily loss budget is used up,
or when the peak-drawdown buffer is exhausted.  A funded live size of 0.00 is
therefore visible as a blocked gate, not as a green light.
"""
from __future__ import annotations

from typing import Any

from core.funded_preflight import check_funded_gate
from core.risk_profile import describe, is_funded, profile_summary


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number else default


def _money(value: float) -> float:
    return round(float(value), 2)


def build_status(cfg: dict, account: Any, *,
                 day_start_equity: float | None = None,
                 peak_equity: float | None = None,
                 trials_path: str | None = None,
                 live: bool = True) -> dict:
    """Compute the funded-account dashboard.

    ``day_start_equity`` and ``peak_equity`` come from persisted guardian
    state when available.  Missing values fall back to the conservative
    ``max(equity, balance)`` and the configured starting balance.
    """
    risk = cfg.get("risk") or {}
    funded = is_funded(cfg)

    def field(name: str, default: Any = None) -> Any:
        if isinstance(account, dict):
            return account.get(name, default)
        return getattr(account, name, default)

    equity = max(0.0, _num(field("equity", 0.0)))
    balance = max(0.0, _num(field("balance", 0.0)))
    login = int(field("login", 0) or 0)

    day_start = max(0.0, _num(day_start_equity, max(equity, balance)))
    if day_start <= 0:
        day_start = max(equity, balance)

    daily_limit_pct = _num(risk.get("max_daily_loss_percent"))
    daily_limit = day_start * daily_limit_pct / 100.0
    daily_loss = max(0.0, day_start - equity)
    daily_remaining = max(0.0, daily_limit - daily_loss)

    baseline = _num(risk.get("funded_starting_balance"))
    peak = max(_num(peak_equity), baseline, equity)
    drawdown_usd = max(0.0, peak - equity)
    max_dd_pct = _num(risk.get("max_equity_drawdown_percent"))
    dd_limit_usd = peak * max_dd_pct / 100.0
    dd_remaining = max(0.0, dd_limit_usd - drawdown_usd)
    drawdown_pct = (drawdown_usd / peak * 100.0) if peak > 0 else 0.0

    gate = check_funded_gate(cfg, account, trials_path=trials_path, live=live)

    blockers: list[str] = []
    if not funded:
        blockers.append("risk.profile is not 'funded'")
    if daily_limit > 0 and daily_loss >= daily_limit:
        blockers.append(
            f"daily loss {daily_loss:.2f} has reached the {daily_limit_pct:g}% "
            f"limit {daily_limit:.2f}")
    if peak > 0 and dd_limit_usd > 0 and drawdown_usd >= dd_limit_usd:
        blockers.append(
            f"drawdown {drawdown_usd:.2f} has reached the {max_dd_pct:g}% "
            f"limit {dd_limit_usd:.2f}")
    blockers.extend(gate.get("reasons") or [])

    if not funded:
        verdict = "NOT_FUNDED"
    elif blockers:
        verdict = "BLOCKED"
    else:
        verdict = "READY"

    return {
        "profile": profile_summary(cfg),
        "summary": describe(cfg),
        "funded": funded,
        "verdict": verdict,
        "blockers": blockers,
        "login": login,
        "trade_mode": field("trade_mode"),
        "equity": _money(equity),
        "balance": _money(balance),
        "day_start_equity": _money(day_start),
        "daily_loss": _money(daily_loss),
        "daily_limit": _money(daily_limit),
        "daily_limit_percent": daily_limit_pct,
        "daily_remaining": _money(daily_remaining),
        "daily_used_percent": (round(daily_loss / daily_limit * 100.0, 1)
                               if daily_limit > 0 else 0.0),
        "peak_equity": _money(peak),
        "drawdown": _money(drawdown_usd),
        "drawdown_percent": round(drawdown_pct, 2),
        "max_drawdown_percent": max_dd_pct,
        "drawdown_limit": _money(dd_limit_usd),
        "drawdown_remaining": _money(dd_remaining),
        "gate": gate,
    }


def format_status(status: dict) -> str:
    """Human-readable block for the CLI."""
    gate = status.get("gate") or {}
    lines = [
        f"Funded status :: login {status.get('login') or '-'} "
        f"(trade_mode {status.get('trade_mode')})",
        f"profile        {status.get('summary')}",
        f"equity         {status.get('equity'):,.2f}   "
        f"balance {status.get('balance'):,.2f}",
        f"daily loss     {status.get('daily_loss'):,.2f} / "
        f"{status.get('daily_limit'):,.2f} "
        f"({status.get('daily_limit_percent'):g}%)   "
        f"remaining {status.get('daily_remaining'):,.2f}",
        f"drawdown       {status.get('drawdown_percent'):.2f}% / "
        f"{status.get('max_drawdown_percent'):g}%   "
        f"from peak {status.get('peak_equity'):,.2f}   "
        f"remaining {status.get('drawdown_remaining'):,.2f}",
        f"live gate      {'PASS' if gate.get('ok') else 'REFUSED'}"
        + (f" (trial {gate.get('trial_id')})" if gate.get("trial_id") else ""),
    ]
    for reason in status.get("blockers") or []:
        lines.append(f"  - {reason}")
    lines.append(f"verdict        {status.get('verdict')}")
    return "\n".join(lines)


__all__ = ["build_status", "format_status"]
