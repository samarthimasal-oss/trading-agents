"""Safety guards in the ``main.py`` command surface.

``check`` must fail when the primary symbol has no usable quote, and the
bridge/dashboard must refuse non-loopback binds before doing any work.  These
tests use fakes only; they never touch a terminal, a database or the network.
"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

import main as main_mod


def _cfg(symbols=("XAUUSD", "EURUSD"), primary="XAUUSD") -> dict:
    return {
        "mt5": {},
        "trading": {"symbol": primary, "symbols": list(symbols)},
        "risk": {
            "max_spread_points": 20,
            "max_spread_points_by_symbol": {"XAUUSD": 80},
        },
        "llm": {"enabled": False},
    }


class _FakeMT5Module:
    def __init__(self, account=None):
        self._account = account or SimpleNamespace(
            login=5057915388, equity=100_142.95, balance=100_142.95,
            margin_level=0.0, trade_mode=0,
        )

    def account_info(self):
        return self._account


class _FakeClient:
    """Minimal MT5Client stand-in for ``cmd_check``."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.shutdown_calls = 0

    def connect(self):
        return True

    def resolve_symbol(self, symbol):
        return symbol

    def prepare(self, symbol):
        return SimpleNamespace(point=0.01)

    def tick(self, symbol):
        if symbol == "XAUUSD":
            return SimpleNamespace(bid=3652.84, ask=3655.46)   # 262 points
        return SimpleNamespace(bid=1.09350, ask=1.09353)        # 3 points

    def shutdown(self):
        self.shutdown_calls += 1


@pytest.fixture
def fake_mt5(monkeypatch):
    module = _FakeMT5Module()
    monkeypatch.setitem(sys.modules, "MetaTrader5", module)
    return module


def test_check_fails_when_primary_symbol_is_quarantined(
        fake_mt5, monkeypatch, capsys):
    monkeypatch.setattr("core.mt5_client.MT5Client", _FakeClient)

    code = main_mod.cmd_check(_cfg())

    out = capsys.readouterr().out
    assert code == 1
    assert "XAUUSD" in out
    assert "QUARANTINED" in out
    assert "primary symbol XAUUSD has no usable quote" in out


def test_check_passes_when_all_quotes_are_valid(fake_mt5, monkeypatch, capsys):
    class TightClient(_FakeClient):
        def tick(self, symbol):
            return SimpleNamespace(bid=3652.84, ask=3652.86)   # 2 points

    monkeypatch.setattr("core.mt5_client.MT5Client", TightClient)

    code = main_mod.cmd_check(_cfg())

    out = capsys.readouterr().out
    assert code == 0
    assert "QUARANTINED" not in out
    assert "[OK] symbol data feed" in out


def test_check_reports_missing_package(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "MetaTrader5", None)

    code = main_mod.cmd_check(_cfg())

    out = capsys.readouterr().out
    assert code == 1
    assert "MISSING" in out


def test_check_reports_terminal_connection_failure(monkeypatch, capsys):
    class BrokenClient(_FakeClient):
        def connect(self):
            raise RuntimeError("terminal not running")

    monkeypatch.setitem(sys.modules, "MetaTrader5", _FakeMT5Module())
    monkeypatch.setattr("core.mt5_client.MT5Client", BrokenClient)

    code = main_mod.cmd_check(_cfg())

    out = capsys.readouterr().out
    assert code == 1
    assert "FAILED" in out
    assert "terminal not running" in out


def test_ea_server_refuses_non_loopback_host(capsys):
    args = SimpleNamespace(host="0.0.0.0", port=None, token_file=None,
                           seconds=0)

    code = main_mod.cmd_ea_server({"ea": {}}, args)

    err = capsys.readouterr().err
    assert code == 2
    assert "refuses non-loopback" in err


def test_dashboard_refuses_non_loopback_host(capsys):
    args = SimpleNamespace(host="0.0.0.0", port=None, config="config.json")

    code = main_mod.cmd_dashboard({}, args)

    err = capsys.readouterr().err
    assert code == 2
    assert "refuses non-loopback" in err
