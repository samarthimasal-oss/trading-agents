"""Server-clock and EA/Python session parity.

The broker sends server time (UTC+2 on the demo account).  The EA, the live
Python data path and the research CSV cache must all subtract that offset, or
session statistics and the live session gate drift apart.  These tests pin the
shared convention and the MQL5/Python thresholds together.
"""
from __future__ import annotations

import json
import pickle
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from market import clock
from market.data_engine import BarSeries
from market.features import _session_label, add_sessions

ROOT = Path(__file__).resolve().parents[1]


def _epoch(year: int, month: int, day: int, hour: int,
           minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second,
                        tzinfo=timezone.utc).timestamp())


# ------------------------------------------------------------------ clock math
def test_tick_offset_rounds_a_live_server_tick():
    utc = _epoch(2026, 12, 3, 14, 26, 0)
    server = utc + 7200 + 12          # live tick, a few seconds behind
    assert clock.tick_offset(server, utc) == 7200


def test_tick_offset_accepts_half_hour_servers():
    utc = _epoch(2026, 12, 3, 14, 26, 0)
    server = utc + 5 * 3600 + 1800
    assert clock.tick_offset(server, utc) == 5 * 3600 + 1800


def test_tick_offset_rejects_a_stale_tick():
    utc = _epoch(2026, 12, 3, 14, 26, 0)
    friday_close = _epoch(2026, 12, 1, 20, 37, 0)   # 41h behind
    assert clock.tick_offset(friday_close, utc) is None


def test_tick_offset_rejects_a_plausible_but_ragged_delay():
    utc = _epoch(2026, 12, 3, 14, 26, 0)
    server = utc + 7200 - 3 * 3600 - 1200   # stale by 3h20m: not on a boundary
    assert clock.tick_offset(server, utc) is None


def test_offset_file_round_trips(tmp_path):
    assert clock.load_server_offset_seconds(str(tmp_path)) is None
    assert clock.save_server_offset_seconds(
        7200, source="test", directory=str(tmp_path),
        timezone_name="Europe/Athens") == 7200
    assert clock.load_server_offset_seconds(str(tmp_path)) == 7200
    assert clock.load_server_timezone(str(tmp_path)) == "Europe/Athens"
    payload = (tmp_path / clock.CLOCK_FILE).read_text(encoding="utf-8")
    assert "server_utc_offset_seconds" in payload
    assert "server_timezone" in payload
    assert "source" in payload


def test_timezone_conversion_crosses_dst():
    # 18:30 server on 2026-07-01 is EEST (UTC+3) -> 15:30 UTC: overlap.
    # A fixed winter offset would produce 16:30 UTC and the wrong session.
    server_epoch = _epoch(2026, 7, 1, 18, 30)
    utc_epoch = clock.to_utc_epoch(server_epoch, 7200, "Europe/Athens")
    assert datetime.fromtimestamp(utc_epoch, timezone.utc).hour == 15
    frame = pd.DataFrame([{
        "time": utc_epoch, "open": 1.0, "high": 2.0, "low": 0.5,
        "close": 1.5, "tick_volume": 1.0,
    }])
    assert add_sessions(frame)["session"].iloc[0] == "overlap"


def test_detect_uses_the_first_fresh_tick():
    utc = _epoch(2026, 12, 3, 14, 26, 0)
    stale = SimpleNamespace(time=utc - 41 * 3600)
    fresh = SimpleNamespace(time=utc + 7200 + 4)

    class FakeMT5:
        @staticmethod
        def symbol_info(symbol):
            return SimpleNamespace(name=symbol)

        @staticmethod
        def symbol_info_tick(symbol):
            return fresh if symbol == "EURUSD" else stale

    assert clock.detect_server_offset_seconds(FakeMT5, now=utc) == 7200


