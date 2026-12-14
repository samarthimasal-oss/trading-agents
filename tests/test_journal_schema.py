"""Legacy journals keep their LLM columns; new writers leave them empty."""
from __future__ import annotations

import sqlite3

from core.state_store import StateStore


def test_old_decisions_table_accepts_new_writer(tmp_path):
    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE decisions (
          ts REAL, symbol TEXT, action TEXT, direction INTEGER, volume REAL,
          sl REAL, tp REAL, strength REAL, confidence REAL,
          llm_action TEXT, llm_comment TEXT, reason TEXT, executed INTEGER
        );
        INSERT INTO decisions VALUES
          (1.0, 'XAUUSD', 'buy', 1, 0.1, 1, 2, 0.5, 0.6, 'veto', 'old', 'legacy', 0);
        """
    )
    db.commit()
    db.close()

    store = StateStore(str(path))
    try:
        store.decision(symbol="EURUSD", action="sell", direction=-1, volume=0.2,
                       sl=1.1, tp=1.0, strength=-0.4, confidence=0.5,
                       reason="quant consensus -0.40", executed=True)
        row = store.recent_decisions(limit=1)[0]
        assert row["symbol"] == "EURUSD"
        assert row["llm_action"] == ""
        assert row["llm_comment"] == ""
        old = store.db.execute(
            "SELECT llm_action, llm_comment FROM decisions WHERE symbol='XAUUSD'"
        ).fetchone()
        assert old == ("veto", "old")
    finally:
        store.close()
