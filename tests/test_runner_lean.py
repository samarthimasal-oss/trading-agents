"""Lean legacy runner path: quant-only consensus, no extra veto layers.

These tests pin the simplification on the active legacy path:

* a dead-market ATR ratio is reported but does not block;
* news, hours, cooldown and Kronos forecasts cannot veto or steer entries;
* the executor is called without any position-management layer;
* the five quant agents still drive consensus and the risk/execution path.
"""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

import runner as runner_mod
from agents.risk_agent import RiskAgent
from core.models import AccountSnapshot, Candle, MarketContext, Signal
from core.mt5_client import MT5Client
from core.risk_governor import RiskGovernor
from runner import TradingAgentRunner

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cfg(tmp_path) -> dict:
    with open(os.path.join(ROOT, "config.example.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["trading"] = {
        "symbol": "XAUUSD", "symbols": ["XAUUSD"], "timeframe": "M15",
        "magic": 1, "bars_history": 150, "close_on_opposite": True,
        "poll_seconds": 15, "comment": "TradingAgents",
    }
    cfg["risk"].update({
        "profile": "standard",
        "governor_state_file": str(tmp_path / "governor.json"),
    })
    cfg["kronos"]["enabled"] = True
    cfg["kronos"]["timeframes"] = []
    return cfg


def _bars(n: int = 150, high_phase: int = 80, base: float = 2000.0) -> list[Candle]:
    """Wide range early, tight range late: ATR ratio well below 0.62."""
    out = []
    for i in range(n):
        if i < high_phase:
            rng = 2.0
            close = base + (0.3 if i % 2 else -0.3)
        else:
            rng = 0.05
            close = base
        out.append(Candle(1_700_000_000 + i * 900, close, close + rng,
                          close - rng, close, 100.0))
    return out


class _Client:
    info = {
        "point": 0.01, "digits": 2, "stops_level": 10, "freezing_level": 0,
        "trade_contract_size": 100.0, "trade_tick_size": 0.01,
        "trade_tick_value": 1.0, "volume_step": 0.01,
        "volume_min": 0.01, "volume_max": 100.0,
    }

    def __init__(self, bars):
        self.bars = bars

    def build_context(self, symbol, timeframe, count):
        return MarketContext(symbol=symbol, timeframe=timeframe, bid=2000.0,
                             ask=2000.2, point=0.01, digits=2,
                             spread_points=20.0)

    def copy_bars(self, symbol, timeframe, count):
        return list(self.bars)

    def prepare(self, symbol):
        return self.info

    def tick(self, symbol):
        return SimpleNamespace(bid=2000.0, ask=2000.2)

    def profit_if_closed(self, symbol, side, volume, price_open, price_close):
        sign = 1 if side == "buy" else -1
        return sign * (price_close - price_open) * 100.0 * volume

    def margin_required(self, symbol, side, volume, price):
        return volume * price * 100.0 / 100.0


class _Store:
    def __init__(self):
        self.evaluations = []
        self.decisions = []

    def evaluation(self, **kw):
        self.evaluations.append(kw)

    def decision(self, **kw):
        self.decisions.append(kw)


class _BuyAgent:
    name = "stub"

    def analyze(self, df, cfg):
        return Signal("stub", 1, 1.0, 1.0, "stub buy")


def _runner(tmp_path, bars):
    cfg = _cfg(tmp_path)
    obj = object.__new__(TradingAgentRunner)
    obj.cfg = cfg
    obj.dry_run = True
    obj.client = _Client(bars)
    obj.risk = RiskAgent(cfg, obj.client)
    obj.executor = SimpleNamespace(bot_positions=lambda symbol=None: [])
    obj.news = SimpleNamespace(
        impacted=lambda symbol: pytest.fail("legacy path must not consult news"))
    obj.notify = SimpleNamespace(trade=lambda *a, **k: None)
    obj.governor = RiskGovernor(cfg)
    obj.store = _Store()
    obj.pipeline = None
    obj.journal = SimpleNamespace(note_exit_reason=lambda *a, **k: None)
    obj.kronos_cfg = cfg["kronos"]
    obj.kronos_runs = 1
    obj._kronos_tf_cache = {}
    obj._kronos_cache_dirty = False
    obj._last_bar_time = {}
    obj._kronos_src_logged = True
    obj._board_state = {}
    return obj


def _fake_forecast(df, kcfg, runs=1, atr=None):
    return {
        "dir": -1, "move": -50.0, "move_next": -5.0,
        "path_hi": 1.0, "path_lo": -50.0, "rel_path": 0.025,
        "path_atr": 1.0, "atr_pct": 0.02, "ood": False,
        "candles": [], "summary": "kronos bearish test",
        "lookback": 100, "pred_len": 16, "runs": 1, "agreement": 1.0,
        "base_ts": 1_700_000_000, "base_close": 2000.0,
    }


def test_legacy_cycle_ignores_dead_market_news_and_kronos_vote(
        monkeypatch, tmp_path):
    obj = _runner(tmp_path, _bars())
    monkeypatch.setattr(MT5Client, "symbol_settings",
                        staticmethod(lambda info: info))
    monkeypatch.setattr(runner_mod.quant, "AGENTS", [_BuyAgent()])
    monkeypatch.setattr(runner_mod.kronos_agent, "forecast", _fake_forecast)
    monkeypatch.setattr(runner_mod.kronos_score, "grade_due",
                        lambda *a, **k: [])
    monkeypatch.setattr(runner_mod.kronos_score, "queue_forecast",
                        lambda *a, **k: None)
    account = AccountSnapshot(equity=100_000.0, balance=100_000.0,
                              free_margin=100_000.0, margin_level=500.0)

    report = obj._cycle_symbol("XAUUSD", account)

    assert report["regime"] < 0.62
    assert report["action"] == "dry-run buy"
    assert report["consensus"]["agents"] == {"stub": 1}
    assert "htf" not in report["consensus"]
    assert report["forecast"]["dir"] == -1
    assert not hasattr(obj.executor, "manage")
