"""Funded-profile safety: caps, gate, guardian and account scoping."""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from agents.risk_agent import RiskAgent
from core.config_schema import ConfigError, validate_config
from core.funded_preflight import (
    FundedGateError,
    check_funded_gate,
    current_code_digest,
    load_trials,
    require_funded_gate,
)
from core.models import AccountSnapshot, Consensus, MarketContext
from core.risk_profile import (
    FUNDED_CAPS,
    apply_profile,
    describe,
    is_funded,
    normalize_profile,
    profile_summary,
)
from core.state_store import StateStore
from execution.guardian import Guardian

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _example() -> dict:
    with open(os.path.join(ROOT, "config.example.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _funded_cfg(**risk) -> dict:
    cfg = {"risk": {"profile": "funded", **risk}}
    return cfg


def _write_trials(tmp_path, *records) -> str:
    path = tmp_path / "trials.jsonl"
    path.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return str(path)


def _pass_trial(trial_id: str = "t1", **extra) -> dict:
    """A pass on the source tree that is running right now."""
    return {"trial_id": trial_id, "decision": "pass",
            "code_digest": current_code_digest(), **extra}


class FakeClient:
    def __init__(self, equity: float, login: int = 1, daily: float = 0.0,
                 balance: float | None = None):
        self.equity = equity
        self.balance = equity if balance is None else balance
        self.login = login
        self.daily = daily

    def account(self) -> AccountSnapshot:
        return AccountSnapshot(login=self.login, balance=self.balance,
                               equity=self.equity, trade_mode=2)

    def daily_bot_profit(self, magic: int) -> float:
        return self.daily


# ------------------------------------------------------------------ profiles
def test_default_profile_is_standard_and_unchanged():
    cfg = {"risk": {"risk_percent_per_trade": 0.5}}
    apply_profile(cfg)
    assert cfg["risk"]["profile"] == "standard"
    assert cfg["risk"]["risk_percent_per_trade"] == 0.5
    assert not is_funded(cfg)


def test_funded_caps_tighten_optimistic_config():
    cfg = _funded_cfg(risk_percent_per_trade=5.0,
                      max_notional_leverage_per_position=100.0,
                      max_positions=50,
                      max_open_same_symbol=20,
                      max_daily_loss_percent=90.0,
                      max_equity_drawdown_percent=90.0)
    apply_profile(cfg)
    for key, cap in FUNDED_CAPS.items():
        assert cfg["risk"][key] == cap, key


def test_funded_keeps_stricter_values():
    cfg = _funded_cfg(risk_percent_per_trade=0.1,
                      max_notional_leverage_per_position=0.5,
                      max_positions=1,
                      max_open_same_symbol=1,
                      max_daily_loss_percent=1.0,
                      max_equity_drawdown_percent=3.0)
    apply_profile(cfg)
    assert cfg["risk"]["risk_percent_per_trade"] == 0.1
    assert cfg["risk"]["max_notional_leverage_per_position"] == 0.5
    assert cfg["risk"]["max_daily_loss_percent"] == 1.0
    assert cfg["risk"]["max_equity_drawdown_percent"] == 3.0


def test_funded_re_enables_disabled_guards():
    cfg = _funded_cfg(max_notional_leverage_per_position=0,
                      max_daily_loss_percent=0,
                      max_equity_drawdown_percent=0)
    apply_profile(cfg)
    assert cfg["risk"]["max_notional_leverage_per_position"] == 1.0
    assert cfg["risk"]["max_daily_loss_percent"] == 2.0
    assert cfg["risk"]["max_equity_drawdown_percent"] == 5.0


def test_profile_override_wins_and_is_normalised():
    cfg = {"risk": {"profile": "standard"}}
    apply_profile(cfg, "FUNDED")
    assert cfg["risk"]["profile"] == "funded"


def test_unknown_profile_is_rejected():
    with pytest.raises(ValueError):
        normalize_profile("prop")
    cfg = _example()
    cfg["risk"]["profile"] = "prop"
    with pytest.raises(ConfigError):
        validate_config(cfg)


def test_validate_config_applies_funded_caps():
    cfg = copy.deepcopy(_example())
    cfg["risk"].update({"profile": "funded",
                        "risk_percent_per_trade": 4.0,
                        "max_notional_leverage_per_position": 20.0,
                        "max_positions": 10,
                        "max_daily_loss_percent": 40.0,
                        "max_equity_drawdown_percent": 40.0})
    validated = validate_config(cfg)
    assert validated["risk"]["profile"] == "funded"
    assert validated["risk"]["risk_percent_per_trade"] == 0.25
    assert validated["risk"]["max_notional_leverage_per_position"] == 1.0
    assert validated["risk"]["max_positions"] == 2
    assert validated["risk"]["max_daily_loss_percent"] == 2.0
    assert validated["risk"]["max_equity_drawdown_percent"] == 5.0


def test_standard_example_is_valid_and_reports_standard():
    cfg = validate_config(_example())
    assert profile_summary(cfg)["funded"] is False
    assert describe(cfg).startswith("standard")


def test_funded_describe_mentions_every_hard_cap():
    cfg = _funded_cfg()
    apply_profile(cfg)
    text = describe(cfg)
    assert "FUNDED" in text
    assert "0.25%/trade" in text
    assert "1.0x notional" in text
    assert "2.0% daily" in text
    assert "5.0% max DD" in text


# ------------------------------------------------------------------- sizing
class SizingClient:
    info = SimpleNamespace(
        volume_min=0.01, volume_max=50.0, volume_step=0.01,
        trade_contract_size=100.0, trade_tick_value=1.0, trade_tick_size=0.01,
        point=0.01, digits=2, trade_stops_level=0, trade_freeze_level=0,
        trade_mode=4, filling_mode=1)

    def prepare(self, symbol):
        return self.info

    def tick(self, symbol):
        return SimpleNamespace(bid=2000.0, ask=2000.2)

    def profit_if_closed(self, symbol, side, volume, price_open, price_close):
        sign = 1 if side == "buy" else -1
        return sign * (price_close - price_open) * 100.0 * volume

    def margin_required(self, symbol, side, volume, price):
        return 0.0


def _plan_with_profile(profile: str) -> tuple[float, str]:
    cfg = {
        "trading": {},
        "agents": {"atr_sl_mult": 1.5, "atr_tp_mult": 3.0},
        "risk": {
            "profile": profile,
            "fixed_lot": 0.0,
            "risk_percent_per_trade": 0.5,
            "max_notional_leverage_per_position": 2.5,
            "max_positions": 2,
            "max_open_same_symbol": 1,
            "max_daily_loss_percent": 3.0,
            "max_equity_drawdown_percent": 15.0,
        },
    }
    agent = RiskAgent(cfg, SizingClient())
    ctx = MarketContext(symbol="XAUUSD", timeframe="M15", bid=2000.0,
                        ask=2000.2, point=0.01, digits=2, atr=2.0)
    account = AccountSnapshot(equity=100_000.0, balance=100_000.0,
                              free_margin=100_000.0)
    plan = agent.build_plan(ctx, None, cfg["agents"],
                            Consensus(direction=1, strength=0.6,
                                      confidence=0.7),
                            account, atr=2.0)
    return plan.volume, agent.last_sizing_note


def test_funded_notional_cap_binds_before_the_risk_budget():
    standard, _ = _plan_with_profile("standard")
    funded, note = _plan_with_profile("funded")
    # Standard: 0.5% of 100k / $300 per lot = 1.66 lots, capped by 2.5x
    # notional ($250k / $200k per lot); the float floor lands on 1.24.
    assert standard == pytest.approx(1.24)
    # Funded: 0.25% / $300 = 0.83 lots, but 1.0x notional caps at 0.49-0.50.
    assert funded == pytest.approx(0.49, abs=0.01)
    assert funded < standard
    assert "leverage cap" in note


# ------------------------------------------------------------------- gate
def _gate_cfg(**risk) -> dict:
    return {"risk": {"profile": "funded", "funded_starting_balance": 100_000.0,
                     **risk}}


def test_gate_is_a_noop_for_standard_profile():
    report = check_funded_gate({"risk": {"profile": "standard"}},
                               AccountSnapshot(login=1, trade_mode=2))
    assert report["funded"] is False
    assert report["ok"] is True


def test_gate_is_skipped_for_dry_runs():
    report = check_funded_gate(_gate_cfg(), AccountSnapshot(login=1, trade_mode=2),
                               live=False)
    assert report["ok"] is True
    assert report["skipped"] == "dry-run"


def test_gate_refuses_funded_live_without_trial_or_baseline():
    report = check_funded_gate({"risk": {"profile": "funded"}},
                               AccountSnapshot(login=1, trade_mode=2))
    assert report["ok"] is False
    joined = " ".join(report["reasons"])
    assert "funded_starting_balance" in joined
    assert "funded_validation_trial_id" in joined


def test_gate_refuses_demo_account_and_login_mismatch(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_account_login=999, funded_validation_trial_id="t1")
    report = check_funded_gate(cfg, AccountSnapshot(login=111, trade_mode=0),
                               trials_path=trials)
    assert report["ok"] is False
    joined = " ".join(report["reasons"])
    assert "DEMO" in joined
    assert "does not match" in joined


def test_gate_refuses_failed_trial(tmp_path):
    trials = _write_trials(tmp_path, {"trial_id": "t1", "decision": "fail"})
    report = check_funded_gate(_gate_cfg(funded_validation_trial_id="t1"),
                               AccountSnapshot(login=1, trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "not 'pass'" in " ".join(report["reasons"])


def test_gate_refuses_unknown_trial(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial("other"))
    report = check_funded_gate(_gate_cfg(funded_validation_trial_id="t1"),
                               AccountSnapshot(login=1, trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "not in the registry" in " ".join(report["reasons"])


def test_gate_passes_with_pin_baseline_and_passed_trial(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1")
    report = check_funded_gate(cfg, AccountSnapshot(login=123, trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is True
    assert report["trial_decision"] == "pass"


def test_gate_refuses_a_pass_recorded_for_different_code(tmp_path):
    trials = _write_trials(tmp_path, {"trial_id": "t1", "decision": "pass",
                                      "code_digest": "0" * 64})
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1",
                    max_equity_drawdown_percent=5.0)
    report = check_funded_gate(cfg, AccountSnapshot(login=123, equity=100_000.0,
                                                    trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "different source tree" in " ".join(report["reasons"])


def test_gate_refuses_a_pass_without_a_code_digest(tmp_path):
    trials = _write_trials(tmp_path, {"trial_id": "t1", "decision": "pass"})
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1",
                    max_equity_drawdown_percent=5.0)
    report = check_funded_gate(cfg, AccountSnapshot(login=123, equity=100_000.0,
                                                    trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "no code_digest" in " ".join(report["reasons"])


def test_gate_accepts_the_dashboard_account_dict(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1")
    report = check_funded_gate(cfg, {"login": 123, "trade_mode": 2},
                               trials_path=trials)
    assert report["ok"] is True


def test_gate_refuses_missing_login_pin(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_validation_trial_id="t1",
                    max_equity_drawdown_percent=5.0)
    report = check_funded_gate(cfg, AccountSnapshot(login=123, equity=100_000.0,
                                                    trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "funded_account_login is required" in " ".join(report["reasons"])


def test_gate_refuses_equity_already_below_the_drawdown_floor(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1",
                    max_equity_drawdown_percent=5.0)
    report = check_funded_gate(cfg, AccountSnapshot(login=123, equity=94_999.0,
                                                    trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is False
    assert "drawdown floor 95000.00" in " ".join(report["reasons"])


def test_gate_allows_equity_exactly_at_the_drawdown_floor(tmp_path):
    trials = _write_trials(tmp_path, _pass_trial())
    cfg = _gate_cfg(funded_account_login=123,
                    funded_validation_trial_id="t1",
                    max_equity_drawdown_percent=5.0)
    report = check_funded_gate(cfg, AccountSnapshot(login=123, equity=95_000.0,
                                                    trade_mode=2),
                               trials_path=trials)
    assert report["ok"] is True


def test_require_gate_raises_with_actionable_message():
    with pytest.raises(FundedGateError) as exc:
        require_funded_gate(_gate_cfg(),
                            AccountSnapshot(login=1, trade_mode=2))
    assert "FUNDED LIVE GATE REFUSED" in str(exc.value)
    assert "0.00 lots" in str(exc.value)


def test_load_trials_ignores_bad_lines(tmp_path):
    path = tmp_path / "trials.jsonl"
    path.write_text('not json\n{"trial_id": "t1", "decision": "pass"}\n',
                    encoding="utf-8")
    assert set(load_trials(str(path))) == {"t1"}
    assert load_trials(str(tmp_path / "missing.jsonl")) == {}


# --------------------------------------------------------------- guardian
def _funded_risk(**over) -> dict:
    base = {"profile": "funded",
            "funded_starting_balance": 100_000.0,
            "max_daily_loss_percent": 2.0,
            "max_equity_drawdown_percent": 5.0}
    base.update(over)
    return base


def test_funded_guardian_uses_account_wide_daily_loss(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        # Floating loss: balance is still the day anchor, so the 2% budget
        # must count the mark-to-market loss even though daily_bot_profit
        # (magic-only) reports a small number.
        g = Guardian({"risk": _funded_risk()},
                     FakeClient(97_900.0, daily=-10.0, balance=100_000.0), store)
        g.magic = 1
        allowed, reason, flatten = g.check()
        assert allowed is False
        assert flatten is True
        assert "funded daily loss" in reason
    finally:
        store.close()


def test_funded_guardian_anchors_drawdown_to_starting_balance(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        g = Guardian({"risk": _funded_risk()}, FakeClient(94_900.0), store)
        g.magic = 1
        # Day-start is already below the baseline, so the daily budget is not
        # the reason: the 5% peak-drawdown rule must fire.
        g.day_start_equity = 95_000.0
        g._last_day = g.day_key()
        allowed, reason, flatten = g.check()
        assert allowed is False
        assert flatten is True
        assert "peak 100000.00" in reason
    finally:
        store.close()


def test_guardian_resets_day_state_when_account_changes(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        first = Guardian({"risk": {"max_daily_loss_percent": 3.0,
                                   "max_equity_drawdown_percent": 15.0}},
                         FakeClient(10_000.0, login=1, daily=-400.0), store)
        first.magic = 1
        assert first.check()[0] is False
        assert first.is_halted()[0]

        second = Guardian({"risk": {"max_daily_loss_percent": 3.0,
                                    "max_equity_drawdown_percent": 15.0}},
                          FakeClient(10_000.0, login=2, daily=0.0), store)
        second.magic = 1
        allowed, _, _ = second.check()
        assert allowed is True
        assert second.account_login == 2
        assert second.day_start_equity == 10_000.0
    finally:
        store.close()


def test_funded_day_boundary_uses_the_server_offset(monkeypatch):
    from market import clock as market_clock

    stamp = datetime(2026, 12, 11, 23, 30, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(market_clock, "load_server_offset_seconds",
                        lambda: 7200)
    g = Guardian({"risk": _funded_risk(funded_day_boundary="server")},
                 FakeClient(100_000.0), None)
    assert g.day_key(stamp) == "2026-12-12"

    h = Guardian({"risk": _funded_risk(funded_day_boundary="utc")},
                 FakeClient(100_000.0), None)
    assert h.day_key(stamp) == "2026-12-11"

    # Standard mode keeps the UTC boundary even if a stale server clock exists.
    s = Guardian({"risk": {"profile": "standard",
                           "max_daily_loss_percent": 3.0,
                           "max_equity_drawdown_percent": 15.0}},
                 FakeClient(100_000.0), None)
    assert s.day_key(stamp) == "2026-12-11"

    monkeypatch.setattr(market_clock, "load_server_offset_seconds",
                        lambda: None)
    assert g.day_key(stamp) == "2026-12-11"


def test_peak_equity_is_scoped_by_login(tmp_path):
    store = StateStore(str(tmp_path / "journal.sqlite"))
    try:
        store.equity(100.0, 100.0, 0.0, 0.0, login=1)
        store.equity(50.0, 50.0, 0.0, 0.0, login=2)
        assert store.peak_equity(1) == 100.0
        assert store.peak_equity(2) == 50.0
        assert store.peak_equity() == 100.0
    finally:
        store.close()
