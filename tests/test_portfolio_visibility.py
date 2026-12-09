"""Tests for read-only portfolio heat and correlation visibility."""
from __future__ import annotations

import pytest

from core import portfolio


def _position(symbol="XAUUSD", volume=0.10, entry=2000.0, sl=1995.0,
              ticket=1, side="buy"):
    return {"ticket": ticket, "symbol": symbol, "volume": volume,
            "price_open": entry, "sl": sl, "side": side}


def test_position_risk_for_usd_quoted_symbol():
    row = portfolio.position_risk(_position(), contract_size=100.0)
    assert row["risk_usd"] == pytest.approx(50.0)
    assert row["protected"] is True
    assert row["approx"] is False


def test_position_risk_converts_usd_base_symbol():
    row = portfolio.position_risk(
        _position("USDJPY", volume=1.0, entry=150.0, sl=149.0),
        contract_size=100_000.0)
    assert row["risk_usd"] == pytest.approx(100_000.0 / 150.0, rel=1e-3)


def test_position_risk_marks_missing_stop_and_unknown_contract():
    no_stop = portfolio.position_risk(_position(sl=0.0), contract_size=100.0)
    assert no_stop["protected"] is False
    assert no_stop["risk_usd"] == 0.0

    unknown = portfolio.position_risk(_position(), contract_size=0.0)
    assert unknown["risk_usd"] == 0.0


def test_portfolio_heat_aggregates_risk_and_concentration():
    positions = [
        _position("XAUUSD", volume=0.10, entry=2000.0, sl=1995.0, ticket=1),
        _position("EURUSD", volume=0.50, entry=1.1000, sl=1.0950, ticket=2),
        _position("GBPUSD", volume=0.20, entry=1.2500, sl=0.0, ticket=3),
    ]
    out = portfolio.portfolio_heat(
        positions, equity=100_000.0,
        contract_sizes={"XAUUSD": 100.0, "EURUSD": 100_000.0,
                        "GBPUSD": 100_000.0})
    assert out["open_positions"] == 3
    assert out["open_risk_usd"] == pytest.approx(50.0 + 250.0)
    assert out["heat_pct"] == pytest.approx(0.3)
    assert out["unprotected"] == 1
    assert out["gross_lots"] == pytest.approx(0.8)
    assert out["by_symbol"]["XAUUSD"]["risk_usd"] == pytest.approx(50.0)
    assert out["by_symbol"]["EURUSD"]["risk_usd"] == pytest.approx(250.0)


def test_portfolio_heat_without_equity_has_no_percentage():
    out = portfolio.portfolio_heat([_position()], equity=0.0,
                                   contract_sizes={"XAUUSD": 100.0})
    assert out["heat_pct"] is None
    assert out["open_risk_usd"] == pytest.approx(50.0)


def _prices(returns, start=100.0):
    values = [start]
    for value in returns:
        values.append(values[-1] * (1.0 + value))
    return values


def test_returns_and_correlation_detect_perfect_moves():
    move = [0.01, 0.02, -0.01]
    up = portfolio.returns_from_closes(_prices(move))
    down = portfolio.returns_from_closes(_prices([-value for value in move]))
    assert portfolio.pearson(up, up) == pytest.approx(1.0)
    assert portfolio.pearson(up, down) == pytest.approx(-1.0)
    assert portfolio.pearson(up, [1, 1, 1, 1]) is None
    assert portfolio.pearson(up, [1, 2]) is None


def test_correlation_summary_reports_the_largest_absolute_pair():
    move = [0.01, 0.02, -0.01]
    out = portfolio.correlation_summary({
        "XAUUSD": _prices(move),
        "EURUSD": _prices([-value for value in move]),
    })
    assert out["symbols"] == ["EURUSD", "XAUUSD"]
    assert out["max_pair"]["correlation"] == pytest.approx(-1.0)
    assert out["max_abs"] == pytest.approx(1.0)
    assert out["matrix"]["XAUUSD"]["EURUSD"] == pytest.approx(-1.0)
    assert out["points"] == 3


def test_correlation_summary_ignores_short_or_flat_series():
    out = portfolio.correlation_summary({
        "XAUUSD": [2000, 2001, 2002, 2003],
        "EURUSD": [1.1, 1.1, 1.1],
    })
    assert out["pairs"] == []
    assert out["max_pair"] is None


def test_bar_close_accepts_mapping_tuple_and_object():
    class Candle:
        close = 42.5

    assert portfolio.bar_close({"close": 1.5}) == 1.5
    assert portfolio.bar_close((0, 1, 2, 0.5, 3.5, 10)) == 3.5
    assert portfolio.bar_close(Candle()) == 42.5
    assert portfolio.bar_close(object()) is None
    assert portfolio.close_series([{"close": 1.0}, {"close": 0},
                                   {"close": 2.0}]) == [1.0, 2.0]


def test_position_direction_reads_side_and_mt5_type():
    assert portfolio.position_direction({"side": "buy"}) == 1
    assert portfolio.position_direction({"side": "sell"}) == -1
    assert portfolio.position_direction({"type": 0}) == 1
    assert portfolio.position_direction({"type": 1}) == -1
    assert portfolio.position_direction({"direction": -3}) == -1
    assert portfolio.position_direction({}) == 0