# -------------------------------------------------------------- bar conversion
def test_bars_convert_server_time_before_session_labels():
    # 22:30 server (UTC+2) is 20:30 UTC: New York.  Without the conversion
    # 22:30 would be labelled "off", which is the bug this test pins.
    server_epoch = _epoch(2026, 12, 1, 22, 30)
    frame = pd.DataFrame([{
        "time": server_epoch, "open": 1.0, "high": 2.0, "low": 0.5,
        "close": 1.5, "tick_volume": 1.0, "spread": 10.0,
    }])
    series = BarSeries.from_dataframe(
        frame, "XAUUSD", "M15", server_utc_offset_minutes=120.0)
    assert series[0].open_time == server_epoch - 7200
    out = add_sessions(series.to_frame())
    assert out["dt_utc"].iloc[0].hour == 20
    assert out["session"].iloc[0] == "newyork"


def test_bar_conversion_defaults_to_utc():
    server_epoch = _epoch(2026, 12, 1, 22, 30)
    frame = pd.DataFrame([{
        "time": server_epoch, "open": 1.0, "high": 2.0, "low": 0.5,
        "close": 1.5, "tick_volume": 1.0, "spread": 10.0,
    }])
    series = BarSeries.from_dataframe(frame, "XAUUSD", "M15")
    assert series[0].open_time == server_epoch


def test_adapter_quote_time_is_utc_and_preserves_zero():
    from api.services.mt5_adapter import MT5Adapter

    class Client:
        tick_time = 1_000_000

        def resolve_symbol(self, symbol):
            return symbol

        def prepare(self, symbol):
            return SimpleNamespace(point=0.01, digits=2)

        def tick(self, symbol):
            return SimpleNamespace(bid=1.0, ask=1.01, time=self.tick_time)

        def to_utc(self, value):
            return value - 7200

    client = Client()
    adapter = MT5Adapter(client)
    assert adapter.quote("XAUUSD")["time"] == 1_000_000 - 7200
    client.tick_time = 0
    assert adapter.quote("XAUUSD")["time"] == 0


def test_mt5_client_returns_utc_candles(monkeypatch):
    from core import mt5_client as mc

    class FakeMT5:
        TIMEFRAME_M15 = 15

        @staticmethod
        def copy_rates_from_pos(symbol, timeframe, start, count):
            return [{"time": 1_000_000, "open": 1.0, "high": 2.0,
                     "low": 0.5, "close": 1.5, "tick_volume": 3.0}]

    monkeypatch.setattr(mc, "mt5", FakeMT5)
    monkeypatch.setattr(mc, "MT5_AVAILABLE", True)
    client = mc.MT5Client({})
    client.connected = True
    client.server_offset_seconds = 7200
    client.server_timezone = None
    client._offset_checked_at = time.time()

    bars = client.copy_bars("XAUUSD", "M15", 1)
    assert bars[0].time == 1_000_000 - 7200


# --------------------------------------------------------------- caches
def _bar_frame() -> pd.DataFrame:
    return pd.DataFrame([{
        "time": pd.Timestamp("2026-01-05 00:00"),
        "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
        "spread": 10.0, "tick_volume": 1.0,
    }])


def test_legacy_bar_cache_is_migrated_once(tmp_path, monkeypatch):
    from research import backtest as bt

    monkeypatch.setattr(bt, "STATE", str(tmp_path))
    clock.save_server_offset_seconds(
        7200, source="test", directory=str(tmp_path),
        timezone_name="Europe/Athens")
    _bar_frame().to_csv(bt.bars_path("XAUUSD", "M15"), index=False)

    first = bt.load_bars("XAUUSD", days=1, timeframe="M15", offline=True)
    assert first["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")
    meta = json.loads(Path(bt.bars_meta_path("XAUUSD", "M15")).read_text(
        encoding="utf-8"))
    assert meta["time_basis"] == "utc"
    assert meta["server_utc_offset_seconds"] == 7200

    second = bt.load_bars("XAUUSD", days=1, timeframe="M15", offline=True)
    assert second["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")


