"""Live arbitration extensions: allowlist, open setups, cooldowns, one cap."""
from __future__ import annotations

from strategies.arbiter import StrategyArbiter
from strategies.base import StrategySignal


def _signal(strategy="trend", setup_id="a", confidence=0.7, direction=1):
    return StrategySignal(
        strategy=strategy, symbol="XAUUSD", timeframe="M15",
        direction=direction, entry=100.0, stop=100.0 - direction,
        target=100.0 + 2.0 * direction, rr=2.0, confidence=confidence,
        expires_at=10_000.0, setup_id=setup_id)


def _cfg(**overrides):
    section = {"enabled": True, "min_confidence": 0.5, "min_rr": 0.8,
               "max_signals_per_bar": 2, "allow_opposite_directions": False,
               "weights": {name: 1.0 for name in
                           ("trend", "breakout", "smc", "momentum",
                            "mean_reversion")}}
    section.update(overrides)
    return {"strategies": section}


def test_engine_outside_the_live_allowlist_is_rejected():
    result = StrategyArbiter(_cfg()).arbitrate(
        [_signal("trend")], now=1.0, allowed_engines={"smc"})
    assert not result.selected
    assert "not live-approved" in result.rejected[0].reason


def test_engine_inside_the_allowlist_is_selected():
    result = StrategyArbiter(_cfg()).arbitrate(
        [_signal("smc")], now=1.0, allowed_engines={"smc"})
    assert [s.strategy for s in result.selected] == ["smc"]


def test_already_open_setup_is_rejected():
    result = StrategyArbiter(_cfg()).arbitrate(
        [_signal(setup_id="open-1")], now=1.0,
        open_setup_ids={"open-1"})
    assert not result.selected
    assert "already open" in result.rejected[0].reason


def test_cooldown_uses_string_or_tuple_keys():
    cfg = _cfg(cooldown_seconds=60)
    string_key = StrategyArbiter(cfg).arbitrate(
        [_signal()], now=100.0, last_entries={"trend|XAUUSD": 80.0})
    assert not string_key.selected
    assert "cooldown" in string_key.rejected[0].reason

    tuple_key = StrategyArbiter(cfg).arbitrate(
        [_signal()], now=100.0, last_entries={("trend", "XAUUSD"): 80.0})
    assert not tuple_key.selected

    expired = StrategyArbiter(cfg).arbitrate(
        [_signal()], now=200.0, last_entries={"trend|XAUUSD": 80.0})
    assert expired.selected


def test_max_signals_override_forces_one_decision():
    result = StrategyArbiter(_cfg()).arbitrate(
        [_signal("trend", "a", 0.9), _signal("breakout", "b", 0.8)],
        now=1.0, max_signals=1)
    assert len(result.selected) == 1
    assert any(r.reason == "per-bar signal cap" for r in result.rejected)
