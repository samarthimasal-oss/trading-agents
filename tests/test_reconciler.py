"""Broker/local position reconciliation."""
from __future__ import annotations

from types import SimpleNamespace

from core.reconciler import reconcile


class FakeStore:
    def __init__(self):
        self.events = []

    def event(self, **kw):
        self.events.append(kw)


class FakeExecutor:
    def __init__(self, local, broker):
        self._risk_state = {str(k): dict(v) for k, v in local.items()}
        self._broker = list(broker)
        self.store = FakeStore()
        self.saved = 0

    def bot_positions(self, symbol=None):
        return list(self._broker)

    def _track(self, pos):
        self._risk_state[str(pos.ticket)] = {"symbol": pos.symbol}

    def _save_state(self):
        self.saved += 1


def _pos(ticket=2, symbol="EURUSD"):
    return SimpleNamespace(ticket=ticket, symbol=symbol)


def test_mismatch_adopts_and_prunes_then_journals():
    ex = FakeExecutor(local={1: {"symbol": "XAUUSD"}},
                      broker=[_pos(ticket=2, symbol="EURUSD")])
    result = reconcile(ex)
    assert result["ok"] is False
    assert result["missing_local"] == ["2"]
    assert result["stale_local"] == ["1"]
    assert result["adopted"] == 1 and result["dropped"] == 1
    assert set(ex._risk_state) == {"2"}
    assert ex.saved == 1
    assert ex.store.events[0]["kind"] == "RECONCILE"


def test_matching_views_are_quiet():
    ex = FakeExecutor(local={2: {"symbol": "EURUSD"}},
                      broker=[_pos(ticket=2, symbol="EURUSD")])
    result = reconcile(ex)
    assert result["ok"] is True
    assert result["adopted"] == 0 and result["dropped"] == 0
    assert ex.saved == 0
    assert ex.store.events == []
