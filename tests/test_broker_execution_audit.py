"""Unit tests for the read-only broker execution audit (no terminal needed)."""
from __future__ import annotations

import json
from types import SimpleNamespace

from scripts.broker_execution_audit import (
    audit_account,
    audit_symbol,
    audit_terminal,
    build_report,
    missing_symbol,
    symbol_assumptions,
)


def _info(**overrides):
    base = dict(
        description="Gold vs US Dollar", path="Metals\\XAUUSD", visible=True,
        digits=2, point=0.01, spread=15, spread_float=True,
        trade_mode=4, trade_exemode=2, filling_mode=3,
        volume_min=0.01, volume_max=100.0, volume_step=0.01,
        trade_contract_size=100.0, trade_tick_size=0.01,
        trade_tick_value=0.1, currency_profit="USD", currency_base="XAU",
        trade_stops_level=0, trade_freeze_level=0,
        swap_mode=1, swap_long=-12.5, swap_short=4.2, margin_initial=0.0,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _tick(bid=3700.00, ask=3700.15):
    return SimpleNamespace(bid=bid, ask=ask, time=1797320000)


def _account(**overrides):
    base = dict(
        login=5057915388, server="MetaQuotes-Demo", company="MetaQuotes Ltd.",
        currency="USD", trade_mode=0, leverage=100, margin_mode=2,
        margin_so_mode=0, balance=101583.43, equity=101583.43, margin=0.0,
        margin_free=101583.43, commission_blocked=0.0,
        trade_allowed=True, trade_expert=True,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _terminal(**overrides):
    base = dict(
        connected=True, trade_allowed=True, tradeapi_disabled=False,
        build=6410, name="MetaTrader 5", company="MetaQuotes Ltd.",
        path="C:\\Program Files\\MetaTrader 5",
        data_path="C:\\Users\\test\\AppData\\Roaming\\MetaQuotes\\Terminal\\x",
        maxbars=100000, ping_last=15000,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _check(symbol: dict, name: str) -> dict:
    return next(item for item in symbol["checks"] if item["name"] == name)


def test_symbol_audit_uses_contract_fallback_for_tick_value():
    symbol = audit_symbol("XAUUSD", _info(), _tick(),
                          account_currency="USD", max_spread_points=80)
    assert symbol["spread_points"] == 15.0
    assert symbol["tick_value_per_point"] == 0.1
    assert symbol["contract_per_point"] == 1.0
    assert symbol["effective_value_per_point"] == 1.0
    assert symbol["contract_tick_ratio"] == 10.0
    value_check = _check(symbol, "value_per_point")
    assert value_check["ok"] is True
    assert "EA uses 1.0000" in value_check["detail"]


def test_symbol_audit_flags_disabled_trading_and_small_max_volume():
    symbol = audit_symbol(
        "XAUUSD", _info(trade_mode=0, volume_max=0.5), _tick(),
        account_currency="USD")
    assert _check(symbol, "trade_mode")["ok"] is False
    assert _check(symbol, "volume_max")["ok"] is False
    assert symbol["trade_mode_name"] == "disabled"


def test_symbol_audit_warns_when_spread_exceeds_gate():
    symbol = audit_symbol("XAUUSD", _info(), _tick(bid=3700.0, ask=3701.0),
                          account_currency="USD", max_spread_points=80)
    check = _check(symbol, "spread_gate")
    assert check["ok"] is False
    assert check["severity"] == "warn"
    assert symbol["spread_points"] == 100.0


def test_symbol_audit_handles_missing_tick():
    symbol = audit_symbol("XAUUSD", _info(), None, account_currency="USD")
    check = _check(symbol, "spread_gate")
    assert check["ok"] is False
    assert check["detail"] == "no tick available"


def test_account_audit_flags_disabled_and_real_account():
    account = audit_account(_account(trade_allowed=False, trade_expert=False,
                                     trade_mode=2))
    checks = {item["name"]: item for item in account["checks"]}
    assert checks["trade_allowed"]["ok"] is False
    assert checks["trade_expert"]["ok"] is False
    assert checks["account_mode"]["ok"] is False
    assert checks["account_mode"]["severity"] == "warn"
    assert "live trading remains disabled" in checks["account_mode"]["detail"]


def test_terminal_audit_flags_disconnected_and_disabled_api():
    terminal = audit_terminal(_terminal(connected=False, trade_allowed=False,
                                        tradeapi_disabled=True))
    checks = {item["name"]: item for item in terminal["checks"]}
    assert checks["connected"]["ok"] is False
    assert checks["terminal_trade_allowed"]["ok"] is False
    assert checks["tradeapi_enabled"]["ok"] is False


def test_missing_symbol_reports_a_failure():
    symbol = missing_symbol("NOPE", max_spread_points=40)
    assert symbol["available"] is False
    assert symbol["checks"][0]["ok"] is False
    assert symbol["checks"][0]["name"] == "symbol_available"


def test_build_report_counts_and_serializes():
    good = audit_symbol("XAUUSD", _info(), _tick(), account_currency="USD")
    warn = audit_symbol("EURUSD", _info(currency_profit="USD"), _tick(1.0, 1.25),
                        account_currency="USD", max_spread_points=20)
    missing = missing_symbol("NOPE")
    report = build_report(account=audit_account(_account()),
                          terminal=audit_terminal(_terminal()),
                          symbols=[good, warn, missing])
    assert report["summary"]["symbols"] == 3
    assert report["summary"]["failures"] == 1
    assert report["summary"]["failed_checks"][0]["scope"] == "NOPE"
    assert report["summary"]["warnings"] >= 1
    json.dumps(report)  # every value must be JSON-safe


def test_symbol_assumptions_uses_per_symbol_gate():
    cfg = {"risk": {"max_spread_points": 40,
                    "max_spread_points_by_symbol": {"XAUUSD": 80}}}
    assert symbol_assumptions(cfg, "XAUUSD") == (80.0, 1.0)
    assert symbol_assumptions(cfg, "EURUSD") == (40.0, 1.0)
