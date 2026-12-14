"""Runner wiring for read-only portfolio heat/correlation visibility."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import runner as runner_mod
from runner import TradingAgentRunner


def _runner():
    obj = object.__new__(TradingAgentRunner)
    obj.cfg = {"trading": {"symbol": "XAUUSD", "symbols": ["XAUUSD"]}}
    obj._portfolio_summary = {}
    obj._portfolio_key = ()
    obj._portfolio_checked = 0.0
    return obj


class _Client:
    def __init__(self):
        self.copy_calls = []

    def prepare(self, symbol):
        size = 100.0 if symbol == "XAUUSD" else 100_000.0
        return SimpleNamespace(trade_contract_size=size)

    def copy_bars(self, symbol, timeframe, count):
        self.copy_calls.append((symbol, timeframe, count))
        closes = {
            "XAUUSD": [2000, 2010, 2020, 2030],
            "EURUSD": [1.1, 1.1055, 1.111, 1.1165],
        }[symbol]
        return [SimpleNamespace(close=value) for value in closes]


class _Executor:
    def __init__(self, positions):
        self.positions = positions

    def bot_positions(self):
        return list(self.positions)


def test_snapshot_reports_heat_and_correlation_without_orders(monkeypatch):
    monkeypatch.setattr(
        runner_mod.MT5Client, "symbol_settings",
        staticmethod(lambda info: {
            "trade_contract_size": info.trade_contract_size}))
    obj = _runner()
    obj.client = _Client()
    obj.executor = _Executor([
        {"ticket": 1, "symbol": "XAUUSD", "volume": 0.10,
         "price_open": 2000.0, "sl": 1995.0, "side": "buy"},
        {"ticket": 2, "symbol": "EURUSD", "volume": 0.50,
         "price_open": 1.1, "sl": 1.095, "side": "buy"},
    ])

    out = obj._portfolio_snapshot(SimpleNamespace(equity=100_000.0), "M15")

    assert out["open_positions"] == 2
    assert out["open_risk_usd"] == pytest.approx(300.0)
    assert out["heat_pct"] == pytest.approx(0.3)
    assert out["by_symbol"]["XAUUSD"]["risk_usd"] == pytest.approx(50.0)
    assert out["correlation"]["max_pair"]["correlation"] == pytest.approx(1.0)
    assert obj.client.copy_calls == [
        ("EURUSD", "M15", 96), ("XAUUSD", "M15", 96)]

    # an unchanged book is served from the short-lived cache
    obj._portfolio_snapshot(SimpleNamespace(equity=100_000.0), "M15")
    assert len(obj.client.copy_calls) == 2


def test_snapshot_updates_immediately_when_the_book_changes(monkeypatch):
    monkeypatch.setattr(
        runner_mod.MT5Client, "symbol_settings",
        staticmethod(lambda info: {
            "trade_contract_size": info.trade_contract_size}))
    obj = _runner()
    obj.client = _Client()
    obj.executor = _Executor([
        {"ticket": 1, "symbol": "XAUUSD", "volume": 0.10,
         "price_open": 2000.0, "sl": 1995.0},
    ])
    first = obj._portfolio_snapshot(SimpleNamespace(equity=100_000.0), "M15")
    assert first["open_positions"] == 1
    assert obj.client.copy_calls == []          # one symbol: no pair to correlate

    obj.executor = _Executor([])
    flat = obj._portfolio_snapshot(SimpleNamespace(equity=100_000.0), "M15")
    assert flat["open_positions"] == 0
    assert flat["open_risk_usd"] == 0.0


def test_snapshot_failure_never_breaks_the_cycle():
    class Broken:
        def bot_positions(self):
            raise RuntimeError("broker unavailable")

    obj = _runner()
    obj.executor = Broken()
    obj._portfolio_summary = {"open_positions": 9}

    assert obj._portfolio_snapshot(
        SimpleNamespace(equity=100_000.0), "M15") == {"open_positions": 9}
