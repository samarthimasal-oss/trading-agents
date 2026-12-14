"""Execution fill journal: spread, slippage, latency and order_check facts."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from core.models import AccountSnapshot, TradePlan
from core.mt5_client import mt5
from core.state_store import StateStore
from execution.executor import Executor


def _info():
    return SimpleNamespace(
        volume_min=0.01, volume_max=50.0, volume_step=0.01,
        trade_contract_size=100.0, trade_tick_value=1.0,
        trade_tick_size=0.01, point=0.01, digits=2,
        trade_stops_level=0, trade_freeze_level=0, trade_mode=4,
        filling_mode=1)


class FillFakeClient:
    cfg = {"mt5": {"deviation_points": 20}}

    def __init__(self, send_result=None):
        self.info = _info()
        self.send_result = send_result
        self.account_snapshot = AccountSnapshot(
            equity=100_000.0, balance=100_000.0, free_margin=100_000.0,
            trade_allowed=True)

    def prepare(self, symbol):
        return self.info

    def tick(self, symbol):
        return SimpleNamespace(bid=2000.0, ask=2000.2, time=int(time.time()))

    def positions(self, symbol=None, magic=None):
        return []

    def account(self):
        return self.account_snapshot

    def send_order(self, request):
        if self.send_result is not None:
            return dict(self.send_result)
        return {"retcode": mt5.TRADE_RETCODE_DONE, "order": 11, "deal": 22,
                "price": 2000.21, "volume": request["volume"],
                "check_retcode": 0, "latency_ms": 12.5}

    def margin_required(self, symbol, side, volume, price):
        return volume * price


def _plan(volume=0.1):
    return TradePlan(symbol="XAUUSD", action="buy", direction=1,
                     volume=volume, sl=1995.0, tp=2010.0, atr=2.0,
                     entry_hint=2000.2)


def _executor(monkeypatch, tmp_path, client, store):
    monkeypatch.setattr("execution.executor._EXEC_STATE",
                        str(tmp_path / "exec.json"))
    ex = Executor(client, 260101, {"max_open_same_symbol": 1})
    ex.store = store
    ex._risk_state = {}
    return ex


def test_filled_entry_records_spread_slippage_and_latency(monkeypatch, tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        ex = _executor(monkeypatch, tmp_path, FillFakeClient(), store)
        assert ex.place(_plan()) is True
        rows = store.fills()
        assert len(rows) == 1
        row = rows[0]
        assert row["symbol"] == "XAUUSD"
        assert row["side"] == "buy"
        assert row["status"] == "filled"
        assert row["volume"] == pytest.approx(0.1)
        assert row["requested_price"] == pytest.approx(2000.2)
        assert row["filled_price"] == pytest.approx(2000.21)
        assert row["spread_points"] == pytest.approx(20.0)
        assert row["slippage_points"] == pytest.approx(1.0)
        assert row["latency_ms"] == pytest.approx(12.5)
        assert row["order_id"] == 11
        assert row["deal_id"] == 22
        stats = store.fill_stats()
        assert stats["requests"] == 1 and stats["filled"] == 1
        assert stats["avg_slippage_points"] == pytest.approx(1.0)
        assert stats["avg_latency_ms"] == pytest.approx(12.5)
    finally:
        store.close()


def test_rejected_entry_is_journaled_with_status(monkeypatch, tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        client = FillFakeClient(send_result={"retcode": 10021})
        ex = _executor(monkeypatch, tmp_path, client, store)
        assert ex.place(_plan()) is False
        row = store.fills()[0]
        assert row["status"] == "rejected"
        assert row["retcode"] == 10021
        assert row["filled_price"] == 0.0
        assert store.fill_stats()["rejected"] == 1
    finally:
        store.close()


def test_close_records_adverse_slippage_for_a_long(monkeypatch, tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        client = FillFakeClient(send_result={
            "retcode": mt5.TRADE_RETCODE_DONE, "order": 31, "deal": 32,
            "price": 1999.99, "volume": 0.1, "check_retcode": 0,
            "latency_ms": 8.0})
        ex = _executor(monkeypatch, tmp_path, client, store)
        pos = SimpleNamespace(ticket=7, symbol="XAUUSD",
                              type=mt5.POSITION_TYPE_BUY, volume=0.1,
                              price_open=2000.0, sl=1995.0, tp=2010.0)
        assert ex.close_position(pos) is True
        row = store.fills()[0]
        assert row["side"] == "close"
        assert row["position_id"] == 7
        assert row["slippage_points"] == pytest.approx(1.0)
    finally:
        store.close()
