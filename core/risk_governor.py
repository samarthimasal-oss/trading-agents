"""Independent pre-trade risk governor.

The governor is the last word before an order reaches the executor.  It is
deliberately separate from signal generation and from position sizing: a
strategy may propose, the risk agent may size, but the governor decides
whether *any* new risk is allowed right now.

It checks, in order:

  * emergency stop / manual lockout;
  * account validity and trading permission;
  * daily loss and peak-equity drawdown;
  * margin level;
  * spread and entry slippage;
  * position counts and duplicate entries;
  * gross exposure and per-position notional;
  * per-trade risk, stop distance and R:R;
  * loss streak, cooldown and daily trade count.

State (emergency flag, loss streak, lockout, day/peak baselines) is persisted
to a small JSON file so a restart cannot silently reset a risk halt.  The
guardian remains an independent account-wide backstop.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import dataclass, field
from typing import Any, Iterable

log = logging.getLogger("governor")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_STATE = os.path.join("state", "governor_state.json")


def resolve_state_path(path: str | None = None) -> str:
    """Anchor a relative governor state path at the repository root.

    The dashboard, API and runner are separate processes.  They must all
    read and write the same state/flag files even when one is started from a
    different working directory.
    """
    raw = str(path or _DEFAULT_STATE)
    return raw if os.path.isabs(raw) else os.path.join(_ROOT, raw)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


@dataclass(frozen=True)
class GovernorLimits:
    max_risk_percent_per_trade: float = 1.0
    max_daily_loss_percent: float = 3.0
    max_equity_drawdown_percent: float = 8.0
    max_positions: int = 3
    max_same_symbol: int = 1
    max_gross_leverage: float = 2.0
    max_notional_leverage_per_position: float = 1.0
    max_daily_trades: int = 8
    max_loss_streak: int = 3
    loss_streak_cooldown_hours: float = 12.0
    soft_loss_streak: int = 2
    soft_loss_scale: float = 0.5
    max_entry_slippage_atr: float = 0.35
    min_stop_atr: float = 0.15
    max_stop_atr: float = 4.0
    min_rr: float = 1.2
    min_margin_level: float = 150.0
    max_spread_points: float = 50.0
    max_spread_points_by_symbol: dict[str, float] = field(default_factory=dict)
    min_entry_gap_seconds: float = 0.0
    min_scale: float = 0.25


@dataclass(frozen=True)
class GovernorCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class GovernorDecision:
    approved: bool
    scale: float
    reasons: tuple[str, ...]
    checks: tuple[GovernorCheck, ...]
    lockout_until: float = 0.0

    def as_dict(self) -> dict:
        return {
            "approved": self.approved,
            "scale": round(self.scale, 4),
            "reasons": list(self.reasons),
            "lockout_until": self.lockout_until,
            "checks": [{"name": c.name, "passed": c.passed,
                        "detail": c.detail} for c in self.checks],
        }


def limits_from_config(cfg: dict | None) -> GovernorLimits:
    risk = (cfg or {}).get("risk") or {}
    per_trade = _num(risk.get("risk_percent_per_trade"), 1.0)
    max_positions = max(1, int(_num(risk.get("max_positions"), 3)))
    per_position = _num(risk.get("max_notional_leverage_per_position"), 1.0)
    gross = risk.get("max_gross_leverage")
    if gross is None:
        gross = max(1.0, per_position * max_positions)
    spreads = risk.get("max_spread_points_by_symbol") or {}
    return GovernorLimits(
        max_risk_percent_per_trade=max(0.0, per_trade),
        max_daily_loss_percent=_num(risk.get("max_daily_loss_percent"), 3.0),
        max_equity_drawdown_percent=_num(
            risk.get("max_equity_drawdown_percent"), 8.0),
        max_positions=max_positions,
        max_same_symbol=max(1, int(_num(risk.get("max_open_same_symbol"), 1))),
        max_gross_leverage=max(0.0, _num(gross, 2.0)),
        max_notional_leverage_per_position=max(0.0, per_position),
        max_daily_trades=max(1, int(_num(risk.get("max_daily_trades"), 8))),
        max_loss_streak=max(1, int(_num(risk.get("max_loss_streak"), 3))),
        loss_streak_cooldown_hours=max(
            0.0, _num(risk.get("loss_streak_cooldown_hours"), 12.0)),
        soft_loss_streak=max(0, int(_num(risk.get("soft_loss_streak"), 2))),
        soft_loss_scale=min(1.0, max(0.0, _num(
            risk.get("soft_loss_scale"), 0.5))),
        max_entry_slippage_atr=max(0.0, _num(
            risk.get("max_entry_slippage_atr"), 0.35)),
        min_stop_atr=max(0.0, _num(risk.get("min_stop_atr"), 0.15)),
        max_stop_atr=max(0.0, _num(risk.get("max_stop_atr"), 4.0)),
        min_rr=max(0.0, _num(risk.get("min_rr"), 1.2)),
        min_margin_level=_num(risk.get("min_margin_level"), 150.0),
        max_spread_points=_num(risk.get("max_spread_points"), 50.0),
        max_spread_points_by_symbol={
            str(k).upper(): _num(v) for k, v in dict(spreads).items()},
        min_entry_gap_seconds=max(0.0, _num(
            risk.get("min_gap_seconds_between_same_symbol_trades"), 0.0)),
        min_scale=min(1.0, max(0.0, _num(risk.get("min_scale"), 0.25))),
    )


class RiskGovernor:
    def __init__(self, cfg: dict | None = None,
                 state_file: str | None = None,
                 *, clock=time.time):
        risk = (cfg or {}).get("risk") or {}
        self.limits = limits_from_config(cfg)
        self.state_file = resolve_state_path(
            state_file or risk.get("governor_state_file") or _DEFAULT_STATE)
        self.clock = clock
        self._state = self._default_state()
        self._load()

    # ------------------------------------------------------------------ state
    @staticmethod
    def _default_state() -> dict:
        return {
            "day": "",
            "day_start_equity": 0.0,
            "peak_equity": 0.0,
            "loss_streak": 0,
            "lockout_until": 0.0,
            "emergency": False,
            "emergency_reason": "",
            "trades_today": 0,
            "last_entry": {},
            "last_setup": {},
            "updated": 0.0,
        }

    def _load(self) -> None:
        try:
            with open(self.state_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self._state.update({k: v for k, v in data.items()
                                    if k in self._state})
                if not isinstance(self._state.get("last_entry"), dict):
                    self._state["last_entry"] = {}
        except FileNotFoundError:
            return
        except Exception as exc:                     # noqa: BLE001
            log.warning("governor state unreadable (starting fresh): %s", exc)

    def _persist(self) -> None:
        self._state["updated"] = self.clock()
        try:
            folder = os.path.dirname(self.state_file) or "."
            os.makedirs(folder, exist_ok=True)
            tmp = self.state_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._state, fh)
            os.replace(tmp, self.state_file)
        except Exception:                            # noqa: BLE001
            log.warning("could not persist governor state", exc_info=True)

    @staticmethod
    def day_key(now: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(float(now)))

    def _roll_day(self, now: float, equity: float) -> None:
        today = self.day_key(now)
        if self._state.get("day") == today:
            return
        previous = self._state.get("day")
        self._state["day"] = today
        self._state["day_start_equity"] = float(equity)
        if previous:
            self._state["trades_today"] = 0
        if self._state.get("lockout_until", 0.0) and \
                self._state["lockout_until"] <= now:
            self._state["lockout_until"] = 0.0
        self._persist()

    # ------------------------------------------------------------------ events
    def note_entry(self, symbol: str, setup_id: str = "",
                   now: float | None = None) -> None:
        stamp = self.clock() if now is None else float(now)
        self._state["trades_today"] = int(
            self._state.get("trades_today", 0)) + 1
        key = str(symbol or "").upper()
        self._state.setdefault("last_entry", {})[key] = stamp
        if setup_id:
            self._state.setdefault("last_setup", {})[setup_id] = stamp
        self._persist()

    def note_result(self, net_pnl: float | None = None,
                    r_multiple: float | None = None,
                    now: float | None = None) -> dict:
        """Update the loss streak from a *closed* trade result."""
        stamp = self.clock() if now is None else float(now)
        if net_pnl is None and r_multiple is None:
            return self.status(now=stamp)
        loss = (net_pnl is not None and float(net_pnl) < 0) or (
            r_multiple is not None and float(r_multiple) < 0)
        if loss:
            streak = int(self._state.get("loss_streak", 0)) + 1
            self._state["loss_streak"] = streak
            if streak >= self.limits.max_loss_streak:
                until = stamp + self.limits.loss_streak_cooldown_hours * 3600.0
                self._state["lockout_until"] = max(
                    float(self._state.get("lockout_until", 0.0)), until)
                log.error("GOVERNOR LOCKOUT: %d consecutive losses; entries "
                          "paused until %s", streak,
                          time.strftime("%Y-%m-%d %H:%M UTC",
                                        time.gmtime(until)))
        else:
            self._state["loss_streak"] = 0
        self._persist()
        return self.status(now=stamp)

    def emergency_stop(self, reason: str = "manual emergency stop",
                       now: float | None = None) -> dict:
        self._state["emergency"] = True
        self._state["emergency_reason"] = str(reason)
        self._state["lockout_until"] = max(
            float(self._state.get("lockout_until", 0.0)),
            (self.clock() if now is None else float(now)) + 24 * 3600.0)
        self._persist()
        log.error("GOVERNOR EMERGENCY STOP: %s", reason)
        return self.status(now=now)

    def resume(self, now: float | None = None) -> dict:
        self._state["emergency"] = False
        self._state["emergency_reason"] = ""
        self._state["lockout_until"] = 0.0
        self._state["loss_streak"] = 0
        self._persist()
        log.warning("Governor manually resumed")
        return self.status(now=now)

    def status(self, now: float | None = None) -> dict:
        stamp = self.clock() if now is None else float(now)
        lockout = float(self._state.get("lockout_until", 0.0) or 0.0)
        peak = float(self._state.get("peak_equity", 0.0) or 0.0)
        return {
            "emergency": bool(self._state.get("emergency")),
            "emergency_reason": self._state.get("emergency_reason") or "",
            "lockout_until": lockout,
            "locked_out": lockout > stamp,
            "loss_streak": int(self._state.get("loss_streak", 0) or 0),
            "day": self._state.get("day") or "",
            "day_start_equity": float(
                self._state.get("day_start_equity", 0.0) or 0.0),
            "peak_equity": peak,
            "trades_today": int(self._state.get("trades_today", 0) or 0),
            "limits": {
                "max_risk_percent_per_trade":
                    self.limits.max_risk_percent_per_trade,
                "max_daily_loss_percent": self.limits.max_daily_loss_percent,
                "max_equity_drawdown_percent":
                    self.limits.max_equity_drawdown_percent,
                "max_gross_leverage": self.limits.max_gross_leverage,
                "max_daily_trades": self.limits.max_daily_trades,
                "max_loss_streak": self.limits.max_loss_streak,
                "min_rr": self.limits.min_rr,
            },
        }

    # ------------------------------------------------------------------ decision
    def evaluate(self, *, account, positions: Iterable, plan,
                 quote=None, atr: float = 0.0,
                 entry_price: float | None = None,
                 risk_amount: float | None = None,
                 open_notional_usd: float | None = None,
                 new_notional_usd: float | None = None,
                 signal_entry: float | None = None,
                 open_setup_ids: Iterable[str] | None = None,
                 now: float | None = None) -> GovernorDecision:
        stamp = self.clock() if now is None else float(now)
        checks: list[GovernorCheck] = []

        def add(name: str, passed: bool, detail: str) -> None:
            checks.append(GovernorCheck(name, bool(passed), str(detail)))

        equity = _num(_field(account, "equity"))
        balance = _num(_field(account, "balance"))
        self._roll_day(stamp, equity)
        old_peak = _num(self._state.get("peak_equity"))
        peak = max(old_peak, equity, balance)
        peak_changed = peak > old_peak + 1e-9
        if peak > 0:
            self._state["peak_equity"] = peak

        # 1. emergency / lockout
        emergency = bool(self._state.get("emergency"))
        add("emergency", not emergency,
            self._state.get("emergency_reason") or "clear")
        lockout = _num(self._state.get("lockout_until"))
        add("lockout", lockout <= stamp,
            "clear" if lockout <= stamp else
            time.strftime("locked until %Y-%m-%d %H:%M UTC",
                          time.gmtime(lockout)))

        # 2. account
        add("account_equity", equity > 0, f"equity={equity:.2f}")
        add("account_trading", bool(_field(account, "trade_allowed", True)),
            "broker permission")

        # 3. daily loss / drawdown
        day_start = _num(self._state.get("day_start_equity"), equity) or equity
        daily_pct = ((day_start - equity) / day_start * 100.0
                     if day_start > 0 else 0.0)
        daily_ok = daily_pct < self.limits.max_daily_loss_percent
        add("daily_loss", daily_ok,
            f"{daily_pct:.2f}% used of "
            f"{self.limits.max_daily_loss_percent:.2f}%")
        dd_pct = ((peak - equity) / peak * 100.0 if peak > 0 else 0.0)
        dd_ok = dd_pct < self.limits.max_equity_drawdown_percent
        add("drawdown", dd_ok,
            f"{dd_pct:.2f}% from peak of "
            f"{self.limits.max_equity_drawdown_percent:.2f}%")

        # 4. margin
        margin_level = _num(_field(account, "margin_level"))
        margin_ok = (margin_level <= 0 or margin_level >=
                     self.limits.min_margin_level)
        add("margin_level", margin_ok, f"{margin_level:.0f}%")

        # 5. spread
        symbol = str(_field(plan, "symbol", "") or "").upper()
        spread = _num(_field(quote, "spread_points"),
                      _num(_field(plan, "spread_points"), -1.0))
        limit = self.limits.max_spread_points_by_symbol.get(
            symbol, self.limits.max_spread_points)
        spread_ok = spread < 0 or spread <= limit
        add("spread", spread_ok, f"{spread:.0f} <= {limit:.0f} pts")

        # 6. entry slippage versus the proposal
        side = 1 if str(_field(plan, "action", "buy")).lower() == "buy" else -1
        entry = _num(entry_price)
        if entry <= 0:
            entry = _num(_field(quote, "ask" if side > 0 else "bid"))
        if entry <= 0:
            entry = _num(_field(plan, "entry_hint"))
        signal_entry = _num(signal_entry, entry)
        slip_atr = (abs(entry - signal_entry) / atr
                    if atr > 0 and signal_entry > 0 else 0.0)
        slip_ok = slip_atr <= self.limits.max_entry_slippage_atr
        add("entry_slippage", slip_ok,
            f"{slip_atr:.2f} ATR <= "
            f"{self.limits.max_entry_slippage_atr:.2f} ATR")

        # 7. position counts
        open_positions = list(positions or [])
        same = [p for p in open_positions
                if str(_field(p, "symbol", "")).upper() == symbol]
        add("max_positions", len(open_positions) < self.limits.max_positions,
            f"{len(open_positions)}/{self.limits.max_positions}")
        add("max_same_symbol", len(same) < self.limits.max_same_symbol,
            f"{len(same)}/{self.limits.max_same_symbol} on {symbol or '-'}")

        # 8. duplicate setup / minimum gap
        setup_id = str(_field(plan, "setup_id", "") or "")
        open_setups = {str(x) for x in (open_setup_ids or [])}
        add("duplicate_setup", not (setup_id and setup_id in open_setups),
            "new setup" if setup_id not in open_setups else
            f"setup {setup_id} already open")
        last = _num((self._state.get("last_entry") or {}).get(symbol))
        gap = stamp - last if last > 0 else float("inf")
        gap_ok = gap >= self.limits.min_entry_gap_seconds
        add("entry_gap", gap_ok,
            f"{gap:.0f}s >= {self.limits.min_entry_gap_seconds:.0f}s")

        # 9. exposure and per-position notional
        volume = _num(_field(plan, "volume"))
        if new_notional_usd is None:
            new_notional_usd = volume * max(entry, 0.0)
        if open_notional_usd is None:
            open_notional_usd = sum(
                _num(_field(p, "volume")) * _num(
                    _field(p, "price_open", _field(p, "price_current", 0.0)))
                for p in open_positions)
        new_notional = max(0.0, _num(new_notional_usd))
        gross = max(0.0, _num(open_notional_usd))
        gross_lev = (gross + new_notional) / equity if equity > 0 else 0.0
        gross_ok = gross_lev <= self.limits.max_gross_leverage + 1e-9
        add("gross_exposure", gross_ok,
            f"{gross_lev:.2f}x <= {self.limits.max_gross_leverage:.2f}x")
        pos_lev = new_notional / equity if equity > 0 else 0.0
        pos_ok = pos_lev <= self.limits.max_notional_leverage_per_position + 1e-9
        add("position_notional", pos_ok,
            f"{pos_lev:.2f}x <= "
            f"{self.limits.max_notional_leverage_per_position:.2f}x")

        # 10. per-trade risk, stop distance and R:R
        stop = _num(_field(plan, "sl"))
        target = _num(_field(plan, "tp"))
        stop_distance = abs(entry - stop) if entry > 0 and stop > 0 else 0.0
        risk_known = risk_amount is not None and _num(risk_amount) > 0
        if risk_amount is None:
            risk_amount = 0.0
        risk_pct = (float(risk_amount) / equity * 100.0
                    if equity > 0 else 0.0)
        risk_ok = risk_known and risk_pct <= self.limits.max_risk_percent_per_trade + 1e-9
        add("per_trade_risk", risk_ok,
            (f"{risk_pct:.3f}% <= "
             f"{self.limits.max_risk_percent_per_trade:.3f}%")
            if risk_known else "unknown risk amount")
        if atr > 0 and stop_distance > 0:
            stop_atr = stop_distance / atr
            stop_ok = (stop_atr >= self.limits.min_stop_atr and
                       stop_atr <= self.limits.max_stop_atr)
            add("stop_distance", stop_ok,
                f"{stop_atr:.2f} ATR in "
                f"[{self.limits.min_stop_atr:.2f}, "
                f"{self.limits.max_stop_atr:.2f}]")
        else:
            add("stop_distance", False, "ATR or stop unavailable")
        reward = abs(target - entry) if target > 0 and entry > 0 else 0.0
        rr = reward / stop_distance if stop_distance > 0 else 0.0
        rr_ok = rr + 1e-9 >= self.limits.min_rr
        add("rr", rr_ok, f"{rr:.2f} >= {self.limits.min_rr:.2f}")

        # 11. loss streak / daily trade count
        streak = int(self._state.get("loss_streak", 0) or 0)
        add("loss_streak", streak < self.limits.max_loss_streak,
            f"{streak}/{self.limits.max_loss_streak}")
        trades_today = int(self._state.get("trades_today", 0) or 0)
        add("daily_trades", trades_today < self.limits.max_daily_trades,
            f"{trades_today}/{self.limits.max_daily_trades}")

        # ---- scale and verdict
        # exposure and risk can be reduced to fit the limit; every other
        # failed check is a hard veto.
        scale = 1.0
        reasons: list[str] = []
        scalable = {"gross_exposure", "position_notional"}
        if risk_known:
            scalable.add("per_trade_risk")
        hard_failures = [c for c in checks
                         if not c.passed and c.name not in scalable]
        if not gross_ok and new_notional > 0 and equity > 0:
            room = max(0.0, self.limits.max_gross_leverage * equity - gross)
            scale = min(scale, room / new_notional)
        if not risk_ok and risk_amount and equity > 0:
            cap = self.limits.max_risk_percent_per_trade / 100.0 * equity
            scale = min(scale, cap / float(risk_amount))
        if not pos_ok and new_notional > 0 and equity > 0:
            cap = self.limits.max_notional_leverage_per_position * equity
            scale = min(scale, cap / new_notional)
        if (self.limits.soft_loss_streak > 0 and
                streak >= self.limits.soft_loss_streak and
                streak < self.limits.max_loss_streak):
            scale = min(scale, self.limits.soft_loss_scale)

        if hard_failures:
            reasons = [f"{c.name}: {c.detail}" for c in hard_failures]
            approved = False
            scale = 0.0
        else:
            approved = True
            if scale < self.limits.min_scale:
                approved = False
                scale = 0.0
                reasons = ["scaled below the minimum trade size"]
            elif scale < 1.0 - 1e-9:
                reasons = [f"size scaled to {scale:.2f} by risk limits"]

        # daily loss / drawdown / lockout are sticky: persist the lockout
        if not daily_ok:
            # next UTC midnight
            self._state["lockout_until"] = (stamp // 86400 + 1) * 86400.0
        if not dd_ok:
            self._state["lockout_until"] = stamp + 24 * 3600.0
        if peak_changed or not daily_ok or not dd_ok or (lockout > stamp) \
                or emergency:
            self._persist()

        return GovernorDecision(
            approved=approved,
            scale=round(max(0.0, min(1.0, scale)), 6),
            reasons=tuple(reasons),
            checks=tuple(checks),
            lockout_until=float(self._state.get("lockout_until", 0.0) or 0.0),
        )


__all__ = [
    "GovernorCheck",
    "GovernorDecision",
    "GovernorLimits",
    "RiskGovernor",
    "limits_from_config",
    "resolve_state_path",
]
