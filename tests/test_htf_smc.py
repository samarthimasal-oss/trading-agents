"""Unit tests for the pre-registered H4/SMC research helpers."""
from __future__ import annotations

import math

import pytest

from research.htf_smc import (_bootstrap, _commission_r, _metrics)


def test_commission_is_converted_to_r_with_the_contract_size():
    # $7 round turn / 100 oz = $0.07 per oz; a $5 stop is 1.4% of 1R
    assert _commission_r(5.0) == pytest.approx(0.014, abs=1e-9)
    assert _commission_r(0.0) == 0.0
    assert _commission_r(float("nan")) == 0.0


def test_metrics_reports_net_expectancy_and_profit_factor():
    result = _metrics([1.0, -1.0, 2.0])
    assert result["trades"] == 3
    assert result["wins"] == 2
    assert result["losses"] == 1
    assert result["net_r"] == pytest.approx(2.0)
    assert result["avg_r"] == pytest.approx(0.666667, abs=1e-6)
    assert result["profit_factor"] == pytest.approx(3.0)
    assert result["max_drawdown_r"] == pytest.approx(1.0)


def test_metrics_handles_an_empty_series():
    result = _metrics([])
    assert result["trades"] == 0
    assert result["net_r"] == 0.0
    assert math.isfinite(result["profit_factor"])


def test_bootstrap_interval_for_a_positive_series_stays_positive():
    low, high = _bootstrap([0.4, 0.6, 0.5, 0.45, 0.55] * 30, n=500)
    assert 0.0 < low <= high
