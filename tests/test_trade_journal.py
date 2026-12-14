"""Trade-level journal: entry, excursions, exit recovery and statistics."""
from __future__ import annotations

import time
from types import SimpleNamespace

from core.models import TradePlan
from core.state_store import StateStore
from core.trade_journal import TradeJournal


def _plan(**overrides) -> TradePlan:
    values = dict(
        symbol="XAUUSD", action="buy", direction=1, volume=0.10,
        sl=99.0, tp=103.0, entry_hint=100.0, strategy="smc",
        setup_id="setup-1", regime="trend", session="london",
        reason="sweep + displacement", ai_confidence=0.72,
        ai_verdict="allow", ai_reason="p=0.72")
    values.update(overrides)
    return TradePlan(**values)


def _position(**overrides):
    values = dict(ticket=111, symbol="XAUUSD", type=0, volume=0.10,
                  price_open=100.0, sl=99.0, tp=103.0, time=1000.0,
                  magic=7)
    values.update(overrides)
    return SimpleNamespace(**values)


def test_entry_is_journaled_with_attribution(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    row_id = journal.record_entry(_plan(), _position(), spread_points=18.0,
                                  point=0.01)
    assert row_id
    rows = store.open_trades()
    assert len(rows) == 1
    row = rows[0]
    assert row["position_id"] == 111
    assert row["strategy"] == "smc"
    assert row["setup_id"] == "setup-1"
    assert row["regime"] == "trend"
    assert row["session"] == "london"
    assert row["sl"] == 99.0
    assert row["planned_rr"] == 3.0
    assert row["ai_confidence"] == 0.72
    store.close()


def test_repeated_entry_does_not_duplicate_the_position(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    journal.record_entry(_plan(), _position())
    assert len(store.open_trades()) == 1
    store.close()


def test_observe_raises_mfe_and_lowers_mae_only(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    journal.observe(_position(), 101.0)      # +1R
    row = store.open_trades()[0]
    assert row["mfe_r"] == 1.0
    assert row["mae_r"] == 0.0
    journal.observe(_position(), 98.0)       # -2R
    row = store.open_trades()[0]
    assert row["mfe_r"] == 1.0               # never lowered
    assert row["mae_r"] == -2.0
    journal.observe(_position(), 99.5)       # better than the last write
    row = store.open_trades()[0]
    assert row["mfe_r"] == 1.0
    assert row["mae_r"] == -2.0              # never raised
    store.close()


def test_direct_close_computes_r_multiple(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    assert journal.close(111, exit_price=102.0, exit_reason="target",
                         net_pnl=20.0, exit_ts=time.time())
    row = store.trade_history()[0]
    assert row["status"] == "closed"
    assert row["exit_reason"] == "target"
    assert row["r_multiple"] == 2.0
    assert row["net_pnl"] == 20.0
    store.close()


def test_sync_recovers_a_broker_stop_from_history(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    history = [{"position_id": 111, "exit_price": 99.0, "net": -10.0,
                "close_time": 2000.0}]
    result = journal.sync([], history)
    assert result["closed"] == 1
    assert result["closed_rows"] == [{
        "position_id": 111, "net_pnl": -10.0, "r_multiple": -1.0,
        "exit_reason": "stop"}]
    row = store.trade_history()[0]
    assert row["status"] == "closed"
    assert row["exit_reason"] == "stop"
    assert row["exit_price"] == 99.0
    assert row["net_pnl"] == -10.0
    assert row["r_multiple"] == -1.0
    store.close()


def test_sync_keeps_unresolved_rows_open(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    result = journal.sync([], [])
    assert result["unresolved"] == 1
    assert store.open_trades()[0]["status"] == "open"
    store.close()


def test_stats_are_computed_from_closed_rows(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(), _position())
    journal.close(111, exit_price=102.0, exit_reason="target", net_pnl=20.0)
    journal.record_entry(_plan(), _position(ticket=112, price_open=100.0))
    journal.close(112, exit_price=99.0, exit_reason="stop", net_pnl=-10.0)
    stats = journal.stats()
    assert stats["closed"] == 2
    assert stats["wins"] == 1
    assert stats["losses"] == 1
    assert stats["win_rate"] == 50.0
    assert stats["expectancy_r"] == 0.5
    assert stats["profit_factor"] == 2.0
    assert stats["net_pnl"] == 10.0
    assert stats["by_strategy"]["smc"]["trades"] == 2
    store.close()


def test_missing_sl_leaves_r_unknown(tmp_path):
    store = StateStore(str(tmp_path / "j.sqlite"))
    journal = TradeJournal(store)
    journal.record_entry(_plan(sl=0.0), _position(sl=0.0))
    journal.close(111, exit_price=101.0, exit_reason="manual")
    row = store.trade_history()[0]
    assert row["r_multiple"] is None
    store.close()
