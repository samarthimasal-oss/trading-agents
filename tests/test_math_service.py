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
    _arch_lm,
    _block_bootstrap,
    _chi2_sf,
    _hurst_dfa,
    _jarque_bera,
    _leverage,
    _variance_ratio,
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


def raw_ar_returns(count: int, phi: float, seed: int,
                   clustered: bool = False) -> list[float]:
    rng = random.Random(seed)
    values = []
    previous = 0.0
    for index in range(count):
        scale = (3.0 if (index // 40) % 2 == 0 else 0.5) if clustered else 1.0
        value = phi * previous + rng.gauss(0.0, 0.002) * scale
        values.append(value)
        previous = value
    return values


def bars_from_returns(returns, start=100.0):
    closes = [start]
    for value in returns:
        closes.append(closes[-1] * math.exp(value))
    return bars_from_closes(closes)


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


def test_robust_variance_ratio_widens_under_volatility_clustering():
    iid = _variance_ratio(raw_ar_returns(2000, 0.0, seed=5), 2)
    clustered = _variance_ratio(raw_ar_returns(2000, 0.0, seed=5, clustered=True), 2)

    assert iid["se_robust"] == pytest.approx(iid["se"], rel=0.15)
    assert clustered["se_robust"] > clustered["se"] * 1.2
    assert clustered["se_robust"] > clustered["se"]
    for item in (iid, clustered):
        assert math.isfinite(item["z_robust"])
        assert 0.0 <= item["p_value_robust"] <= 1.0
        assert item["z_homoskedastic"] == item["z"]
        assert item["p_value_homoskedastic"] == item["p_value"]


def test_dfa_cross_check_orders_anti_persistent_random_and_persistent():
    iid = _hurst_dfa(raw_ar_returns(1500, 0.0, seed=42))
    negative = _hurst_dfa(raw_ar_returns(1500, -0.5, seed=7))
    positive = _hurst_dfa(raw_ar_returns(1500, 0.5, seed=11))

    assert iid["method"] == "dfa_order1"
    assert 0.40 <= iid["value"] <= 0.60
    assert negative["value"] < iid["value"] < positive["value"]
    assert negative["value"] < 0.50
    assert positive["value"] > 0.50
    assert iid["r_squared"] > 0.90


def test_block_bootstrap_intervals_are_reproducible_and_negative_for_ar1():
    raw = raw_ar_returns(1200, -0.5, seed=7)
    first = _block_bootstrap(raw, resamples=40, seed=20261220)
    second = _block_bootstrap(raw, resamples=40, seed=20261220)

    assert first == second
    assert first["method"] == "circular_block"
    assert first["block_length"] >= 4
    ci = first["ci95"]
    assert ci["autocorrelation_lag1"][1] < 0.0
    assert ci["variance_ratio_q2"][1] < 1.0
    for key in ("autocorrelation_lag1", "variance_ratio_q2", "variance_ratio_q4"):
        low, high = ci[key]
        assert low <= high


def test_analysis_reports_dfa_bootstrap_and_split_half_consistency():
    payload = analyze_bars(bars_from_closes(ar_returns(1200, -0.5, seed=7)),
                           bootstrap_resamples=40)
    metrics = payload["metrics"]

    assert payload["available"] is True
    assert metrics["hurst_dfa"]["value"] < 0.50
    assert metrics["bootstrap"]["resamples"] == 40
    assert metrics["bootstrap"]["ci95"]["variance_ratio_q2"][1] < 1.0
    split = metrics["split_half"]
    assert split["first"]["returns"] == 600
    assert split["second"]["returns"] == 600
    assert split["first"]["variance_ratio_q2"] < 1.0
    assert split["second"]["variance_ratio_q2"] < 1.0
    assert split["same_side_of_null"] == {
        "hurst": True,
        "variance_ratio_q2": True,
        "autocorrelation_lag1": True,
    }


def test_minimum_length_series_skips_long_horizon_robustness_extras():
    payload = analyze_bars(bars_from_closes(ar_returns(128, 0.0, seed=1)),
                           bootstrap_resamples=20)

    assert payload["available"] is True
    assert payload["metrics"]["hurst_dfa"] is None
    assert payload["metrics"]["split_half"] is None
    assert payload["metrics"]["bootstrap"] is not None


def test_arch_lm_detects_volatility_clustering_and_accepts_iid():
    iid = _arch_lm(raw_ar_returns(2000, 0.0, seed=5), 5)
    clustered = _arch_lm(raw_ar_returns(2000, 0.0, seed=5, clustered=True), 5)
    tiny = _arch_lm([value * 1e-4 for value in
                     raw_ar_returns(2000, 0.0, seed=5, clustered=True)], 5)

    assert iid["p_value"] > 0.05
    assert clustered["p_value"] < 1e-6
    assert clustered["statistic"] > iid["statistic"] * 10
    assert clustered["observations"] == 2000 - 5
    assert tiny["p_value"] < 1e-6
    assert _arch_lm([0.0] * 300, 5) is None
    assert _arch_lm(raw_ar_returns(10, 0.0, seed=1), 5) is None


def test_leverage_ratio_measures_asymmetric_next_bar_dispersion():
    sequence = [-0.02, 0.03, 0.005, -0.002] * 250
    leverage = _leverage(sequence)

    assert leverage["down_vs_up_next_abs_ratio"] == pytest.approx(7.1457, rel=0.01)
    assert leverage["return_next_squared_correlation"] < -0.5
    assert leverage["down_observations"] > 0
    assert leverage["up_observations"] > 0
    assert _leverage([0.0] * 5) is None


def test_jarque_bera_zero_for_gaussian_moments_and_rejects_fat_tails():
    normal = _jarque_bera(0.0, 0.0, 1000)
    fat = _jarque_bera(0.0, 10.0, 1000)

    assert normal["statistic"] == 0.0
    assert normal["p_value"] == 1.0
    assert fat["statistic"] == pytest.approx(1000 / 6 * 25.0)
    assert fat["p_value"] < 1e-9
    assert _jarque_bera(None, 1.0, 1000) is None


def test_range_volatility_estimators_use_open_and_agree_on_synthetic_bars():
    rows = bars_from_closes(ar_returns(500, 0.0, seed=5))
    metrics = analyze_bars(rows)["metrics"]
    parkinson = metrics["parkinson_volatility_pct"]
    garman_klass = metrics["garman_klass_volatility_pct"]
    rogers_satchell = metrics["rogers_satchell_volatility_pct"]

    assert parkinson > 0
    assert garman_klass == pytest.approx(rogers_satchell, rel=1e-5)
    assert garman_klass == pytest.approx(parkinson * math.sqrt(2 * math.log(2)), rel=1e-5)

    without_open = analyze_bars([{key: value for key, value in row.items()
                                  if key != "open"} for row in rows])["metrics"]
    assert without_open["parkinson_volatility_pct"] > 0
    assert without_open["garman_klass_volatility_pct"] is None
    assert without_open["rogers_satchell_volatility_pct"] is None


def test_analysis_reports_arch_tail_and_normality_metrics_for_clustered_returns():
    iid = analyze_bars(bars_from_returns(raw_ar_returns(1500, 0.0, seed=5)),
                       bootstrap_resamples=20)["metrics"]
    clustered = analyze_bars(
        bars_from_returns(raw_ar_returns(1500, 0.0, seed=5, clustered=True)),
        bootstrap_resamples=20,
    )["metrics"]

    iid_dynamics = iid["volatility_dynamics"]
    clustered_dynamics = clustered["volatility_dynamics"]
    assert [item["lags"] for item in clustered_dynamics["arch_lm"]] == [5, 10]
    assert all(item["p_value"] < 1e-6 for item in clustered_dynamics["arch_lm"])
    assert iid_dynamics["arch_lm"][0]["p_value"] > 0.05
    assert (clustered_dynamics["squared_autocorrelation"]["lag1"]
            > iid_dynamics["squared_autocorrelation"]["lag1"])
    assert clustered_dynamics["squared_ljung_box"]["p_value"] < 1e-6
    assert iid_dynamics["squared_ljung_box"]["p_value"] > 0.05
    assert clustered_dynamics["leverage"]["down_observations"] > 0
    assert clustered_dynamics["leverage"]["up_observations"] > 0
    assert clustered["jarque_bera"]["p_value"] < 1e-6
    assert iid["jarque_bera"]["p_value"] > 0.05

    tail = clustered["tail_risk"]
    assert tail["var_95_pct"] > 0
    assert tail["expected_shortfall_95_pct"] >= tail["var_95_pct"]
    assert tail["expected_shortfall_99_pct"] >= tail["expected_shortfall_95_pct"]
    assert tail["worst_bar_pct"] <= 0 <= tail["best_bar_pct"]
    assert tail["downside_semideviation_pct"] > 0
    quantiles = tail["quantiles_pct"]
    assert (quantiles["p01"] <= quantiles["p05"] <= quantiles["p50"]
            <= quantiles["p95"] <= quantiles["p99"])


def test_analysis_cache_reuses_file_stat_and_refreshes_on_change(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    path = state / "bt_XAUUSD.csv"
    write_cache(path, ar_returns(300, 0.0, seed=3))
    service = MathDiagnosticsService(tmp_path)

    first = service.diagnostics()
    second = service.diagnostics()
    assert second["metrics"] == first["metrics"]
    assert len(service._analysis_cache) == 1

    write_cache(path, ar_returns(400, 0.0, seed=4))
    third = service.diagnostics()
    assert third["available"] is True
    assert third["observations"] != first["observations"]
    assert len(service._analysis_cache) == 2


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
