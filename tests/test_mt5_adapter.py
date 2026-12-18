"""JSON-safety of the MT5 adapter.

MetaTrader5 hands back numpy scalars from ``copy_rates_*`` and ticks.  FastAPI's
serializer refuses those, so the adapter must coerce every value it forwards.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pytest

from api.services.mt5_adapter import MT5Adapter


@dataclass
class FakeCandle:
    time: object
    open: object
    high: object
    low: object
    close: object
    tick_volume: object


class FakeClient:
    def resolve_symbol(self, symbol: str) -> str:
        return symbol

    def copy_bars(self, symbol: str, timeframe: str, bars: int):
        return [
            FakeCandle(np.int64(1794585000), np.float64(3859.1), np.float64(3861.2),
                       np.float64(3858.4), np.float64(3860.3), np.int64(120)),
            FakeCandle(np.int64(1794585900), np.float64(3860.3), np.float64(3862.0),
                       np.float64(3859.8), np.float64(3861.1), np.int64(88)),
        ]

    def prepare(self, symbol: str):
        return SimpleNamespace(point=0.01, digits=2)

    def tick(self, symbol: str):
        return SimpleNamespace(bid=np.float64(3859.9), ask=np.float64(3860.2),
                               time=np.int64(1794586000))

    def account(self):
        raise AssertionError("not needed")


def test_candles_and_quote_are_json_safe():
    adapter = MT5Adapter(FakeClient())

    candles = adapter.candles("XAUUSD", "M15", 2)
    quote = adapter.quote("XAUUSD")

    encoded = json.dumps({"candles": candles, "quote": quote})
    restored = json.loads(encoded)

    assert restored["quote"]["time"] == 1794586000
    assert restored["quote"]["spread_points"] == pytest.approx(30.0)
    assert restored["candles"][0] == {
        "time": 1794585000.0,
        "open": 3859.1,
        "high": 3861.2,
        "low": 3858.4,
        "close": 3860.3,
        "tick_volume": 120.0,
    }
    assert all(isinstance(candle["time"], float) for candle in restored["candles"])


class FlakyClient(FakeClient):
    """Simulates a terminal restart underneath a long-lived API process."""

    def __init__(self, error: Exception, *, always_fail: bool = False,
                 connected: bool = True):
        self.error = error
        self.always_fail = always_fail
        self.connected = connected
        self.calls: list[str] = []

    def connect(self) -> bool:
        self.calls.append("connect")
        self.connected = True
        return True

    def shutdown(self) -> None:
        self.calls.append("shutdown")
        self.connected = False

    def _maybe_fail(self, label: str) -> None:
        self.calls.append(label)
        if self.always_fail or self.calls.count(label) == 1:
            raise self.error

    def account(self):
        self._maybe_fail("account")
        return {"login": 5057915388, "balance": 100149.78, "equity": 100149.78}

    def tick(self, symbol: str):
        self._maybe_fail("tick")
        return super().tick(symbol)


def test_adapter_reconnects_once_after_ipc_failure():
    client = FlakyClient(RuntimeError("account_info failed: (-10001, 'IPC send failed')"))
    adapter = MT5Adapter(client, magic=42)

    health = adapter.health()

    assert health == {"ok": True, "detail": "connected to login 5057915388"}
    assert client.calls == ["account", "shutdown", "connect", "account"]
    assert client.connected is True


def test_adapter_reconnects_once_for_quote_after_terminal_restart():
    client = FlakyClient(RuntimeError("symbol_info_tick: IPC send failed"))
    adapter = MT5Adapter(client)

    quote = adapter.quote("XAUUSD")

    assert quote["bid"] == pytest.approx(3859.9)
    assert client.calls == ["tick", "shutdown", "connect", "tick"]


def test_adapter_does_not_reconnect_for_domain_failure():
    client = FlakyClient(RuntimeError("symbol XAUUSD not found"))
    adapter = MT5Adapter(client)

    with pytest.raises(RuntimeError, match="not found"):
        adapter.quote("XAUUSD")

    assert client.calls == ["tick"]


def test_adapter_reports_failure_after_one_failed_reconnect():
    client = FlakyClient(RuntimeError("IPC send failed"), always_fail=True)
    adapter = MT5Adapter(client)

    health = adapter.health()

    assert health["ok"] is False
    assert client.calls == ["account", "shutdown", "connect", "account"]
    assert client.connected is True


def test_adapter_skips_reconnect_when_client_never_connected():
    client = FlakyClient(
        RuntimeError("MT5 initialize failed: (-10003, 'initialize failed')"),
        connected=False,
    )
    adapter = MT5Adapter(client)

    health = adapter.health()

    assert health["ok"] is False
    assert client.calls == ["account"]
