"""Funnel analytics: journal storage, aggregation and the API surface.

The funnel is only allowed to report what the system actually recorded.  These
tests pin that contract: stage rows come from ``evaluations``, order counts from
``events``, and closed trades from MT5 deal history — an empty journal yields an
explicit "no rows yet" note instead of a fabricated conversion rate.
"""
from __future__ import annotations

from types import SimpleNamespace

import time

import pytest

from api.routers.research import funnel as funnel_endpoint
from api.services.funnel_service import FunnelService
from api.services.journal_adapter import JournalAdapter
from core.state_store import StateStore


NOW = 1_000_000.0


def _row(symbol="XAUUSD", stage="signal", outcome="pass", reason="",
         direction=1, confidence=0.5, bar_time=0.0, detail=""):
    return dict(symbol=symbol, stage=stage, outcome=outcome, reason=reason,
                direction=direction, confidence=confidence, bar_time=bar_time,
                detail=detail)


def _seed(store: StateStore) -> None:
    rows = [
        _row(stage="signal", outcome="pass", detail="strength=0.61"),
        _row(stage="signal", outcome="pass"),
        _row(symbol="EURUSD", stage="signal", outcome="reject",
             reason="no consensus (strength +0.10)"),
        _row(stage="agents", outcome="pass", detail="trend:1,momentum:1"),
        _row(stage="kronos", outcome="pass", direction=1, confidence=0.7),
        _row(stage="kronos", outcome="skip", reason="no forecast"),
        _row(stage="risk", outcome="pass", detail="volume=0.16 sl=2000.0"),
        _row(symbol="EURUSD", stage="risk", outcome="reject",
             reason="cooldown active"),
        _row(stage="execution", outcome="filled", detail="BUY 0.16 XAUUSD"),
    ]
    # one row per stage per symbol per bar: give every row its own closed bar
    for index, row in enumerate(rows):
        row["bar_time"] = NOW - 900 * (len(rows) - index)
        store.evaluation(**row)
    store.event(kind="ORDER_FILLED", symbol="XAUUSD", detail="BUY 0.16",
                retcode=10009, price=2000.2, volume=0.16)
    store.event(kind="ORDER_REJECTED", symbol="EURUSD", detail="cooldown",
                retcode=10018)
    store.event(kind="ORDER_CLOSED", symbol="XAUUSD", detail="close #1")


