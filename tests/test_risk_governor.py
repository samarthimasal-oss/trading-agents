"""Governor: final pre-trade authority, sticky lockouts and scaling."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import governor_status
from core.models import TradePlan
from core.risk_governor import RiskGovernor, resolve_state_path

NOW = 1_800_000_000.0


def _cfg(**risk):
    base = {
        "risk_percent_per_trade": 1.0,
        "max_daily_loss_percent": 3.0,
        "max_equity_drawdown_percent": 8.0,
        "max_positions": 3,
        "max_open_same_symbol": 1,
        "max_notional_leverage_per_position": 1.0,
        "max_gross_leverage": 2.0,
        "max_daily_trades": 8,
        "max_loss_streak": 3,
        "loss_streak_cooldown_hours": 12,
        "soft_loss_streak": 2,
        "soft_loss_scale": 0.5,
        "max_entry_slippage_atr": 0.35,
        "min_stop_atr": 0.15,
        "max_stop_atr": 4.0,
        "min_rr": 1.2,
        "min_margin_level": 150,
        "max_spread_points": 50,
        "min_gap_seconds_between_same_symbol_trades": 0,
        "min_scale": 0.25,
    }
    base.update(risk)
    return {"risk": base}


def _gov(tmp_path, **risk):
    return RiskGovernor(_cfg(**risk), str(tmp_path / "g.json"),
                        clock=lambda: NOW)


def _account(equity=100_000.0, balance=100_000.0, margin_level=500.0,
             trade_allowed=True):
    return SimpleNamespace(equity=equity, balance=balance,
                           margin_level=margin_level,
                           trade_allowed=trade_allowed)


def _plan(**overrides):
    values = dict(symbol="XAUUSD", action="buy", direction=1, volume=0.50,
                  sl=99.0, tp=103.0, entry_hint=100.0, setup_id="setup-a")
    values.update(overrides)
    return TradePlan(**values)


def _quote(spread=20.0):
    return SimpleNamespace(spread_points=spread, bid=99.99, ask=100.0)


def _eval(gov, account=None, plan=None, **kwargs):
    values = dict(account=account or _account(), positions=[],
                  plan=plan or _plan(), quote=_quote(), atr=1.0,
                  entry_price=100.0, risk_amount=500.0,
                  open_notional_usd=0.0, new_notional_usd=50_000.0,
                  now=NOW)
    values.update(kwargs)
    return gov.evaluate(**values)


def test_relative_state_file_is_anchored_to_the_repo(tmp_path):
    root = Path(__file__).resolve().parents[1]
    expected = root / "state" / "relative_governor_test.json"

    gov = RiskGovernor({"risk": {"governor_state_file":
                                 "state/relative_governor_test.json"}},
                       clock=lambda: NOW)
    assert os.path.isabs(gov.state_file)
    assert Path(gov.state_file) == expected
    assert Path(resolve_state_path("state/x.json")) == root / "state" / "x.json"
    resolved = governor_status.resolve_state_file(
        {"risk": {"governor_state_file": "state/y.json"}})
    assert Path(resolved) == root / "state" / "y.json"


def test_clean_setup_is_approved(tmp_path):
    decision = _eval(_gov(tmp_path))
    assert decision.approved
    assert decision.scale == 1.0
    assert all(check.passed for check in decision.checks)


def test_unknown_risk_amount_is_a_hard_veto(tmp_path):
    decision = _eval(_gov(tmp_path), risk_amount=None)
    assert not decision.approved
    assert decision.scale == 0.0
    assert any("per_trade_risk" in reason for reason in decision.reasons)
    zero = _eval(_gov(tmp_path), risk_amount=0.0)
    assert not zero.approved


def test_daily_loss_blocks_and_persists(tmp_path):
    gov = _gov(tmp_path)
    first = _eval(gov)
    assert first.approved
    decision = _eval(gov, account=_account(equity=96_000.0))
    assert not decision.approved
    assert any("daily_loss" in reason for reason in decision.reasons)
    assert decision.lockout_until > NOW
    again = RiskGovernor(_cfg(), str(tmp_path / "g.json"), clock=lambda: NOW)
    assert not _eval(again).approved


def test_drawdown_blocks(tmp_path):
    gov = _gov(tmp_path, max_daily_loss_percent=50.0,
               max_equity_drawdown_percent=5.0)
    assert _eval(gov).approved
    decision = _eval(gov, account=_account(equity=90_000.0, balance=90_000.0))
    assert not decision.approved
    assert any("drawdown" in reason for reason in decision.reasons)


def test_spread_blocks(tmp_path):
    decision = _eval(_gov(tmp_path), quote=_quote(spread=80.0))
    assert not decision.approved
    assert any("spread" in reason for reason in decision.reasons)


def test_position_limits_block(tmp_path):
    existing = [SimpleNamespace(symbol="XAUUSD", volume=0.1, price_open=100.0)]
    decision = _eval(_gov(tmp_path), positions=existing)
    assert not decision.approved
    assert any("max_same_symbol" in reason for reason in decision.reasons)


def test_duplicate_setup_blocks(tmp_path):
    decision = _eval(_gov(tmp_path), open_setup_ids=["setup-a"])
    assert not decision.approved
    assert any("duplicate_setup" in reason for reason in decision.reasons)


def test_exposure_scales_instead_of_rejecting(tmp_path):
    decision = _eval(_gov(tmp_path), new_notional_usd=300_000.0)
    assert decision.approved
    assert 0.33 < decision.scale < 0.34


def test_per_trade_risk_scales_then_rejects_below_minimum(tmp_path):
    gov = _gov(tmp_path, min_scale=0.1)
    decision = _eval(gov, risk_amount=5_000.0)
    assert decision.approved
    assert 0.19 < decision.scale < 0.21

    strict = _gov(tmp_path, min_scale=0.5)
    decision = _eval(strict, risk_amount=5_000.0)
    assert not decision.approved
    assert "scaled below" in decision.reasons[0]


def test_tight_stop_and_low_rr_are_rejected(tmp_path):
    tight = _eval(_gov(tmp_path), plan=_plan(sl=99.95))
    assert not tight.approved
    assert any("stop_distance" in reason for reason in tight.reasons)

    low = _eval(_gov(tmp_path), plan=_plan(sl=99.5, tp=100.5))
    assert not low.approved
    assert any("rr" in reason for reason in low.reasons)


def test_loss_streak_locks_out_and_soft_streak_scales(tmp_path):
    gov = _gov(tmp_path)
    gov.note_result(net_pnl=-10.0, now=NOW)
    gov.note_result(net_pnl=-10.0, now=NOW)
    soft = _eval(gov)
    assert soft.approved
    assert soft.scale == 0.5

    gov.note_result(net_pnl=-10.0, now=NOW)
    hard = _eval(gov)
    assert not hard.approved
    assert any("loss_streak" in reason for reason in hard.reasons)


def test_note_result_without_facts_does_not_reset_streak(tmp_path):
    gov = _gov(tmp_path)
    gov.note_result(net_pnl=-10.0, now=NOW)
    gov.note_result(now=NOW)
    assert gov.status(now=NOW)["loss_streak"] == 1


def test_emergency_stop_and_resume(tmp_path):
    gov = _gov(tmp_path)
    gov.emergency_stop("operator", now=NOW)
    assert not _eval(gov).approved
    gov.resume(now=NOW)
    assert _eval(gov).approved


def test_daily_trade_cap_and_entry_gap(tmp_path):
    gov = _gov(tmp_path, max_daily_trades=2)
    gov.note_entry("XAUUSD", now=NOW)
    gov.note_entry("XAUUSD", now=NOW)
    decision = _eval(gov)
    assert not decision.approved
    assert any("daily_trades" in reason for reason in decision.reasons)

    gapped = _gov(tmp_path, min_gap_seconds_between_same_symbol_trades=60)
    gapped.note_entry("XAUUSD", now=NOW)
    decision = _eval(gapped)
    assert not decision.approved
    assert any("entry_gap" in reason for reason in decision.reasons)


def test_broker_permission_and_margin_are_checked(tmp_path):
    blocked = _eval(_gov(tmp_path), account=_account(trade_allowed=False))
    assert not blocked.approved
    assert any("account_trading" in reason for reason in blocked.reasons)

    margin = _eval(_gov(tmp_path), account=_account(margin_level=100.0))
    assert not margin.approved
    assert any("margin_level" in reason for reason in margin.reasons)


@pytest.mark.parametrize("atr,signal_entry", [(0.0, 100.0), (1.0, 101.0)])
def test_missing_atr_fails_closed_and_slippage_is_checked(tmp_path, atr,
                                                          signal_entry):
    decision = _eval(_gov(tmp_path), atr=atr, signal_entry=signal_entry)
    assert not decision.approved
