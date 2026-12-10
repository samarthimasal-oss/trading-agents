"""Runner startup and Kronos cache persistence.

The forecast cache must survive a restart: it is what lets the next session
grade the still-current H1/H4/D1 forecast against the bar that eventually
closes.  These tests exercise that path with fakes and a temporary file.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import runner as runner_mod
from core.funded_preflight import FundedGateError
from core.models import AccountSnapshot
from runner import TradingAgentRunner


def _bare_runner(cfg=None) -> TradingAgentRunner:
    obj = object.__new__(TradingAgentRunner)
    obj.cfg = cfg or {"trading": {"symbol": "XAUUSD", "symbols": ["XAUUSD"]}}
    obj._kronos_tf_cache = {}
    obj._kronos_cache_dirty = False
    return obj


def test_symbols_list_prefers_the_multi_symbol_config():
    obj = _bare_runner({"trading": {"symbol": "XAUUSD",
                                    "symbols": ["XAUUSD", "EURUSD"]}})
    assert obj.symbols_list() == ["XAUUSD", "EURUSD"]


def test_symbols_list_falls_back_to_the_single_symbol():
    obj = _bare_runner({"trading": {"symbol": "XAUUSD"}})
    assert obj.symbols_list() == ["XAUUSD"]


def test_start_resolves_symbols_and_returns_the_account():
    class FakeClient:
        def __init__(self):
            self.shutdown_calls = 0

        def connect(self):
            return True

        def resolve_symbol(self, raw):
            return f"{raw}.a"

        def account(self):
            return SimpleNamespace(equity=100_000.0)

        def shutdown(self):
            self.shutdown_calls += 1

    obj = _bare_runner({"trading": {"symbol": "XAUUSD",
                                    "symbols": ["XAUUSD", "EURUSD"]}})
    obj.client = FakeClient()

    account = obj.start()

    assert account.equity == 100_000.0
    assert obj.symbols == ["XAUUSD.a", "EURUSD.a"]
    assert obj.cfg["trading"]["symbol"] == "XAUUSD.a"
    assert obj._last_bar_time == {}

    obj.stop()
    assert obj.client.shutdown_calls == 1


def test_funded_live_start_is_refused_before_symbols_are_resolved():
    class FakeClient:
        def __init__(self):
            self.resolved = []

        def connect(self):
            return True

        def account(self):
            return AccountSnapshot(login=123, balance=100_000.0,
                                   equity=100_000.0, trade_mode=2)

        def resolve_symbol(self, raw):
            self.resolved.append(raw)
            return raw

    obj = _bare_runner({
        "trading": {"symbol": "XAUUSD", "symbols": ["XAUUSD"]},
        "risk": {"profile": "funded", "funded_starting_balance": 100_000.0},
    })
    obj.client = FakeClient()
    obj.dry_run = False

    with pytest.raises(FundedGateError):
        obj.start()
    assert obj.client.resolved == [], "gate must abort before symbol setup"


def test_funded_dry_run_can_rehearse_without_a_trial():
    class FakeClient:
        def __init__(self):
            self.resolved = []

        def connect(self):
            return True

        def account(self):
            return AccountSnapshot(login=123, balance=100_000.0,
                                   equity=100_000.0, trade_mode=2)

        def resolve_symbol(self, raw):
            self.resolved.append(raw)
            return raw

    obj = _bare_runner({
        "trading": {"symbol": "XAUUSD", "symbols": ["XAUUSD"]},
        "risk": {"profile": "funded", "funded_starting_balance": 100_000.0},
    })
    obj.client = FakeClient()
    obj.dry_run = True

    account = obj.start()
    assert account.equity == 100_000.0
    assert obj.client.resolved == ["XAUUSD"]


def test_kronos_cache_round_trips_through_disk(monkeypatch, tmp_path):
    cache_path = tmp_path / "kronos_tf_cache.json"
    monkeypatch.setattr(runner_mod, "_KRONOS_TF_CACHE", str(cache_path))

    obj = _bare_runner()
    obj._kronos_tf_cache[("XAUUSD", "H1")] = (1_700_000_000, {"dir": 1})
    obj._kronos_cache_dirty = True

    obj._save_kronos_tf_cache()

    raw = json.loads(cache_path.read_text(encoding="utf-8"))
    assert raw == {"XAUUSD|H1": {"last_ts": 1_700_000_000, "payload": {"dir": 1}}}
    assert obj._kronos_cache_dirty is False

    restored = _bare_runner()
    restored._load_kronos_tf_cache()
    assert restored._kronos_tf_cache == {("XAUUSD", "H1"): (1_700_000_000,
                                                            {"dir": 1})}


def test_kronos_cache_skips_a_missing_file(monkeypatch, tmp_path):
    monkeypatch.setattr(runner_mod, "_KRONOS_TF_CACHE",
                        str(tmp_path / "absent.json"))
    obj = _bare_runner()
    obj._load_kronos_tf_cache()
    assert obj._kronos_tf_cache == {}


def test_kronos_cache_ignores_malformed_entries(monkeypatch, tmp_path):
    cache_path = tmp_path / "kronos_tf_cache.json"
    cache_path.write_text(json.dumps({
        "XAUUSD|H1": {"last_ts": 1_700_000_000, "payload": {"dir": 1}},
        "broken": {"last_ts": "x"},
        "EURUSD|M15": {"last_ts": 1_700_000_100, "payload": "not-a-dict"},
    }), encoding="utf-8")
    monkeypatch.setattr(runner_mod, "_KRONOS_TF_CACHE", str(cache_path))

    obj = _bare_runner()
    obj._load_kronos_tf_cache()

    assert obj._kronos_tf_cache == {
        ("XAUUSD", "H1"): (1_700_000_000, {"dir": 1}),
    }


def test_kronos_cache_does_not_write_when_clean(monkeypatch, tmp_path):
    cache_path = tmp_path / "kronos_tf_cache.json"
    monkeypatch.setattr(runner_mod, "_KRONOS_TF_CACHE", str(cache_path))

    _bare_runner()._save_kronos_tf_cache()

    assert not cache_path.exists()