def test_legacy_signal_cache_is_migrated_once(tmp_path, monkeypatch):
    from research import backtest as bt

    monkeypatch.setattr(bt, "STATE", str(tmp_path))
    clock.save_server_offset_seconds(
        7200, source="test", directory=str(tmp_path),
        timezone_name="Europe/Athens")
    path = bt.signals_path("XAUUSD", "M15")
    with open(path, "wb") as handle:
        pickle.dump({"df": _bar_frame(), "agents": [], "votes": None,
                     "confs": None, "timeframe": "M15"}, handle)

    first = bt.load_signals("XAUUSD", "M15")
    assert first["df"]["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")
    assert first["time_basis"] == "utc"

    second = bt.load_signals("XAUUSD", "M15")
    assert second["df"]["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")


def test_live_fetch_converts_integer_server_epochs(tmp_path, monkeypatch):
    from research import backtest as bt

    monkeypatch.setattr(bt, "STATE", str(tmp_path))
    clock.save_server_offset_seconds(
        7200, source="test", directory=str(tmp_path),
        timezone_name="Europe/Athens")
    base = _epoch(2026, 1, 5, 0, 0)
    rows = [{
        "time": base + i * 900, "open": 1.0, "high": 2.0, "low": 0.5,
        "close": 1.5, "spread": 10.0, "tick_volume": 1.0,
    } for i in range(800)]

    class FakeMT5:
        TIMEFRAME_M15 = 15

        @staticmethod
        def initialize():
            return True

        @staticmethod
        def shutdown():
            pass

        @staticmethod
        def last_error():
            return (0, "ok")

        @staticmethod
        def copy_rates_from_pos(symbol, timeframe, start, count):
            return rows

    monkeypatch.setitem(sys.modules, "MetaTrader5", FakeMT5)
    first = bt.load_bars("XAUUSD", days=1, timeframe="M15", force=True)
    assert first["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")
    assert first["time"].iloc[-1] == pd.Timestamp("2026-01-13 05:45")

    cached = bt.load_bars("XAUUSD", days=1, timeframe="M15", offline=True)
    assert cached["time"].iloc[0] == pd.Timestamp("2026-01-04 22:00")
    assert cached["time"].iloc[-1] == pd.Timestamp("2026-01-13 05:45")


# ------------------------------------------------------------ cross-language
def _mql_session_table(source: str) -> dict[int, str]:
    body = source.split("int SessionFromHour", 1)[1]
    pairs = re.findall(
        r"if\(hour >= (\d+) && hour < (\d+)\)\s*return (TA_SESSION_[A-Z]+);",
        body)
    if not pairs:
        raise AssertionError("could not parse SessionFromHour boundaries")
    out: dict[int, str] = {}
    names = {
        "TA_SESSION_ASIA": "asia",
        "TA_SESSION_LONDON": "london",
        "TA_SESSION_OVERLAP": "overlap",
        "TA_SESSION_NEWYORK": "newyork",
        "TA_SESSION_OFF": "off",
    }
    for hour in range(24):
        label = "off"
        for low, high, name in pairs:
            if int(low) <= hour < int(high):
                label = names[name]
                break
        out[hour] = label
    return out


def test_ea_and_python_use_the_same_session_thresholds():
    features = (ROOT / "mql5" / "Include" / "TradingAgents" /
                "Features.mqh").read_text(encoding="utf-8")
    ea = (ROOT / "mql5" / "Experts" / "TradingAgents" /
          "TradingAgentsEA.mq5").read_text(encoding="utf-8")
    manager = (ROOT / "mql5" / "Include" / "TradingAgents" /
               "TradeManager.mqh").read_text(encoding="utf-8")

    assert _mql_session_table(features) == {
        hour: _session_label(hour) for hour in range(24)}
    # Both the feature session and the live gate must convert server -> UTC.
    assert "ServerToUtcSeconds(bar.time)" in features
    assert "bar.time + (long)m_utc_offset" not in features
    assert "g_features.UtcNowSeconds()" in ea
    assert "(long)value - (long)utc_offset" in manager
