"""Trade-level journal built on top of the SQLite state store.

The executor journals *orders* (``fills``).  This module journals *trades*:
one row per broker position, from the confirmed entry to the recovered exit.
It is intentionally tolerant: a journal failure must never stop the trading
loop, and unavailable facts are left empty instead of being guessed.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Any, Iterable

from core.state_store import StateStore

log = logging.getLogger("journal")

# MT5 position type constants are stable; avoid importing MetaTrader5 here so
# the journal remains usable in research/tests without a terminal.
_POSITION_BUY = 0


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _side_of(position: Any) -> str:
    raw = _field(position, "side", None)
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower()
    if int(_field(position, "type", _POSITION_BUY) or 0) == _POSITION_BUY:
        return "buy"
    return "sell"


class TradeJournal:
    """Record entry, excursions, exit and attribution for every bot trade."""

    def __init__(self, store: StateStore):
        self.store = store
        self._extremes: dict[int, tuple[float, float]] = {}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _direction(side: str) -> int:
        return 1 if str(side).lower() == "buy" else -1

    @staticmethod
    def _r_multiple(entry: float, exit_price: float, sl: float,
                    side: str) -> float | None:
        if float(entry) <= 0 or float(sl) <= 0:
            return None
        risk = abs(float(entry) - float(sl))
        if risk <= 0 or not math.isfinite(risk):
            return None
        return round((float(exit_price) - float(entry))
                     * TradeJournal._direction(side) / risk, 4)

    # ------------------------------------------------------------------ writes
    def record_entry(self, plan, position, *, spread_points: float = 0.0,
                     point: float = 0.0, now: float | None = None) -> int | None:
        """Journal a confirmed fill.  Returns the trade row id, if written."""
        try:
            pid = int(_field(position, "ticket", 0) or 0)
            side = _side_of(position)
            entry = _float(_field(position, "price_open",
                                  getattr(plan, "entry_hint", 0.0)))
            volume = _float(_field(position, "volume",
                                   getattr(plan, "volume", 0.0)))
            sl = _float(_field(position, "sl", getattr(plan, "sl", 0.0)))
            tp = _float(_field(position, "tp", getattr(plan, "tp", 0.0)))
            if entry <= 0 or volume <= 0:
                return None
            risk = abs(entry - sl)
            reward = abs(tp - entry)
            planned_rr = (_float(getattr(plan, "planned_rr", 0.0))
                          or (reward / risk if risk > 0 else 0.0))
            slippage = 0.0
            hint = _float(getattr(plan, "entry_hint", 0.0))
            if point > 0 and hint > 0 and entry > 0:
                slippage = ((entry - hint)
                            * self._direction(side) / float(point))
            row_id = self.store.open_trade(
                position_id=pid,
                symbol=str(_field(position, "symbol",
                                  getattr(plan, "symbol", "")) or ""),
                side=side, volume=volume, entry_price=entry,
                entry_ts=now if now is not None else
                _float(_field(position, "time", 0.0)) or time.time(),
                strategy=str(getattr(plan, "strategy", "") or "legacy"),
                setup_id=str(getattr(plan, "setup_id", "") or ""),
                sl=sl, tp=tp, planned_rr=planned_rr,
                regime=str(getattr(plan, "regime", "") or ""),
                session=str(getattr(plan, "session", "") or ""),
                reasons=str(getattr(plan, "reason", "") or ""),
                ai_confidence=getattr(plan, "ai_confidence", None),
                ai_verdict=str(getattr(plan, "ai_verdict", "") or ""),
                ai_reason=str(getattr(plan, "ai_reason", "") or ""),
                spread_at_entry=float(spread_points or 0.0),
                slippage_points=round(slippage, 3),
                detail=plan.summary() if hasattr(plan, "summary") else "")
            self._extremes[pid] = (0.0, 0.0)
            return row_id
        except Exception:                            # noqa: BLE001
            log.warning("trade journal entry failed", exc_info=True)
            return None

    def observe(self, position, price: float) -> None:
        """Update MFE/MAE in R for an open position from the current price."""
        try:
            pid = int(_field(position, "ticket", 0) or 0)
            if pid <= 0 or price <= 0:
                return
            row = self._open_row(pid)
            if not row:
                return
            entry = _float(row.get("entry_price"))
            sl = _float(row.get("sl"))
            if entry <= 0 or sl <= 0:
                return
            risk = abs(entry - sl)
            if risk <= 0:
                return
            move_r = (float(price) - entry) * self._direction(
                str(row.get("side") or "buy")) / risk
            mfe = max(0.0, move_r)
            mae = min(0.0, move_r)
            last_mfe, last_mae = self._extremes.get(pid, (0.0, 0.0))
            if mfe <= last_mfe + 0.02 and mae >= last_mae - 0.02:
                return
            written_mfe = max(last_mfe, mfe)
            written_mae = min(last_mae, mae)
            self.store.update_trade_extremes(pid, mfe_r=written_mfe,
                                             mae_r=written_mae)
            self._extremes[pid] = (written_mfe, written_mae)
        except Exception:                            # noqa: BLE001
            log.warning("trade journal observe failed", exc_info=True)

    def note_exit_reason(self, position_id: int, reason: str) -> None:
        try:
            self.store.note_trade_exit(int(position_id or 0), str(reason))
        except Exception:                            # noqa: BLE001
            log.warning("trade journal exit note failed", exc_info=True)

    def close(self, position_id: int, *, exit_price: float,
              exit_reason: str = "", net_pnl: float | None = None,
              exit_ts: float | None = None) -> bool:
        """Close a journal row directly when the exit price is already known."""
        try:
            row = self._open_row(int(position_id or 0))
            if not row:
                return False
            r = self._r_multiple(_float(row.get("entry_price")), exit_price,
                                 _float(row.get("sl")),
                                 str(row.get("side") or "buy"))
            return self.store.close_trade(
                int(position_id), exit_ts=exit_ts or time.time(),
                exit_price=float(exit_price),
                exit_reason=exit_reason or str(row.get("exit_reason") or ""),
                net_pnl=net_pnl, r_multiple=r)
        except Exception:                            # noqa: BLE001
            log.warning("trade journal close failed", exc_info=True)
            return False

    def sync(self, open_positions: Iterable, history_rows: Iterable | None = None
             ) -> dict:
        """Close rows whose broker position disappeared.

        ``history_rows`` is the list returned by ``MT5Client.history_positions``
        (or an equivalent list of dicts).  When omitted, missing rows are left
        open and ``unresolved`` is reported; the next poll can retry.
        """
        result = {"open": 0, "closed": 0, "unresolved": 0, "closed_rows": []}
        try:
            open_ids = {int(_field(p, "ticket", 0) or 0)
                        for p in open_positions}
            rows = self.store.open_trades()
            result["open"] = len(rows)
            missing = [r for r in rows
                       if int(r.get("position_id") or 0) > 0
                       and int(r["position_id"]) not in open_ids]
            if not missing:
                return result
            history = {int(r.get("position_id") or 0): r
                       for r in (history_rows or [])}
            for row in missing:
                pid = int(row.get("position_id") or 0)
                hist = history.get(pid)
                if not hist or not hist.get("exit_price"):
                    result["unresolved"] += 1
                    continue
                exit_price = _float(hist.get("exit_price"))
                net = hist.get("net")
                r = self._r_multiple(_float(row.get("entry_price")), exit_price,
                                     _float(row.get("sl")),
                                     str(row.get("side") or "buy"))
                reason = str(row.get("exit_reason") or "")
                if not reason:
                    reason = self._infer_exit_reason(row, hist)
                self.store.close_trade(
                    pid, exit_ts=_float(hist.get("close_time"), time.time()),
                    exit_price=exit_price,
                    exit_reason=reason,
                    net_pnl=net if net is not None else None,
                    r_multiple=r)
                self._extremes.pop(pid, None)
                result["closed"] += 1
                result["closed_rows"].append({
                    "position_id": pid, "net_pnl": net,
                    "r_multiple": r, "exit_reason": reason})
            return result
        except Exception:                            # noqa: BLE001
            log.warning("trade journal sync failed", exc_info=True)
            return result

    # ------------------------------------------------------------------ reads
    def stats(self) -> dict:
        try:
            return self.store.trade_stats()
        except Exception:                            # noqa: BLE001
            log.warning("trade journal stats failed", exc_info=True)
            return {}

    def trades(self, limit: int = 200, status: str | None = None) -> list[dict]:
        try:
            return self.store.trade_history(limit=limit, status=status)
        except Exception:                            # noqa: BLE001
            log.warning("trade journal read failed", exc_info=True)
            return []

    def open_trades(self) -> list[dict]:
        try:
            return self.store.open_trades()
        except Exception:                            # noqa: BLE001
            log.warning("trade journal open read failed", exc_info=True)
            return []

    # ------------------------------------------------------------------ internal
    def _open_row(self, position_id: int) -> dict | None:
        return next((row for row in self.store.open_trades()
                     if int(row.get("position_id") or 0) == int(position_id)),
                    None)

    @staticmethod
    def _infer_exit_reason(row: dict, hist: dict) -> str:
        """Best-effort label when the broker did not tell us why it closed."""
        sl = _float(row.get("sl"))
        tp = _float(row.get("tp"))
        price = _float(hist.get("exit_price"))
        side = str(row.get("side") or "")
        if sl > 0 and abs(price - sl) <= max(abs(sl) * 1e-6, 1e-9):
            return "stop"
        if tp > 0 and abs(price - tp) <= max(abs(tp) * 1e-6, 1e-9):
            return "target"
        return "broker/unknown"


__all__ = ["TradeJournal"]
