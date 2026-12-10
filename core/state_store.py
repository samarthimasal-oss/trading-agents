"""SQLite journal for decisions/orders plus a rotating text log."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sqlite3
import time

_KEEP = object()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
  ts REAL, symbol TEXT, action TEXT, direction INTEGER, volume REAL,
  sl REAL, tp REAL, strength REAL, confidence REAL,
  llm_action TEXT, llm_comment TEXT, reason TEXT, executed INTEGER
);
CREATE TABLE IF NOT EXISTS events (
  ts REAL, kind TEXT, symbol TEXT, detail TEXT, retcode INTEGER, price REAL, volume REAL
);
CREATE TABLE IF NOT EXISTS evaluations (
  ts REAL, bar_time REAL, symbol TEXT, stage TEXT, outcome TEXT,
  reason TEXT, direction INTEGER, confidence REAL, detail TEXT
);
CREATE TABLE IF NOT EXISTS fills (
  ts REAL, symbol TEXT, side TEXT, volume REAL,
  requested_price REAL, filled_price REAL, spread_points REAL,
  slippage_points REAL, latency_ms REAL, retcode INTEGER,
  check_retcode INTEGER, order_id INTEGER, deal_id INTEGER,
  position_id INTEGER, status TEXT, magic INTEGER, comment TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS equity_log (
  ts REAL, equity REAL, balance REAL, margin REAL, floating REAL, login INTEGER
);
CREATE TABLE IF NOT EXISTS guardian_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  day TEXT,
  day_start_equity REAL,
  halted_day TEXT,
  halt_reason TEXT,
  halted_at REAL,
  updated REAL,
  login INTEGER
);
CREATE INDEX IF NOT EXISTS idx_decisions_ts ON decisions(ts);
CREATE INDEX IF NOT EXISTS idx_evaluations_ts ON evaluations(ts);
CREATE INDEX IF NOT EXISTS idx_evaluations_stage ON evaluations(stage, ts);
CREATE INDEX IF NOT EXISTS idx_fills_ts ON fills(ts);
CREATE UNIQUE INDEX IF NOT EXISTS idx_evaluations_bar
  ON evaluations(bar_time, symbol, stage);
"""


