"""V2 pipeline: one governed decision from promoted strategies."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd

from core.ai_veto import AIVetoResult
from core.risk_governor import RiskGovernor
from core.strategy_pipeline import StrategyPipeline
from strategies.arbiter import StrategyArbiter
from strategies.base import StrategyContext, StrategySignal


class FakeStrategy:
    enabled = True

    def __init__(self, name="trend", direction=1, confidence=0.8,
                 setup_id="setup-1"):
        self.name = name
        self.direction = direction
        self.confidence = confidence
        self.setup_id = setup_id
        self.calls = 0

    def evaluate(self, ctx):
        self.calls += 1
        risk = 1.0
        entry = 100.0
        return [StrategySignal(
            strategy=self.name, symbol="XAUUSD", timeframe="M15",
            direction=self.direction, entry=entry,
            stop=entry - self.direction * risk,
            target=entry + self.direction * 2.0,
            rr=2.0, confidence=self.confidence,
            expires_at=10_000.0, setup_id=self.setup_id,
            regime="trend", session="london", bar_time=1000.0)]


class FakeRisk:
    def size_position(self, ctx, info, equity, atr, *, sl_distance=None,
                      entry=None, side=1, free_margin=None):
        return 0.50

    def risk_amount(self, symbol, side, volume, entry, sl, info=None):
        return 500.0

    @staticmethod
    def round_volume(volume, info):
        return round(float(volume), 2)


class FakeAI:
    def __init__(self, allowed=True, probability=0.8, reason="ok"):
        self.result = AIVetoResult(allowed, probability, 0.6, reason, "test")

    def evaluate(self, features):
        return self.result


def _cfg(**strategies):
    section = {"enabled": True, "min_confidence": 0.5, "min_rr": 0.8,
               "max_signals_per_bar": 1, "allow_opposite_directions": False,
               "cooldown_seconds": strategies.pop("cooldown_seconds", 0),
               "weights": {name: 1.0 for name in
                           ("trend", "breakout", "smc", "momentum",
                            "mean_reversion")}}
    section.update(strategies)
    return {"strategies": section,
            "risk": {"risk_percent_per_trade": 1.0,
                     "max_daily_loss_percent": 3.0,
                     "max_equity_drawdown_percent": 8.0,
                     "max_positions": 3, "max_open_same_symbol": 1,
                     "max_notional_leverage_per_position": 1.0,
                     "max_gross_leverage": 2.0,
                     "max_daily_trades": 8, "max_loss_streak": 3,
                     "max_spread_points": 50, "min_rr": 1.2}}


def _frame():
    return pd.DataFrame([
        {"time": 1000.0, "open": 100.0, "high": 101.0, "low": 99.0,
         "close": 100.0, "atr": 1.0, "session": "london", "adx": 25.0},
    ])


def _ctx():
    return StrategyContext("XAUUSD", "M15", _frame(), point=0.01,
                           digits=2, spread_points=20)


def _info():
    return {"point": 0.01, "digits": 2, "volume_step": 0.01,
            "volume_min": 0.01, "volume_max": 100.0, "stops_level": 10,
            "trade_contract_size": 100.0, "trade_tick_size": 0.01,
            "trade_tick_value": 1.0}


def _account():
    return SimpleNamespace(equity=100_000.0, balance=100_000.0,
                           free_margin=100_000.0, margin_level=500.0,
                           trade_allowed=True)


def _quote():
    return SimpleNamespace(bid=99.99, ask=100.0, spread_points=20.0)


def _pipeline(tmp_path, approved=("trend",), strategies=None, ai=None,
              status_path=None, current_digest=None, **cfg):
    config = _cfg(**cfg)
    return StrategyPipeline(
        config, strategies=strategies or {"trend": FakeStrategy()},
        arbiter=StrategyArbiter(config), risk=FakeRisk(),
        governor=RiskGovernor(config, str(tmp_path / "g.json")),
        ai_veto=ai, approved=approved, status_path=status_path,
        current_digest=current_digest)


def _decide(pipe, **kwargs):
    values = dict(account=_account(), positions=[], quote=_quote(),
                  atr=1.0, info=_info(), now=1000.0)
    values.update(kwargs)
    return pipe.decide(_ctx(), **values)


def test_no_promoted_engine_is_flat(tmp_path):
    pipe = _pipeline(tmp_path, approved=set())
    decision = _decide(pipe)
    assert decision.action == "flat"
    assert "no proposals" in decision.reasons[-1]


def test_happy_path_produces_one_attributed_plan(tmp_path):
    strategy = FakeStrategy()
    pipe = _pipeline(tmp_path, strategies={"trend": strategy})
    decision = _decide(pipe)
    assert strategy.calls == 1
    assert decision.action == "trade"
    assert decision.plan.strategy == "trend"
    assert decision.plan.setup_id == "setup-1"
    assert decision.plan.volume == 0.5
    assert decision.governor.approved
    assert decision.ai is None


def test_ai_veto_stops_the_trade(tmp_path):
    pipe = _pipeline(tmp_path, ai=FakeAI(False, 0.2, "p too low"))
    decision = _decide(pipe)
    assert decision.action == "flat"
    assert any("AI veto" in reason for reason in decision.reasons)


def test_governor_rejection_stops_the_trade(tmp_path):
    pipe = _pipeline(tmp_path)
    pipe.governor.emergency_stop("operator", now=1000.0)
    decision = _decide(pipe)
    assert decision.action == "flat"
    assert any("emergency" in reason for reason in decision.reasons)


def test_conflicting_strategies_yield_one_decision(tmp_path):
    strategies = {"trend": FakeStrategy("trend", 1, 0.9, "long"),
                  "breakout": FakeStrategy("breakout", -1, 0.8, "short")}
    pipe = _pipeline(tmp_path, approved=("trend", "breakout"),
                     strategies=strategies)
    decision = _decide(pipe)
    assert decision.action == "trade"
    assert len(decision.arbitration.selected) == 1
    assert any("opposite direction" in r.reason
               for r in decision.arbitration.rejected)


def test_cooldown_blocks_the_next_bar(tmp_path):
    pipe = _pipeline(tmp_path, cooldown_seconds=60)
    first = _decide(pipe)
    assert first.action == "trade"
    pipe.note_entry(first.signal, 1000.0)
    second = _decide(pipe)
    assert second.action == "flat"
    assert any("cooldown" in reason for reason in second.reasons)


def test_open_setup_is_not_duplicated(tmp_path):
    pipe = _pipeline(tmp_path)
    decision = _decide(pipe, open_setup_ids={"setup-1"})
    assert decision.action == "flat"
    assert any("already open" in reason for reason in decision.reasons)


def test_promotion_digest_is_required_for_pipeline_approval(tmp_path):
    status = tmp_path / "status.json"
    status.write_text(json.dumps({
        "engines": {"trend": {
            "decision": "pass", "live": True, "trial_id": "T-1",
            "code_digest": "abc", "note": ""}}}), encoding="utf-8")
    config = _cfg()
    config["strategies"]["live_engines"] = ["trend"]
    ok = StrategyPipeline(
        config, strategies={"trend": FakeStrategy()},
        arbiter=StrategyArbiter(config), risk=FakeRisk(),
        governor=RiskGovernor(config, str(tmp_path / "g.json")),
        status_path=str(status), current_digest="abc")
    assert ok.approved == {"trend"}
    bad = StrategyPipeline(
        config, strategies={"trend": FakeStrategy()},
        arbiter=StrategyArbiter(config), risk=FakeRisk(),
        governor=RiskGovernor(config, str(tmp_path / "g2.json")),
        status_path=str(status), current_digest="different")
    assert bad.approved == set()
