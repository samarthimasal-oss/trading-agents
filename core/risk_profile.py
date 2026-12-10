"""Risk profiles for live trading.

``standard`` is the historical behaviour (0.5% per trade, 2.5x notional).
``funded`` is a *hard* prop-firm profile: it only ever tightens the
configured limits, never loosens them, so a stale or optimistic
``config.json`` cannot accidentally put a funded account over its rules.

The funded caps are deliberately below common challenge limits:

======================  ==========  ==============================
limit                   funded      typical firm limit
======================  ==========  ==============================
risk per trade          0.25%       0.5-1% (often informal)
max notional / trade    1.0x        1:100 leverage (2-3x is common)
max positions           2           -
max daily loss          2.0%        4-5%
max equity drawdown     5.0%        6-10%
======================  ==========  ==============================

These caps protect capital.  They do **not** create an edge: the strategy
must still pass a pre-registered forward test before funded capital is at
risk.  See ``docs/funded-account.md``.
"""
from __future__ import annotations

from typing import Any

PROFILES = ("standard", "funded")

# The funded profile can only tighten these values.
FUNDED_CAPS: dict[str, float] = {
    "risk_percent_per_trade": 0.25,
    "max_notional_leverage_per_position": 1.0,
    "max_positions": 2,
    "max_open_same_symbol": 1,
    "max_daily_loss_percent": 2.0,
    "max_equity_drawdown_percent": 5.0,
}

# Zero means "disabled" for these guards; funded mode must not disable them.
_GUARD_KEYS = {
    "max_notional_leverage_per_position",
    "max_daily_loss_percent",
    "max_equity_drawdown_percent",
}


def normalize_profile(value: Any) -> str:
    """Return a known profile name or raise ``ValueError``."""
    profile = str(value if value is not None else "standard").strip().lower()
    if profile not in PROFILES:
        raise ValueError(
            f"risk.profile: {value!r} is not one of {list(PROFILES)}")
    return profile


def is_funded(cfg: dict) -> bool:
    """True when the effective risk profile is ``funded``.

    Accepts either a full config (with a ``risk`` section) or the risk
    section itself, which keeps call sites and tests simple.
    """
    if not isinstance(cfg, dict):
        return False
    risk = cfg.get("risk") if isinstance(cfg.get("risk"), dict) else cfg
    return normalize_profile(risk.get("profile", "standard")) == "funded"


def _num(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and float(value) == float(value))


def apply_profile(cfg: dict, profile: str | None = None) -> dict:
    """Apply a profile to ``cfg`` in place and return it.

    ``profile`` overrides the config value (used by ``--profile``).  In
    funded mode every risk limit is reduced to the smaller of the configured
    value and :data:`FUNDED_CAPS`.  Existing stricter values are preserved.
    """
    risk = cfg.get("risk")
    if not isinstance(risk, dict):
        return cfg

    if profile is not None:
        risk["profile"] = normalize_profile(profile)
    name = normalize_profile(risk.get("profile", "standard"))
    risk["profile"] = name

    if name != "funded":
        return cfg

    for key, cap in FUNDED_CAPS.items():
        current = risk.get(key)
        if key in _GUARD_KEYS:
            # 0/None means the guard was disabled; funded mode re-enables it.
            if current is None or not _num(current) or float(current) <= 0:
                risk[key] = cap
            elif float(current) > cap:
                risk[key] = cap
        elif current is None or not _num(current) or float(current) > cap:
            risk[key] = cap
    return cfg


def profile_summary(cfg: dict) -> dict:
    """Effective risk limits for display/health checks."""
    risk = (cfg.get("risk") if isinstance(cfg, dict) else None) or {}
    name = normalize_profile(risk.get("profile", "standard"))
    out = {"profile": name, "funded": name == "funded"}
    for key in FUNDED_CAPS:
        out[key] = risk.get(key)
    return out


def describe(cfg: dict) -> str:
    """One-line human summary used by ``main.py check`` and logs."""
    s = profile_summary(cfg)
    if not s["funded"]:
        return (f"standard ({s.get('risk_percent_per_trade')}%/trade, "
                f"{s.get('max_notional_leverage_per_position')}x notional, "
                f"{s.get('max_daily_loss_percent')}% daily, "
                f"{s.get('max_equity_drawdown_percent')}% max DD)")
    return (f"FUNDED ({s['risk_percent_per_trade']}%/trade, "
            f"{s['max_notional_leverage_per_position']}x notional, "
            f"max {s['max_positions']} pos, "
            f"{s['max_daily_loss_percent']}% daily, "
            f"{s['max_equity_drawdown_percent']}% max DD)")


__all__ = [
    "FUNDED_CAPS",
    "PROFILES",
    "apply_profile",
    "describe",
    "is_funded",
    "normalize_profile",
    "profile_summary",
]
