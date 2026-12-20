"""Tests for read-only mathematical diagnostics over spent caches."""
from __future__ import annotations

import math
import random

import pytest

from api.errors import APIError
from api.services.math_service import (
    DATASET_KEYS,
    DEFAULT_DATASET,
    MathDiagnosticsService,
    _chi2_sf,
    analyze_bars,
)


def bars_from_closes(closes):
    return [
        {
            "time": f"bar-{index}",
            "open": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "close": close,
        }
        for index, close in enumerate(closes)
    ]


def ar_returns(count: int, phi: float, seed: int, sigma: float = 0.002):
    rng = random.Random(seed)
    returns = []
    previous = 0.0
    for _ in range(count):
        value = phi * previous + rng.gauss(0.0, sigma)
        returns.append(value)
        previous = value
    closes = [100.0]
    for value in returns:
        closes.append(closes[-1] * math.exp(value))
    return closes


def write_cache(path, closes):
    lines = ["time,open,high,low,close,spread,tick_volume"]
    for index, close in enumerate(closes):
        high = close * 1.001
        low = close * 0.999
        lines.append(
            f"2026-01-01 00:{index // 60:02d}:{index % 60:02d},"
            f"{close},{high},{low},{close},20,100"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_chi2_survival_matches_known_critical_value():
    assert _chi2_sf(18.307, 10) == pytest.approx(0.05, abs=0.001)
    assert _chi2_sf(0.0, 10) == 1.0


def test_iid_returns_describe_a_near_random_walk():
    payload = analyze_bars(bars_from_closes(ar_returns(1500, 0.0, seed=42)))

    assert payload["available"] is True
    assert payload["observations"] == 1501
    metrics = payload["metrics"]
    assert 0.40 <= metrics["hurst"]["value"] <= 0.60
    vr2 = next(item for item in metrics["variance_ratio"] if item["q"] == 2)
    assert abs(vr2["ratio"] - 1.0) < 0.20
    assert metrics["permutation_entropy"] > 0.97
    assert payload["structure"]["code"] == "random_walk"
    assert "not evidence" in payload["note"]


def test_negative_autocorrelation_reads_as_mean_reverting():
    payload = analyze_bars(bars_from_closes(ar_returns(1500, -0.5, seed=7)))
    metrics = payload["metrics"]

    assert payload["available"] is True
    assert metrics["autocorrelation"]["lag1"] < -0.20
    assert metrics["hurst"]["value"] < 0.45
    vr2 = next(item for item in metrics["variance_ratio"] if item["q"] == 2)
    assert vr2["ratio"] < 0.80
    assert payload["structure"]["code"] == "mean_reverting"


def test_positive_autocorrelation_reads_as_trending():
    payload = analyze_bars(bars_from_closes(ar_returns(1500, 0.5, seed=11)))
    metrics = payload["metrics"]

    assert payload["available"] is True
    assert metrics["autocorrelation"]["lag1"] > 0.20
    assert metrics["hurst"]["value"] > 0.55
    vr2 = next(item for item in metrics["variance_ratio"] if item["q"] == 2)
    assert vr2["ratio"] > 1.20
    assert payload["structure"]["code"] == "trending"


def test_ou_calibration_recovers_the_ar1_phi_and_half_life():
    rng = random.Random(123)
    values = [0.0]
    for _ in range(1200):
        values.append(0.8 * values[-1] + rng.gauss(0.0, 0.01))
    closes = [100.0 * math.exp(value) for value in values]

    payload = analyze_bars(bars_from_closes(closes))
    ou = payload["metrics"]["ou"]

    assert ou["phi"] == pytest.approx(0.8, abs=0.07)
    expected_half_life = -math.log(2.0) / math.log(ou["phi"])
    assert ou["half_life_bars"] == pytest.approx(expected_half_life, rel=0.05)
    assert ou["half_life_bars"] < 8.0


def test_short_or_malformed_bars_fail_closed():
    short = analyze_bars(bars_from_closes([100.0] * 20))
    assert short["available"] is False
    assert "valid bars" in short["reason"]

    bad_rows = [{"time": "x", "high": 1.0, "low": 2.0, "close": 1.5}] * 200
    malformed = analyze_bars(bad_rows)
    assert malformed["available"] is False
    assert "valid bars" in malformed["reason"]


def test_service_reads_allow_listed_spent_cache_only(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    write_cache(state / "bt_XAUUSD.csv", ar_returns(300, 0.0, seed=3))
    (state / "bt_XAUUSD_trial1.csv").write_text("trial data,do not read\n",
                                               encoding="utf-8")

    service = MathDiagnosticsService(tmp_path)
    payload = service.diagnostics()

    assert payload["available"] is True
    assert payload["dataset"] == DEFAULT_DATASET
    assert payload["source"] == "state/bt_XAUUSD.csv"
    assert payload["spent_cache"] is True
    assert payload["trial_data"] is False
    assert payload["metrics"]["hurst"]["value"] is not None
    keys = [item["key"] for item in payload["datasets"]]
    assert keys == list(DATASET_KEYS)
    assert not any("trial" in key for key in keys)
    assert all(item["trial_data"] is False for item in payload["datasets"])

    with pytest.raises(APIError) as excinfo:
        service.diagnostics("xauusd_trial1")
    assert excinfo.value.status_code == 422
    assert excinfo.value.code == "validation_error"


def test_service_reports_missing_corrupt_and_short_caches(tmp_path):
    service = MathDiagnosticsService(tmp_path)
    missing = service.diagnostics("xauusd_m15_dev")
    assert missing["available"] is False
    assert "does not exist" in missing["reason"]

    state = tmp_path / "state"
    state.mkdir()
    (state / "bt_XAUUSD.csv").write_text("not,the,right,columns\n1,2,3,4\n",
                                         encoding="utf-8")
    corrupt = service.diagnostics("xauusd_m15_dev")
    assert corrupt["available"] is False
    assert "missing columns" in corrupt["reason"]

    write_cache(state / "bt_XAUUSD.csv", [100.0 + index * 0.01 for index in range(10)])
    short = service.diagnostics("xauusd_m15_dev")
    assert short["available"] is False
    assert "only 10 valid bars" in short["reason"]
