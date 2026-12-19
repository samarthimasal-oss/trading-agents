"""Read-only access to the runner's journal (``agents.sqlite``).

The dashboard must never write this database.  Every query opens a short-lived
read-only connection so a missing or not-yet-created journal reads as empty
instead of creating a file or blocking the runner.  An existing file that
cannot be read as a SQLite journal (corrupt bytes, unreadable permissions or
no schema) is reported as unreadable with a reason instead of passing for an
empty journal.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

_MISSING = "the runner journal does not exist yet"
_NO_SCHEMA = "the runner journal has no schema yet"


class JournalReadError(RuntimeError):
    """Raised when a journal read fails for a reason other than absence."""


def _unreadable(exc: BaseException) -> str:
    return f"the runner journal is not readable: {exc}"


class JournalAdapter:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    # ------------------------------------------------------------------ plumbing
    def _open(self) -> sqlite3.Connection:
        uri = "file:" + quote(self.path.resolve().as_posix()) + "?mode=ro"
        db = sqlite3.connect(uri, uri=True, timeout=1.5)
        db.row_factory = sqlite3.Row
        return db

    def unavailable_reason(self) -> str | None:
        """Why the journal cannot be read, or ``None`` when it is readable."""
        if not self.path.exists():
            return _MISSING
        try:
            db = self._open()
        except (sqlite3.Error, OSError) as exc:
            return _unreadable(exc)
        try:
            found = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' LIMIT 1").fetchone()
        except (sqlite3.Error, OSError) as exc:
            return _unreadable(exc)
        finally:
            db.close()
        if found is None:
            return _NO_SCHEMA
        return None

    @property
    def available(self) -> bool:
        return self.unavailable_reason() is None

    def _read(self, sql: str, params: tuple = ()) -> tuple[list[dict], str | None]:
        """Run one query, returning ``(rows, unreadable_reason)``.

        A missing journal reads as empty, and an old journal without an
        additive table also reads as empty.  Any other SQLite failure is
        returned so callers can report the journal as unreadable rather than
        silently empty.
        """
        if not self.path.exists():
            return [], None
        try:
            db = self._open()
        except (sqlite3.Error, OSError) as exc:
            return [], _unreadable(exc)
        try:
            rows = db.execute(sql, params).fetchall()
            return [dict(row) for row in rows], None
        except sqlite3.Error as exc:
            if "no such table" in str(exc).lower():
                return [], None
            return [], _unreadable(exc)
        finally:
            db.close()

    def _checked(self, queries: list[tuple[str, tuple]]) -> tuple[list[list[dict]], str | None]:
        """Run queries until the first read failure, then stop touching the file."""
        reason = self.unavailable_reason()
        results: list[list[dict]] = []
        for sql, params in queries:
            if reason is not None:
                results.append([])
                continue
            rows, error = self._read(sql, params)
            results.append(rows)
            if error is not None:
                reason = error
        return results, reason

    def _query(self, sql: str, params: tuple = ()) -> list[dict]:
        rows, _error = self._read(sql, params)
        return rows

    # ---------------------------------------------------------------- decisions
    def decisions(self, limit: int = 100, symbol: str | None = None,
                  since: float | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        clauses: list[str] = []
        params: list[Any] = []
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        if since is not None:
            clauses.append("ts >= ?")
            params.append(float(since))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        return self._query(
            f"SELECT * FROM decisions {where} ORDER BY ts DESC LIMIT ?",
            tuple(params))

    def events(self, limit: int = 100, kind: str | None = None,
               symbol: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        clauses: list[str] = []
        params: list[Any] = []
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        return self._query(
            f"SELECT * FROM events {where} ORDER BY ts DESC LIMIT ?",
            tuple(params))

    def equity(self, limit: int = 500) -> list[dict]:
        limit = max(1, min(int(limit), 5000))
        return self._query(
            "SELECT * FROM (SELECT * FROM equity_log ORDER BY ts DESC LIMIT ?) "
            "ORDER BY ts ASC", (limit,))

    # ------------------------------------------------------------ trade journal
    def trades(self, limit: int = 100, status: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        params: list[Any] = []
        where = ""
        if status:
            where = "WHERE status = ?"
            params.append(str(status))
        params.append(limit)
        return self._query(
            f"SELECT * FROM trades {where} "
            "ORDER BY COALESCE(exit_ts, entry_ts) DESC, id DESC LIMIT ?",
            tuple(params))

    def open_trades(self) -> list[dict]:
        return self._query(
            "SELECT * FROM trades WHERE status='open' ORDER BY entry_ts")

    def trade_stats(self) -> dict:
        rows, reason = self._checked([(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(CASE WHEN status='closed' THEN 1 ELSE 0 END),0) AS closed, "
            "COALESCE(SUM(CASE WHEN status='open' THEN 1 ELSE 0 END),0) AS open, "
            "COALESCE(SUM(CASE WHEN status='closed' AND net_pnl > 0 THEN 1 ELSE 0 END),0) AS wins, "
            "COALESCE(SUM(CASE WHEN status='closed' AND net_pnl < 0 THEN 1 ELSE 0 END),0) AS losses, "
            "AVG(CASE WHEN status='closed' THEN r_multiple END) AS expectancy_r, "
            "COALESCE(SUM(CASE WHEN status='closed' THEN net_pnl ELSE 0 END),0) AS net_pnl "
            "FROM trades", ())])
        row = rows[0][0] if rows and rows[0] else {}
        closed = int(row.get("closed") or 0)
        wins = int(row.get("wins") or 0)
        avg_r = row.get("expectancy_r")
        payload = {
            "available": reason is None,
            "total": int(row.get("total") or 0),
            "open": int(row.get("open") or 0),
            "closed": closed,
            "wins": wins,
            "losses": int(row.get("losses") or 0),
            # No closed trades means the rates are unknown, not zero.
            "win_rate": round(100.0 * wins / closed, 2) if closed else None,
            "expectancy_r": (round(float(avg_r), 4)
                             if avg_r is not None else None),
            "net_pnl": (round(float(row.get("net_pnl") or 0.0), 2)
                        if closed else None),
        }
        if reason is not None:
            payload["reason"] = reason
        return payload

    def guardian(self) -> dict:
        rows, reason = self._checked([(
            "SELECT day, day_start_equity, halted_day, halt_reason, halted_at, "
            "updated FROM guardian_state WHERE id=1 LIMIT 1", ())])
        result = rows[0] if rows else []
        if not result:
            return {
                "available": False,
                "reason": reason or "guardian state has not been written yet",
                "day": None,
                "day_start_equity": None,
                "halted_day": None,
                "halt_reason": "",
                "halted_at": None,
                "updated": None,
            }
        row = dict(result[0])
        row["available"] = True
        return row

    def fills(self, limit: int = 100, symbol: str | None = None) -> list[dict]:
        """Recent broker-bound order requests from the additive ``fills`` table."""
        limit = max(1, min(int(limit), 1000))
        params: list[Any] = []
        where = ""
        if symbol:
            where = "WHERE symbol = ?"
            params.append(symbol.upper())
        params.append(limit)
        return self._query(
            f"SELECT * FROM fills {where} ORDER BY ts DESC, rowid DESC LIMIT ?",
            tuple(params))

    def stats(self) -> dict:
        (decisions, events, equity, fills, slip_rows), reason = self._checked([
            ("SELECT COUNT(*) AS n, COALESCE(SUM(executed),0) AS e "
             "FROM decisions", ()),
            ("SELECT COUNT(*) AS n FROM events WHERE kind='ORDER_FILLED'", ()),
            ("SELECT COUNT(*) AS n FROM equity_log", ()),
            ("SELECT COUNT(*) AS n, "
             "SUM(CASE WHEN status='filled' THEN 1 ELSE 0 END) AS f, "
             "AVG(CASE WHEN status='filled' THEN ABS(slippage_points) END) AS slip, "
             "AVG(latency_ms) AS lat "
             "FROM fills", ()),
            # p90 over the last 1000 fills keeps the dashboard query bounded
            ("SELECT slippage_points FROM fills WHERE status='filled' "
             "AND slippage_points IS NOT NULL ORDER BY ts DESC LIMIT 1000", ()),
        ])
        slips = sorted(abs(float(r["slippage_points"] or 0.0)) for r in slip_rows)
        p90 = (slips[int(round(0.9 * (len(slips) - 1)))]
               if slips else None)
        fill = fills[0] if fills else {}
        payload = {
            "available": reason is None,
            "decisions": int(decisions[0]["n"]) if decisions else 0,
            "executed": int(decisions[0]["e"]) if decisions else 0,
            "filled_orders": int(events[0]["n"]) if events else 0,
            "equity_points": int(equity[0]["n"]) if equity else 0,
            "fill_requests": int(fill.get("n") or 0),
            "filled_fills": int(fill.get("f") or 0),
            "avg_slippage_points": round(float(fill["slip"]), 2)
            if fill.get("slip") is not None else None,
            "p90_slippage_points": round(p90, 2) if p90 is not None else None,
            "avg_latency_ms": round(float(fill["lat"]), 1)
            if fill.get("lat") is not None else None,
        }
        if reason is not None:
            payload["reason"] = reason
        return payload

    # -------------------------------------------------------------- funnel data
    @staticmethod
    def _funnel_where(since: float | None, symbol: str | None) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if since is not None:
            clauses.append("ts >= ?")
            params.append(float(since))
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        return (f"WHERE {' AND '.join(clauses)}" if clauses else "", params)

    def evaluations(self, limit: int = 200, since: float | None = None,
                    symbol: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 2000))
        where, params = self._funnel_where(since, symbol)
        params.append(limit)
        return self._query(
            f"SELECT * FROM evaluations {where} ORDER BY ts DESC, rowid DESC "
            f"LIMIT ?", tuple(params))

    def event_counts(self, since: float | None = None) -> dict:
        clauses, params = [], []
        if since is not None:
            clauses.append("ts >= ?")
            params.append(float(since))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows, error = self._read(
            f"SELECT kind, COUNT(*) AS n FROM events {where} GROUP BY kind",
            tuple(params))
        if error is not None:
            raise JournalReadError(error)
        return {str(row["kind"]): int(row["n"]) for row in rows}

    def funnel(self, since: float | None = None,
               symbol: str | None = None) -> dict:
        """Aggregate stage rows and rejection reasons (read-only)."""
        where, params = self._funnel_where(since, symbol)
        (rows, reasons, by_symbol, latest), reason = self._checked([
            (f"SELECT stage, outcome, COUNT(*) AS n FROM evaluations {where} "
             f"GROUP BY stage, outcome", tuple(params)),
            (f"SELECT stage, reason, COUNT(*) AS n FROM evaluations {where} "
             f"{'AND' if where else 'WHERE'} outcome IN ('reject','veto','loss') "
             f"AND reason <> '' GROUP BY stage, reason ORDER BY n DESC LIMIT 24",
             tuple(params)),
            (f"SELECT symbol, stage, outcome, COUNT(*) AS n FROM evaluations "
             f"{where} GROUP BY symbol, stage, outcome", tuple(params)),
            (f"SELECT MAX(ts) AS latest, COUNT(*) AS n FROM evaluations {where}",
             tuple(params)),
        ])
        payload = {
            "available": reason is None,
            "rows": [{"stage": row["stage"], "outcome": row["outcome"],
                      "count": int(row["n"])} for row in rows],
            "reasons": [{"stage": row["stage"], "reason": row["reason"],
                         "count": int(row["n"])} for row in reasons],
            "by_symbol": [{"symbol": row["symbol"], "stage": row["stage"],
                           "outcome": row["outcome"], "count": int(row["n"])}
                          for row in by_symbol],
            "latest_ts": (float(latest[0]["latest"])
                          if latest and latest[0]["latest"] is not None else None),
            "evaluations": int(latest[0]["n"]) if latest else 0,
        }
        if reason is not None:
            payload["reason"] = reason
        return payload

    def close(self) -> None:
        """No persistent connection is held; kept for the shared lifecycle."""
        return None


def journal_availability(journal: Any) -> tuple[bool, str | None]:
    """Return ``(available, reason)`` for a journal adapter or test double."""
    probe = getattr(journal, "unavailable_reason", None)
    if callable(probe):
        try:
            reason = probe()
        except Exception as exc:                        # noqa: BLE001
            return False, _unreadable(exc)
        return reason is None, reason
    available = getattr(journal, "available", True)
    try:
        ok = bool(available() if callable(available) else available)
    except Exception as exc:                            # noqa: BLE001
        return False, f"the runner journal status could not be read: {exc}"
    return ok, None if ok else "the runner journal is not readable"


__all__ = ["JournalAdapter", "JournalReadError", "journal_availability"]
