"""Live-trading gate for the ``funded`` risk profile.

The funded profile is a capital-protection profile, not a licence to trade.
A strategy must first pass a pre-registered forward test with costs before
real prop-firm capital is exposed.  This module enforces that rule at the
last possible moment: ``TradingAgentRunner.start()`` calls
:func:`require_funded_gate` and aborts before a single order can be sent.

Checks (all must pass for a funded live start):

* ``risk.funded_account_login`` is present and matches the MT5 login;
* the terminal is not a demo account (funded capital is real/contest);
* ``risk.funded_starting_balance`` is present, so the 5% peak-drawdown guard
  has a baseline even on a brand-new journal;
* current equity is not already below the starting-balance drawdown floor;
* ``risk.funded_validation_trial_id`` points at a trial in
  ``research/trials/trials.jsonl`` whose ``decision`` is ``pass`` and whose
  ``code_digest`` matches the running source tree (a pass cannot be reused on
  different strategy code).

Dry runs skip the gate: rehearsal must stay possible while a candidate is
still being measured.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

from core.risk_profile import is_funded

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TRIALS = os.path.join(
    ROOT, "research", "trials", "trials.jsonl")


class FundedGateError(RuntimeError):
    """Raised when a funded live start would bypass the validation rule."""

    def __init__(self, reasons: list[str]):
        self.reasons = list(reasons)
        super().__init__(
            "FUNDED LIVE GATE REFUSED\n" +
            "\n".join(f"  - {reason}" for reason in self.reasons) +
            "\nFunded live entries stay at 0.00 lots until every item passes. "
            "Use --dry-run to rehearse, or risk.profile=standard for the demo.")


@lru_cache(maxsize=4)
def current_code_digest(root: str | None = None) -> str | None:
    """Hash the running Python source tree, or ``None`` if it cannot be read.

    The live gate compares this with ``code_digest`` on the passing trial.  A
    pass recorded against older strategy code must not authorise a new build.
    """
    try:
        from research.manifest import source_digest
        return source_digest(root or ROOT)
    except Exception:                                # noqa: BLE001
        return None


def load_trials(path: str | None = None) -> dict[str, dict]:
    """Return ``{trial_id: record}`` from the JSONL registry."""
    out: dict[str, dict] = {}
    path = path or DEFAULT_TRIALS
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                trial_id = record.get("trial_id")
                if isinstance(trial_id, str) and trial_id:
                    out[trial_id] = record
    except FileNotFoundError:
        return out
    return out


def check_funded_gate(cfg: dict, account: Any, *,
                      trials_path: str | None = None,
                      live: bool = True) -> dict:
    """Evaluate every funded gate.  Never raises for a normal refusal.

    Returns ``{"funded": bool, "ok": bool, "reasons": [...], ...}``.
    Accepts either an :class:`AccountSnapshot` or the dashboard's account dict.
    """
    if not is_funded(cfg):
        return {"funded": False, "ok": True, "reasons": []}
    if not live:
        return {"funded": True, "ok": True, "reasons": [],
                "skipped": "dry-run"}

    risk = cfg.get("risk") or {}
    reasons: list[str] = []

    def field(name: str, default: Any = None) -> Any:
        if isinstance(account, dict):
            return account.get(name, default)
        return getattr(account, name, default)

    login = int(field("login", 0) or 0)
    pin_raw = risk.get("funded_account_login")
    if pin_raw in (None, "", 0):
        reasons.append(
            "risk.funded_account_login is required: pin the funded profile to "
            "one broker login")
    else:
        try:
            pin = int(pin_raw)
        except (TypeError, ValueError):
            reasons.append("risk.funded_account_login must be an integer login")
        else:
            if login and login != pin:
                reasons.append(
                    f"account login {login} does not match the funded pin {pin}")

    if field("trade_mode") == 0:
        reasons.append(
            "funded profile is pointed at a DEMO account; "
            "use risk.profile=standard for demos")

    starting = risk.get("funded_starting_balance")
    starting_ok = (isinstance(starting, (int, float)) and
                   not isinstance(starting, bool) and float(starting) > 0)
    if not starting_ok:
        reasons.append(
            "risk.funded_starting_balance is required for the peak-drawdown "
            "guard (for example 100000)")
    else:
        max_dd = risk.get("max_equity_drawdown_percent")
        equity = field("equity", None)
        try:
            equity_value = float(equity) if equity is not None else None
            dd_pct = float(max_dd) if max_dd is not None else 0.0
        except (TypeError, ValueError):
            equity_value, dd_pct = None, 0.0
        if equity_value and equity_value > 0 and dd_pct > 0:
            floor = float(starting) * (1.0 - dd_pct / 100.0)
            if equity_value < floor:
                reasons.append(
                    f"account equity {equity_value:.2f} is already below the "
                    f"{dd_pct:g}% drawdown floor {floor:.2f}; reset the funded "
                    f"account before starting live")

    trial_id = str(risk.get("funded_validation_trial_id") or "").strip()
    trial: dict | None = None
    if not trial_id:
        reasons.append(
            "risk.funded_validation_trial_id is empty: register a forward "
            "trial and pass it before funded live trading")
    else:
        trial = load_trials(trials_path).get(trial_id)
        if trial is None:
            reasons.append(f"validation trial {trial_id!r} is not in the registry")
        elif str(trial.get("decision", "")).lower() != "pass":
            reasons.append(
                f"validation trial {trial_id!r} decision is "
                f"{trial.get('decision')!r}, not 'pass'")
        else:
            expected = str(trial.get("code_digest") or "").strip()
            current = current_code_digest()
            if not expected:
                reasons.append(
                    f"validation trial {trial_id!r} has no code_digest; rerun "
                    f"and register it on the deployed source")
            elif current is None:
                reasons.append(
                    "could not hash the running source tree; refusing a funded "
                    "live start")
            elif expected != current:
                reasons.append(
                    f"validation trial {trial_id!r} was recorded for a "
                    f"different source tree (trial {expected[:12]}, running "
                    f"{current[:12]}); rerun it on the deployed code")

    return {
        "funded": True,
        "ok": not reasons,
        "reasons": reasons,
        "login": login,
        "trial_id": trial_id or None,
        "trial_decision": (trial or {}).get("decision"),
    }


def require_funded_gate(cfg: dict, account: Any, *,
                        trials_path: str | None = None,
                        live: bool = True) -> dict:
    """Raise :class:`FundedGateError` unless every funded check passes."""
    report = check_funded_gate(cfg, account, trials_path=trials_path, live=live)
    if report["funded"] and not report["ok"]:
        raise FundedGateError(report["reasons"])
    return report


__all__ = [
    "DEFAULT_TRIALS",
    "FundedGateError",
    "check_funded_gate",
    "current_code_digest",
    "load_trials",
    "require_funded_gate",
]