class StateStore:
    def __init__(self, db_file: str, log_file: str = None):
        os.makedirs(os.path.dirname(db_file) or ".", exist_ok=True)
        self.db = sqlite3.connect(db_file)
        self.db.executescript(_SCHEMA)
        self._migrate()
        self.db.commit()
        self.log_file = log_file
        if log_file:
            os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)

    def _migrate(self) -> None:
        """Add columns introduced after the first journal was created."""
        for table, column, decl in (
            ("equity_log", "login", "INTEGER"),
            ("guardian_state", "login", "INTEGER"),
        ):
            cols = {row[1] for row in self.db.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")

    # ---------------------------------------------------------------- logging
    def attach_file_log(self, root_logger: logging.Logger, level=logging.INFO):
        if not self.log_file:
            return
        handler = logging.FileHandler(self.log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        root_logger.addHandler(handler)
        root_logger.setLevel(level)

    # ---------------------------------------------------------------- writes
    def decision(self, *, symbol: str, action: str, direction: int, volume: float,
                 sl: float, tp: float, strength: float, confidence: float,
                 reason: str, executed: bool):
        # llm_action / llm_comment are legacy columns kept for old databases.
        self.db.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,'','',?,?)",
            (time.time(), symbol, action, direction, volume, sl, tp, strength,
             confidence, reason, 1 if executed else 0),
        )
        self.db.commit()

    def event(self, *, kind: str, symbol: str = "", detail: str = "",
              retcode: int = 0, price: float = 0.0, volume: float = 0.0):
        self.db.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
            (time.time(), kind, symbol, detail, int(retcode), price, volume),
        )
        self.db.commit()

    def fill(self, *, symbol: str, side: str, volume: float,
             requested_price: float = 0.0, filled_price: float = 0.0,
             spread_points: float = 0.0, slippage_points: float = 0.0,
             latency_ms: float = 0.0, retcode: int = 0,
             check_retcode: int = 0, order_id: int = 0, deal_id: int = 0,
             position_id: int = 0, status: str = "", magic: int = 0,
             comment: str = "", detail: str = "") -> None:
        """Persist the execution facts a backtest cannot observe.

        One row per broker-bound request (filled, rejected or error), so
        slippage, spread, latency and ``order_check`` outcomes can be compared
        with the replay assumptions instead of inferred from events.
        """
        self.db.execute(
            "INSERT INTO fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), symbol, side, float(volume or 0.0),
             float(requested_price or 0.0), float(filled_price or 0.0),
             float(spread_points or 0.0), float(slippage_points or 0.0),
             float(latency_ms or 0.0), int(retcode or 0),
             int(check_retcode or 0), int(order_id or 0), int(deal_id or 0),
             int(position_id or 0), str(status or ""), int(magic or 0),
             str(comment or "")[:64], str(detail or "")[:500]),
        )
        self.db.commit()

    def evaluation(self, *, stage: str, outcome: str, symbol: str = "",
                   reason: str = "", direction: int = 0, confidence: float = 0.0,
                   bar_time: float = 0.0, detail: str = ""):
        """Record one funnel stage transition for a symbol/bar.

        Exactly one row per stage per closed bar lets the dashboard count how
        many candidates reached each gate and why the rest stopped, without
        inferring anything from price data.
        """
        self.db.execute(
            "INSERT OR REPLACE INTO evaluations "
            "(ts, bar_time, symbol, stage, outcome, reason, direction, "
            " confidence, detail) VALUES (?,?,?,?,?,?,?,?,?)",
            (time.time(), float(bar_time or 0.0), symbol, str(stage),
             str(outcome), str(reason or "")[:500], int(direction or 0),
             float(confidence or 0.0), str(detail or "")[:2000]),
        )
        self.db.commit()

    def equity(self, equity: float, balance: float, margin: float,
               floating: float, login: int | None = None):
        self.db.execute(
            "INSERT INTO equity_log "
            "(ts, equity, balance, margin, floating, login) VALUES (?,?,?,?,?,?)",
            (time.time(), equity, balance, margin, floating, login),
        )
        self.db.commit()

    # ---------------------------------------------------------------- reads
    def fills(self, limit: int = 200) -> list[dict]:
        cur = self.db.execute(
            "SELECT * FROM fills ORDER BY ts DESC LIMIT ?",
            (max(1, min(int(limit), 5000)),))
        cur.row_factory = sqlite3.Row
        return [dict(row) for row in cur.fetchall()]

    def fill_stats(self) -> dict:
        cur = self.db.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN status='filled' THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END), "
            "AVG(CASE WHEN status='filled' THEN ABS(slippage_points) END), "
            "AVG(latency_ms) FROM fills")
        total, filled, rejected, avg_slip, avg_lat = cur.fetchone() or (0, 0, 0, None, None)
        slips = [abs(float(r[0])) for r in self.db.execute(
            "SELECT slippage_points FROM fills WHERE status='filled' "
            "AND slippage_points IS NOT NULL ORDER BY ABS(slippage_points)").fetchall()]
        p90 = slips[min(len(slips) - 1, int(round(0.9 * (len(slips) - 1))))] if slips else None
        return {"requests": total or 0, "filled": filled or 0,
                "rejected": rejected or 0,
                "avg_slippage_points": round(avg_slip, 2) if avg_slip is not None else None,
                "p90_slippage_points": round(p90, 2) if p90 is not None else None,
                "avg_latency_ms": round(avg_lat, 1) if avg_lat is not None else None}

    def recent_decisions(self, limit: int = 20) -> list[sqlite3.Row]:
        cur = self.db.execute(
            "SELECT * FROM decisions ORDER BY ts DESC LIMIT ?", (limit,))
        cur.row_factory = sqlite3.Row
        return cur.fetchall()

    def stats(self) -> dict:
        cur = self.db.execute("SELECT COUNT(*), SUM(executed) FROM decisions")
        total, executed = cur.fetchone() or (0, 0)
        cur = self.db.execute(
            "SELECT COUNT(*) FROM events WHERE kind='ORDER_FILLED'")
        filled = cur.fetchone()[0]
        out = {"decisions": total or 0, "executed": executed or 0,
               "filled_orders": filled or 0}
        try:
            fs = self.fill_stats()
            out.update({"fill_requests": fs["requests"],
                        "avg_slippage_points": fs["avg_slippage_points"],
                        "p90_slippage_points": fs["p90_slippage_points"],
                        "avg_latency_ms": fs["avg_latency_ms"]})
        except Exception:                            # noqa: BLE001
            pass
        return out

    def peak_equity(self, login: int | None = None) -> float:
        """Historical equity peak, optionally scoped to one account login.

        The login filter matters when a demo journal is reused for a funded
        account: mixing the two peaks would make the drawdown guard compare
        the funded equity against demo history.
        """
        if login is None:
            cur = self.db.execute("SELECT MAX(equity) FROM equity_log")
        else:
            cur = self.db.execute(
                "SELECT MAX(equity) FROM equity_log WHERE login=?", (int(login),))
        val = cur.fetchone()[0]
        return float(val) if val else 0.0

    def has_event(self, kind: str, detail_contains: str = "") -> bool:
        """True when an event of this kind (optionally matching detail) exists."""
        cur = self.db.execute(
            "SELECT 1 FROM events WHERE kind=? AND detail LIKE ? LIMIT 1",
            (kind, f"%{detail_contains}%"),
        )
        return cur.fetchone() is not None

    def evaluations(self, limit: int = 200, since: float | None = None,
                    symbol: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list = []
        if since is not None:
            clauses.append("ts >= ?")
            params.append(float(since))
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 5000)))
        cur = self.db.execute(
            f"SELECT * FROM evaluations {where} ORDER BY ts DESC, rowid DESC LIMIT ?",
            tuple(params))
        cur.row_factory = sqlite3.Row
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------ guardian
    def guardian_state(self) -> dict | None:
        """Return the persisted guardian snapshot, or None on a fresh DB."""
        cur = self.db.execute(
            "SELECT day, day_start_equity, halted_day, halt_reason, halted_at, "
            "updated, login FROM guardian_state WHERE id=1")
        row = cur.fetchone()
        if not row:
            return None
        return {
            "day": row[0],
            "day_start_equity": float(row[1]) if row[1] is not None else None,
            "halted_day": row[2],
            "halt_reason": row[3] or "",
            "halted_at": float(row[4]) if row[4] is not None else None,
            "updated": float(row[5]) if row[5] is not None else None,
            "login": int(row[6]) if row[6] is not None else None,
        }

    def save_guardian_state(self, *, day: str, day_start_equity: float | None,
                            halted_day: str | None, halt_reason: str = "",
                            halted_at: float | None = None,
                            login: int | None | object = _KEEP) -> None:
        """Atomically upsert the singleton guardian row.

        ``login`` is omitted by callers that only want to reset the guard
        (the dashboard/API); in that case the existing account binding is
        preserved instead of being wiped.
        """
        if login is _KEEP:
            current = self.guardian_state()
            login = current.get("login") if current else None
        self.db.execute(
            "INSERT INTO guardian_state "
            "(id, day, day_start_equity, halted_day, halt_reason, halted_at, "
            "updated, login) "
            "VALUES (1, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "day=excluded.day, day_start_equity=excluded.day_start_equity, "
            "halted_day=excluded.halted_day, halt_reason=excluded.halt_reason, "
            "halted_at=excluded.halted_at, updated=excluded.updated, "
            "login=excluded.login",
            (day, day_start_equity, halted_day, halt_reason, halted_at,
             time.time(), login),
        )
        self.db.commit()

    def close(self):
        self.db.close()
