"""Runner V2 wiring: operator flags, causal features and one governed entry."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import runner as runner_mod
from core.models import Candle, TradePlan
from core.risk_governor import RiskGovernor
from core.strategy_pipeline import PipelineDecision
from runner import TradingAgentRunner
from strategies.base import StrategySignal

BAR = 1_700_000_000.0


def _cfg(tmp_path):
    return {
        "trading": {"timeframe": "M15", "symbols": ["XAUUSD"], "magic": 1},
        "risk": {"governor_state_file":
                 str(tmp_path / "state" / "governor_state.json")},
        "risk_profile": "standard",
        "market": {},
    }


def _runner(tmp_path) -> TradingAgentRunner:
    obj = object.__new__(TradingAgentRunner)
    obj.cfg = _cfg(tmp_path)
    obj.dry_run = False
    obj.governor = RiskGovernor(obj.cfg)
    obj.notify = SimpleNamespace(trade=lambda *a, **k: None)
    return obj


def _bars(n=320):
    out = []
    price = 2000.0
    for i in range(n):
        price += 0.5 if i % 3 else -0.2
        out.append(Candle(BAR + i * 900, price, price + 1.2,
                          price - 1.1, price + 0.1, 100 + i))
    return out


def _info():
    return {"point": 0.01, "digits": 2, "stops_level": 10,
            "trade_contract_size": 100.0, "trade_tick_size": 0.01,
            "trade_tick_value": 1.0, "volume_step": 0.01,
            "volume_min": 0.01, "volume_max": 100.0}


def test_emergency_flag_halts_and_resume_clears(tmp_path):
    obj = _runner(tmp_path)
    folder = tmp_path / "state"
    folder.mkdir(parents=True)
    (folder / "emergency_stop.flg").write_text("operator halt", encoding="utf-8")

    obj._poll_control_flags()

    state = obj.governor.status()
    assert state["emergency"] is True
    assert state["emergency_reason"] == "operator halt"
    assert not (folder / "emergency_stop.flg").exists()

    (folder / "emergency_resume.flg").write_text("", encoding="utf-8")
    obj._poll_control_flags()
    assert obj.governor.status()["emergency"] is False
    assert not (folder / "emergency_resume.flg").exists()


def test_governor_halt_covers_emergency_and_lockout(tmp_path):
    obj = _runner(tmp_path)
    assert obj._governor_halt() == ""
    obj.governor.emergency_stop("ops halt")
    assert "emergency" in obj._governor_halt()
    obj.governor.resume()
    for _ in range(3):
        obj.governor.note_result(net_pnl=-10.0)
    assert "lockout" in obj._governor_halt()


def test_journal_sync_feeds_a_closed_loss_to_the_governor(tmp_path):
    obj = _runner(tmp_path)
    obj.journal = SimpleNamespace(
        observe=lambda position, price: None,
        open_trades=lambda: [{"position_id": 1}],
        sync=lambda positions: {
            "open": 1, "closed": 1, "unresolved": 0,
            "closed_rows": [{"position_id": 1, "net_pnl": -50.0,
                             "r_multiple": -1.0, "exit_reason": "stop"}]})

    obj._journal_sync([])

    status = obj.governor.status()
    assert status["loss_streak"] == 1


def test_strategy_frame_excludes_the_forming_bar(tmp_path):
    obj = _runner(tmp_path)
    frame = obj._strategy_frame(_bars())
    assert len(frame) == 319
    assert {"time", "atr", "session", "adx", "close"} <= set(frame.columns)
    assert frame["time"].is_monotonic_increasing
    assert int(frame["time"].iloc[0]) == int(BAR)


def test_v2_cycle_places_one_journaled_trade(tmp_path, monkeypatch):
    obj = _runner(tmp_path)
    bar_time = BAR + 319 * 900
    signal = StrategySignal(
        strategy="smc", symbol="XAUUSD", timeframe="M15", direction=1,
        entry=2000.0, stop=1995.0, target=2010.0, rr=2.0, confidence=0.8,
        expires_at=bar_time + 3600, setup_id="setup-1", bar_time=bar_time,
        regime="trend", session="london")
    plan = TradePlan(
        symbol="XAUUSD", action="buy", direction=1, volume=0.5,
        sl=1995.0, tp=2010.0, entry_hint=2000.0, strategy="smc",
        setup_id="setup-1", reason="smc setup")
    decision = PipelineDecision(action="trade", signal=signal, plan=plan)
    journaled = []
    noted = []

    position = SimpleNamespace(
        ticket=42, symbol="XAUUSD", type=0, price_open=2000.0, volume=0.5,
        sl=1995.0, tp=2010.0, time=bar_time)
    obj.pipeline = SimpleNamespace(
        decide=lambda *a, **k: decision,
        note_entry=lambda sig, when: noted.append((sig.setup_id, when)))
    obj.client = SimpleNamespace(prepare=lambda symbol: None)
    obj.news = SimpleNamespace(impacted=lambda symbol: (False, ""))
    obj.risk = SimpleNamespace(
        pre_trade_gate=lambda *a: SimpleNamespace(ok=True, reason=""),
        note_entry=lambda symbol: noted.append(("risk", symbol)))
    obj.executor = SimpleNamespace(
        place=lambda p: True, last_order={"detail": "filled"},
        bot_positions=lambda symbol=None: [position])
    obj.journal = SimpleNamespace(
        open_trades=lambda: [],
        record_entry=lambda plan, pos, **k: journaled.append((plan, pos, k)))
    obj._eval = lambda *a, **k: None
    obj._record = lambda *a, **k: None
    monkeypatch.setattr(runner_mod.MT5Client, "symbol_settings",
                        staticmethod(lambda info: _info()))

    ctx = SimpleNamespace(bid=1999.9, ask=2000.0, point=0.01, digits=2,
                          spread_points=20.0)
    quote = SimpleNamespace(spread_points=20.0)
    account = SimpleNamespace(equity=100_000.0, balance=100_000.0,
                              free_margin=100_000.0, margin_level=500.0,
                              trade_allowed=True)
    report: dict = {}

    result = obj._v2_cycle("XAUUSD", ctx, _bars(), account, [], quote, 5.0,
                           bar_time, report, SimpleNamespace(direction=1))

    assert result["action"] == "buy"
    assert result["v2"]["action"] == "trade"
    assert result["plan"] == {"volume": 0.5, "sl": 1995.0, "tp": 2010.0}
    assert len(journaled) == 1 and journaled[0][1].ticket == 42
    assert ("setup-1", bar_time) in noted
    assert ("risk", "XAUUSD") in noted


def test_v2_cycle_never_reaches_the_executor_when_gate_blocks(tmp_path):
    obj = _runner(tmp_path)
    placed = []
    obj.pipeline = SimpleNamespace(decide=lambda *a, **k: pytest.fail(
        "pipeline must not run when the pre-trade gate blocks"))
    obj.client = SimpleNamespace(prepare=lambda symbol: None)
    obj.news = SimpleNamespace(impacted=lambda symbol: (False, ""))
    obj.risk = SimpleNamespace(
        pre_trade_gate=lambda *a: SimpleNamespace(ok=False, reason="spread"),
        note_entry=lambda symbol: None)
    obj.executor = SimpleNamespace(place=lambda p: placed.append(p))
    obj.journal = SimpleNamespace(open_trades=lambda: [])
    obj._eval = lambda *a, **k: None
    obj._record = lambda *a, **k: None

    ctx = SimpleNamespace(bid=1999.9, ask=2000.0, point=0.01, digits=2,
                          spread_points=20.0)
    report: dict = {}
    result = obj._v2_cycle("XAUUSD", ctx, _bars(), SimpleNamespace(), [],
                           SimpleNamespace(spread_points=20.0), 5.0, BAR + 1,
                           report, SimpleNamespace(direction=0))
    assert result["action"] == "blocked"
    assert result["why"] == "spread"
    assert placed == []