# ------------------------------------------------------------------ state store
def test_evaluation_rows_roundtrip_with_filters(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        _seed(store)
        rows = store.evaluations(limit=50)
        assert len(rows) == 9
        assert rows[0]["stage"] == "execution"
        xau = [r for r in store.evaluations(limit=50, symbol="XAUUSD")]
        assert len(xau) == 7
        assert {r["stage"] for r in xau} >= {"signal", "agents", "kronos",
                                             "risk", "execution"}
        # newest first, capped
        assert len(store.evaluations(limit=3)) == 3
    finally:
        store.close()


def test_evaluation_is_idempotent_per_bar_and_stage(tmp_path):
    """A restart inside the same bar must replace, not double-count, a stage."""
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.evaluation(symbol="XAUUSD", stage="risk", outcome="reject",
                         reason="cooldown", bar_time=100.0)
        store.evaluation(symbol="XAUUSD", stage="risk", outcome="pass",
                         bar_time=100.0)
        rows = store.evaluations()
        assert len(rows) == 1
        assert rows[0]["outcome"] == "pass"
        assert rows[0]["reason"] == ""
        # a different bar or stage is a separate row
        store.evaluation(symbol="XAUUSD", stage="risk", outcome="pass",
                         bar_time=200.0)
        store.evaluation(symbol="XAUUSD", stage="signal", outcome="pass",
                         bar_time=100.0)
        assert len(store.evaluations()) == 3
    finally:
        store.close()


# --------------------------------------------------------------- journal adapter
def test_journal_adapter_stats_include_fill_telemetry(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        _seed(store)
        store.fill(symbol="XAUUSD", side="buy", volume=0.1,
                   requested_price=2000.0, filled_price=2000.01,
                   spread_points=15.0, slippage_points=1.0,
                   latency_ms=12.5, retcode=10009, status="filled")
        store.fill(symbol="EURUSD", side="sell", volume=0.2,
                   requested_price=1.0864, spread_points=2.0,
                   latency_ms=7.0, retcode=10018, status="rejected")
    finally:
        store.close()
    stats = JournalAdapter(tmp_path / "journal.sqlite").stats()
    assert stats["fill_requests"] == 2
    assert stats["filled_fills"] == 1
    assert stats["avg_slippage_points"] == 1.0
    assert stats["p90_slippage_points"] == 1.0
    assert stats["avg_latency_ms"] == pytest.approx(9.8)


def test_journal_adapter_stats_survive_a_pre_fills_journal(tmp_path):
    """An old journal without the additive ``fills`` table must not error."""
    import sqlite3
    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE decisions (ts REAL, executed INTEGER)")
    db.commit()
    db.close()
    stats = JournalAdapter(path).stats()
    assert stats["available"] is True
    assert stats["filled_orders"] == 0
    assert stats["fill_requests"] == 0
    assert stats["avg_slippage_points"] is None
    assert JournalAdapter(path).fills(limit=10) == []


def test_journal_adapter_trade_stats_are_unknown_without_closed_trades(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    store.close()
    stats = JournalAdapter(tmp_path / "journal.sqlite").trade_stats()
    assert stats["available"] is True
    assert stats["closed"] == 0
    assert stats["win_rate"] is None
    assert stats["expectancy_r"] is None
    assert stats["net_pnl"] is None

    missing = JournalAdapter(tmp_path / "missing.sqlite").trade_stats()
    assert missing["available"] is False
    assert "does not exist yet" in missing["reason"]
    assert missing["win_rate"] is None
    assert missing["expectancy_r"] is None
    assert missing["net_pnl"] is None


def test_journal_adapter_trade_stats_leave_missing_r_unknown(tmp_path):
    path = tmp_path / "journal.sqlite"
    store = StateStore(str(path))
    try:
        store.db.execute(
            "INSERT INTO trades (symbol, side, entry_ts, entry_price, volume, "
            "status, net_pnl, r_multiple) VALUES "
            "('XAUUSD', 'buy', 1, 100, 0.1, 'closed', 10, NULL)")
        store.db.commit()
    finally:
        store.close()
    stats = JournalAdapter(path).trade_stats()
    assert stats["closed"] == 1
    assert stats["wins"] == 1
    assert stats["win_rate"] == 100.0
    assert stats["expectancy_r"] is None
    assert stats["net_pnl"] == 10.0


def test_journal_adapter_lists_fills_newest_first_and_filters_symbol(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.fill(symbol="XAUUSD", side="buy", volume=0.1,
                   requested_price=2000.0, filled_price=2000.01,
                   spread_points=15.0, slippage_points=1.0,
                   latency_ms=12.5, retcode=10009, status="filled")
        store.fill(symbol="EURUSD", side="sell", volume=0.2,
                   requested_price=1.0864, filled_price=1.0865,
                   spread_points=2.0, slippage_points=-0.5,
                   latency_ms=7.0, retcode=10009, status="filled")
        store.fill(symbol="XAUUSD", side="sell", volume=0.2,
                   requested_price=2001.0, spread_points=15.0,
                   latency_ms=4.0, retcode=10018, status="rejected")
    finally:
        store.close()
    journal = JournalAdapter(tmp_path / "journal.sqlite")
    rows = journal.fills(limit=10)
    assert [row["side"] for row in rows] == ["sell", "sell", "buy"]
    assert rows[0]["status"] == "rejected"
    assert rows[0]["filled_price"] == 0.0
    only_xau = journal.fills(limit=10, symbol="xauusd")
    assert len(only_xau) == 2
    assert {row["symbol"] for row in only_xau} == {"XAUUSD"}
    assert len(journal.fills(limit=1)) == 1


def test_journal_adapter_aggregates_stages_reasons_and_events(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        _seed(store)
    finally:
        store.close()
    journal = JournalAdapter(tmp_path / "journal.sqlite")

    data = journal.funnel(since=NOW - 86400)
    assert data["available"] is True
    assert data["evaluations"] == 9
    counts = {(row["stage"], row["outcome"]): row["count"]
              for row in data["rows"]}
    assert counts[("signal", "pass")] == 2
    assert counts[("signal", "reject")] == 1
    assert counts[("kronos", "skip")] == 1
    assert counts[("execution", "filled")] == 1

    reasons = {(row["stage"], row["reason"]): row["count"]
               for row in data["reasons"]}
    assert reasons[("signal", "no consensus (strength +0.10)")] == 1
    assert reasons[("risk", "cooldown active")] == 1
    # pass/skip outcomes must never appear as rejection reasons
    assert all(row["reason"] for row in data["reasons"])

    assert journal.event_counts(since=time.time() + 60) == {}
    events = journal.event_counts()
    assert events["ORDER_FILLED"] == 1
    assert events["ORDER_REJECTED"] == 1
    assert events["ORDER_CLOSED"] == 1

    xau = journal.funnel(since=NOW - 86400, symbol="xauusd")
    assert xau["evaluations"] == 7
    assert journal.evaluations(limit=2, symbol="EURUSD")[0]["stage"] == "risk"


def test_journal_adapter_missing_db_is_empty_not_an_error(tmp_path):
    journal = JournalAdapter(tmp_path / "missing.sqlite")
    assert journal.available is False
    assert "does not exist yet" in journal.unavailable_reason()
    data = journal.funnel()
    assert data["available"] is False
    assert "does not exist yet" in data["reason"]
    assert data["rows"] == []
    stats = journal.stats()
    assert stats["available"] is False
    assert "does not exist yet" in stats["reason"]
    guardian = journal.guardian()
    assert guardian["available"] is False
    assert "does not exist yet" in guardian["reason"]
    assert journal.event_counts() == {}
    assert journal.evaluations() == []
    # read-only: probing a missing journal must never create the file
    assert not (tmp_path / "missing.sqlite").exists()


def test_journal_adapter_corrupt_journal_is_unreadable_not_empty(tmp_path):
    from api.services.journal_adapter import JournalReadError

    path = tmp_path / "corrupt.sqlite"
    path.write_bytes(b"this is not a sqlite journal" * 4)
    journal = JournalAdapter(path)

    assert journal.available is False
    reason = journal.unavailable_reason()
    assert reason is not None and "not readable" in reason

    funnel = journal.funnel()
    assert funnel["available"] is False
    assert "not readable" in funnel["reason"]
    assert funnel["rows"] == []
    assert funnel["evaluations"] == 0

    stats = journal.stats()
    assert stats["available"] is False
    assert "not readable" in stats["reason"]
    assert stats["filled_orders"] == 0

    trades = journal.trade_stats()
    assert trades["available"] is False
    assert "not readable" in trades["reason"]
    assert trades["win_rate"] is None

    guardian = journal.guardian()
    assert guardian["available"] is False
    assert "not readable" in guardian["reason"]

    with pytest.raises(JournalReadError):
        journal.event_counts()
    assert journal.decisions() == []
    assert journal.events() == []
    assert journal.equity() == []
    assert journal.fills() == []


def test_journal_adapter_file_without_schema_is_unavailable(tmp_path):
    path = tmp_path / "empty.sqlite"
    path.write_bytes(b"")
    journal = JournalAdapter(path)

    assert journal.available is False
    assert "schema" in journal.unavailable_reason()
    stats = journal.stats()
    assert stats["available"] is False
    assert "schema" in stats["reason"]
    funnel = journal.funnel()
    assert funnel["available"] is False
    assert "schema" in funnel["reason"]


# ----------------------------------------------------------------- funnel service
class FakeMT5:
    def __init__(self, rows=None, error: Exception | None = None):
        self.rows = rows or []
        self.error = error
        self.calls: list[dict] = []

    def closed_positions(self, days: int = 180, magic: int | None = None):
        self.calls.append({"days": days, "magic": magic})
        if self.error:
            raise self.error
        return list(self.rows)


def _closed(symbol="XAUUSD", net=10.0, close_time=NOW - 3600):
    return {"symbol": symbol, "net": net, "close_time": close_time}


def test_funnel_service_builds_real_stages_and_closed_trades(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        _seed(store)
    finally:
        store.close()
    mt5 = FakeMT5([
        _closed(net=10.0),
        _closed(net=-5.0, close_time=NOW - 7200),
        _closed(net=99.0, close_time=NOW - 3 * 86400),        # outside window
        _closed(symbol="EURUSD", net=7.0),                    # filtered out
    ])
    service = FunnelService(JournalAdapter(tmp_path / "journal.sqlite"), mt5,
                            clock=lambda: NOW, cache_seconds=0, magic=260101)
    data = service.snapshot(hours=24, symbol="XAUUSD")
    assert mt5.calls == [{"days": 1, "magic": 260101}]   # bot deals only

    stages = {stage["key"]: stage for stage in data["stages"]}
    assert [stage["key"] for stage in data["stages"]] == [
        "signal", "agents", "kronos", "risk", "execution", "closed"]
    assert stages["signal"]["reached"] == 2
    assert stages["signal"]["passed"] == 2
    assert stages["agents"]["passed"] == 1
    assert stages["kronos"]["passed"] == 1
    assert stages["kronos"]["skipped"] == 1
    assert stages["risk"]["passed"] == 1
    assert stages["execution"]["passed"] == 1
    assert stages["closed"]["available"] is True
    assert stages["closed"]["reached"] == 2
    assert stages["closed"]["passed"] == 1          # winning trade
    assert stages["closed"]["rejected"] == 1        # losing trade
    assert stages["closed"]["win_rate"] == 50.0
    assert stages["closed"]["net"] == 5.0

    assert data["orders"] == {"filled": 1, "rejected": 1, "closed": 1,
                              "partial_closes": 0, "sl_modified": 0}
    assert data["orders_available"] is True
    assert data["symbol"] == "XAUUSD"
    assert data["evaluations"] == 7
    by_symbol = {entry["symbol"]: entry for entry in data["by_symbol"]}
    assert by_symbol["XAUUSD"]["signals"] == 2
    assert by_symbol["XAUUSD"]["executed"] == 1
    assert by_symbol["XAUUSD"]["closed"] == 2


def test_funnel_service_counts_rejections(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.evaluation(symbol="XAUUSD", stage="signal", outcome="pass")
        store.evaluation(symbol="XAUUSD", stage="risk", outcome="reject",
                         reason="daily loss lockout")
    finally:
        store.close()
    service = FunnelService(JournalAdapter(tmp_path / "journal.sqlite"), None,
                            clock=lambda: NOW)
    data = service.snapshot(hours=12, symbol="XAUUSD")
    stages = {stage["key"]: stage for stage in data["stages"]}
    assert stages["risk"]["rejected"] == 1
    reasons = {(row["stage"], row["reason"]) for row in data["rejections"]}
    assert ("risk", "daily loss lockout") in reasons
    # the terminal is not wired in this unit test; do not pretend otherwise
    assert stages["closed"]["available"] is False
    assert "MT5" in stages["closed"]["reason"]


def test_funnel_service_explains_when_no_rows_exist(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    store.close()                                       # schema only, no rows
    service = FunnelService(JournalAdapter(tmp_path / "journal.sqlite"), None,
                            clock=lambda: NOW)
    data = service.snapshot(hours=24)
    assert data["available"] is True
    assert data["evaluations"] == 0
    assert "no funnel rows recorded yet" in data["note"]
    assert all(stage["reached"] == 0 for stage in data["stages"])


def test_funnel_service_missing_journal_is_explicit(tmp_path):
    service = FunnelService(JournalAdapter(tmp_path / "missing.sqlite"), None,
                            clock=lambda: NOW)
    data = service.snapshot(hours=24)
    assert data["available"] is False
    assert data["orders_available"] is False
    assert "does not exist yet" in data["note"]
    assert data["stages"][0]["reached"] == 0


def test_funnel_service_reports_an_unreadable_journal_not_a_missing_one(tmp_path):
    path = tmp_path / "corrupt.sqlite"
    path.write_bytes(b"not a sqlite database" * 8)
    service = FunnelService(JournalAdapter(path), None, clock=lambda: NOW)
    data = service.snapshot(hours=24)
    assert data["available"] is False
    assert data["orders_available"] is False
    assert "not readable" in data["note"]
    assert "does not exist yet" not in data["note"]
    assert data["stages"][0]["reached"] == 0


def test_funnel_service_marks_orders_unavailable_when_event_counts_fails(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.evaluation(symbol="XAUUSD", stage="signal", outcome="pass")
    finally:
        store.close()

    class BrokenEvents:
        def __init__(self, inner):
            self.inner = inner

        @property
        def available(self):
            return self.inner.available

        def funnel(self, **kwargs):
            return self.inner.funnel(**kwargs)

        def event_counts(self, **kwargs):
            raise RuntimeError("events table unreadable")

    service = FunnelService(
        BrokenEvents(JournalAdapter(tmp_path / "journal.sqlite")),
        None, clock=lambda: NOW, cache_seconds=0)
    data = service.snapshot(hours=24)
    assert data["available"] is True
    assert data["orders_available"] is False
    assert data["orders"]["filled"] == 0
    assert data["evaluations"] == 1


def test_funnel_service_caches_within_ttl(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.evaluation(symbol="XAUUSD", stage="signal", outcome="pass")
    finally:
        store.close()
    clock = {"now": NOW}
    service = FunnelService(JournalAdapter(tmp_path / "journal.sqlite"), None,
                            clock=lambda: clock["now"], cache_seconds=30)
    first = service.snapshot(hours=24)
    assert first["cached"] is False
    second = service.snapshot(hours=24)
    assert second["cached"] is True
    clock["now"] += 31
    third = service.snapshot(hours=24)
    assert third["cached"] is False


# ------------------------------------------------------------------- API surface
def _request(services) -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(
        state=SimpleNamespace(services=services)))


def test_funnel_endpoint_uses_injected_service():
    sentinel = {"available": True, "stages": []}
    calls = {}

    class Stub:
        def snapshot(self, hours=24, symbol=None):
            calls.update(hours=hours, symbol=symbol)
            return sentinel

    services = SimpleNamespace(funnel=Stub())
    assert funnel_endpoint(_request(services), hours=12, symbol="XAUUSD") is sentinel
    assert calls == {"hours": 12, "symbol": "XAUUSD"}


def test_funnel_endpoint_builds_a_fallback_service(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.evaluation(symbol="XAUUSD", stage="signal", outcome="pass")
    finally:
        store.close()
    services = SimpleNamespace(
        funnel=None,
        journal=JournalAdapter(tmp_path / "journal.sqlite"),
        mt5=FakeMT5([_closed(close_time=time.time() - 60)]))
    data = funnel_endpoint(_request(services), hours=24, symbol="xauusd")
    assert data["symbol"] == "XAUUSD"
    assert data["evaluations"] == 1
    assert data["stages"][-1]["reached"] == 1
