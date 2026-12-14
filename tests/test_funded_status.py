"""Read-only funded status: buffers, drawdown and gate verdict."""
from __future__ import annotations

import json

from core.funded_status import build_status, format_status
from core.funded_preflight import current_code_digest
from core.models import AccountSnapshot


def _cfg(**risk) -> dict:
    return {"risk": {"profile": "funded",
                     "funded_starting_balance": 100_000.0,
                     "funded_account_login": 123,
                     "funded_validation_trial_id": "t1",
                     "max_daily_loss_percent": 2.0,
                     "max_equity_drawdown_percent": 5.0,
                     **risk}}


def _account(equity=100_000.0, balance=None, login=123, trade_mode=2):
    return AccountSnapshot(login=login,
                           balance=equity if balance is None else balance,
                           equity=equity, trade_mode=trade_mode)


def _trials(tmp_path, decision="pass"):
    path = tmp_path / "trials.jsonl"
    path.write_text(json.dumps({"trial_id": "t1", "decision": decision,
                                "code_digest": current_code_digest()}) + "\n",
                    encoding="utf-8")
    return str(path)


def test_standard_profile_is_reported_not_funded():
    status = build_status({"risk": {"profile": "standard"}}, _account())
    assert status["funded"] is False
    assert status["verdict"] == "NOT_FUNDED"
    assert any("not 'funded'" in reason for reason in status["blockers"])


def test_funded_without_a_trial_is_blocked_with_numbers():
    status = build_status(_cfg(funded_validation_trial_id=""),
                          _account())
    assert status["verdict"] == "BLOCKED"
    assert status["daily_limit"] == 2_000.0
    assert status["daily_remaining"] == 2_000.0
    assert status["drawdown_remaining"] == 5_000.0
    assert any("funded_validation_trial_id" in r for r in status["blockers"])


def test_daily_loss_breach_zeroes_the_buffer():
    status = build_status(_cfg(), _account(equity=97_900.0),
                          day_start_equity=100_000.0)
    assert status["verdict"] == "BLOCKED"
    assert status["daily_loss"] == 2_100.0
    assert status["daily_remaining"] == 0.0
    assert status["daily_used_percent"] >= 100.0
    assert any("daily loss" in r for r in status["blockers"])


def test_drawdown_breach_uses_the_starting_balance_anchor(tmp_path):
    status = build_status(_cfg(), _account(equity=94_900.0),
                          day_start_equity=95_000.0,
                          trials_path=_trials(tmp_path))
    assert status["verdict"] == "BLOCKED"
    assert status["peak_equity"] == 100_000.0
    assert status["drawdown_percent"] > 5.0
    assert status["drawdown_remaining"] == 0.0
    assert any("drawdown" in r for r in status["blockers"])


def test_ready_when_gate_passes_and_buffers_are_positive(tmp_path):
    status = build_status(_cfg(), _account(), day_start_equity=100_000.0,
                          peak_equity=100_000.0,
                          trials_path=_trials(tmp_path))
    assert status["verdict"] == "READY"
    assert status["blockers"] == []
    assert status["gate"]["ok"] is True
    assert status["gate"]["trial_decision"] == "pass"


def test_day_start_falls_back_to_max_equity_balance():
    status = build_status(_cfg(), _account(equity=99_000.0, balance=100_000.0))
    assert status["day_start_equity"] == 100_000.0
    assert status["daily_loss"] == 1_000.0
    assert status["daily_remaining"] == 1_000.0


def test_failed_trial_is_named_in_the_blockers(tmp_path):
    status = build_status(_cfg(), _account(), trials_path=_trials(tmp_path, "fail"))
    assert status["verdict"] == "BLOCKED"
    assert any("not 'pass'" in r for r in status["blockers"])


def test_status_accepts_the_dashboard_account_dict():
    account = {"login": 123, "equity": 99_000.0, "balance": 100_000.0,
               "trade_mode": 2}
    status = build_status(_cfg(funded_validation_trial_id=""), account)
    assert status["equity"] == 99_000.0
    assert status["day_start_equity"] == 100_000.0
    assert status["login"] == 123


def test_format_status_prints_buffers_and_verdict():
    text = format_status(build_status(_cfg(funded_validation_trial_id=""),
                                      _account()))
    assert "daily loss" in text
    assert "drawdown" in text
    assert "REFUSED" in text
    assert "verdict        BLOCKED" in text
