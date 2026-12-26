"""Tests for the fail-closed research validation gate (paper only)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from scripts import validation_gate as cli
from validation_gate import (
    BOOTSTRAP_CONFIDENCE,
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    GATE_VERSION,
    MAX_CSCV_COMBINATIONS,
    MIN_BOOTSTRAP_BLOCK_SIZE,
    MIN_BOOTSTRAP_BLOCKS,
    MIN_BTL_TARGET_SHARPE,
    MIN_COST_STRESS_MULTIPLIER,
    MIN_CSCV_BLOCKS,
    MIN_OBSERVATIONS,
    MIN_WALK_FORWARD_FOLDS,
    PBO_REJECT_ABOVE,
    SEALED_TRIAL_IDS,
    SEALED_TRIAL_UNTIL_UTC,
    SIGNIFICANCE,
    circular_block_bootstrap_ci,
    cscv_pbo,
    deflated_sharpe_ratio,
    evaluate_candidate,
    maximum_drawdown,
    minimum_backtest_length_years,
    minimum_track_record_length,
    policy_summary,
    probabilistic_sharpe_ratio,
    return_moments,
)

ROOT = Path(__file__).resolve().parents[1]


def _sample_returns(n: int = 240, *, seed: int = 20261224) -> np.ndarray:
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.006, 0.012, n)
    return np.clip(returns, -0.05, 0.06)


def _payload(n: int = 240) -> dict:
    returns = _sample_returns(n)
    gross = returns + 0.0005
    stress = returns - 0.0005
    benchmark = np.zeros(n, dtype=float)
    n_trials = 10
    trial_sharpes = np.linspace(0.30, 0.52, n_trials).tolist()
    matrix = [
        [1.0 - 0.05 * config + 0.01 * (block % 2) for block in range(8)]
        for config in range(n_trials)
    ]
    if n == 240:
        folds = [
            {"train_start": 0, "train_end": 100, "test_start": 107, "test_end": 170},
            {"train_start": 0, "train_end": 163, "test_start": 170, "test_end": 240},
        ]
    else:
        folds = [
            {"train_start": 0, "train_end": 20, "test_start": 27, "test_end": 40},
            {"train_start": 0, "train_end": 33, "test_start": 40, "test_end": n},
        ]
    return {
        "candidate_id": "synthetic-pass-check",
        "trial_id": "lab-synthetic",
        "hypothesis": "synthetic test only, not a strategy",
        "protocol": {
            "preregistered": True,
            "preregistration_utc": "2026-01-01T00:00:00Z",
            "holdout_opened_utc": "2026-02-01T00:00:00Z",
            "fresh_holdout": True,
            "sample_spent": False,
            "retuned_after_holdout": False,
        },
        "trial_family": {
            "n_trials": n_trials,
            "all_trials_disclosed": True,
            "trial_sharpes": trial_sharpes,
            "backtest_years": 10.0,
        },
        "returns": returns.tolist(),
        "gross_returns": gross.tolist(),
        "cost_stress_returns": stress.tolist(),
        "benchmark_returns": benchmark.tolist(),
        "costs": {
            "included": True,
            "round_trip_bps": 10.0,
            "stress_multiplier": 2.0,
        },
        "walk_forward": {
            "purge_bars": 5,
            "embargo_bars": 2,
            "label_horizon_bars": 5,
            "folds": folds,
        },
        "cscv": {"matrix": matrix},
    }


# ------------------------------------------------------------------- stats
def test_min_btl_reproduces_primary_source_example():
    out = minimum_backtest_length_years(45)
    assert out["min_btl_years"] == pytest.approx(4.998, abs=0.01)
    assert out["upper_bound_years"] == pytest.approx(
        2.0 * np.log(45), abs=1e-9)
    assert out["min_btl_years"] < out["upper_bound_years"]
    assert minimum_backtest_length_years(1)["min_btl_years"] == 0.0
    with pytest.raises(ValueError):
        minimum_backtest_length_years(0)
    with pytest.raises(ValueError):
        minimum_backtest_length_years(5, target_expected_max_sharpe=0.0)


def test_min_trl_requires_more_data_for_higher_threshold_and_reports_observations():
    returns = _sample_returns()
    zero = minimum_track_record_length(returns, benchmark_sr=0.0)
    higher = minimum_track_record_length(returns, benchmark_sr=0.20)
    assert zero["min_trl_observations"] is not None
    assert zero["min_trl_ceil"] == int(np.ceil(zero["min_trl_observations"]))
    assert higher["min_trl_observations"] > zero["min_trl_observations"]
    assert minimum_track_record_length([0.01] * 100)["min_trl_observations"] is None
    with pytest.raises(ValueError):
        minimum_track_record_length(returns, confidence=1.0)


def test_psr_matches_dsr_for_one_trial_and_dsr_penalises_many_trials():
    returns = _sample_returns()
    psr = probabilistic_sharpe_ratio(returns)
    single = deflated_sharpe_ratio(returns, n_trials=1, trial_sharpes=[0.5])
    many = deflated_sharpe_ratio(
        returns,
        n_trials=100,
        trial_sharpes=np.linspace(-1.0, 1.0, 100),
    )
    assert psr["probability"] == pytest.approx(single["dsr"])
    assert psr["probability"] >= 0.95
    assert many["dsr"] < single["dsr"]
    assert many["sr0"] > single["sr0"]
    assert probabilistic_sharpe_ratio([0.01] * 100)["probability"] is None
    assert deflated_sharpe_ratio([0.01, 0.02])["dsr"] is None
    assert deflated_sharpe_ratio(
        returns, n_trials=2, trial_sharpes=[0.5, 0.5])["dsr"] is None
    assert deflated_sharpe_ratio(
        returns, n_trials=2, trial_sharpes=[0.5])["dsr"] is None
    with pytest.raises(ValueError):
        deflated_sharpe_ratio(returns, n_trials=0)


def test_return_moments_uses_raw_kurtosis():
    moments = return_moments(np.tile([-1.0, 1.0], 100))
    assert moments["n"] == 200
    assert moments["skew"] == pytest.approx(0.0, abs=1e-12)
    # ddof=1 standardisation gives (199/200)^2 for a two-point +/-1 sample.
    assert moments["kurtosis"] == pytest.approx((199.0 / 200.0) ** 2)
    assert return_moments([])["sharpe"] is None


def test_cscv_pbo_extremes_and_rejections():
    dominant = np.array([[1.0, 1.0, 1.0, 1.0],
                         [0.0, 0.0, 0.0, 0.0]])
    reversed_matrix = np.array([[10.0, 10.0, -10.0, -10.0],
                                [-10.0, -10.0, 10.0, 10.0]])
    assert cscv_pbo(dominant)["pbo"] == pytest.approx(0.0)
    out = cscv_pbo(reversed_matrix)
    assert out["pbo"] == pytest.approx(1.0)
    assert out["median_logit"] < 0.0
    assert out["combinations"] == 6
    with pytest.raises(ValueError, match="two configurations"):
        cscv_pbo(np.zeros((1, 4)))
    with pytest.raises(ValueError, match="even number"):
        cscv_pbo(np.zeros((2, 3)))
    with pytest.raises(ValueError, match="finite"):
        cscv_pbo(np.array([[1.0, np.nan], [0.0, 0.0]]))
    with pytest.raises(ValueError, match="limit"):
        cscv_pbo(np.zeros((2, 20)), max_combinations=10)


def test_bootstrap_ci_and_drawdown():
    values = np.full(200, 0.01)
    out = circular_block_bootstrap_ci(
        values, block_size=5, n_bootstrap=200, confidence=0.95, seed=42)
    assert out["low"] == pytest.approx(0.01)
    assert out["high"] == pytest.approx(0.01)
    first = circular_block_bootstrap_ci(_sample_returns(), n_bootstrap=300, seed=7)
    second = circular_block_bootstrap_ci(_sample_returns(), n_bootstrap=300, seed=7)
    assert first == second
    assert first["low"] > 0.0
    assert maximum_drawdown([-0.10, 0.05, 0.05]) == pytest.approx(-0.10)
    assert maximum_drawdown([0.01, 0.02]) == pytest.approx(0.0)
    assert maximum_drawdown([-1.0]) == -1.0


def test_policy_summary_is_fixed_copy_and_matches_exports():
    policy = policy_summary()
    thresholds = policy["thresholds"]
    assert policy["paper_only"] is True
    assert policy["live_enabled"] is False
    assert policy["live_effect"] == "none"
    assert policy["auto_promotion"] is False
    assert policy["policy_version"] == GATE_VERSION
    assert thresholds["min_observations"] == MIN_OBSERVATIONS == 100
    assert thresholds["psr_min"] == SIGNIFICANCE == 0.95
    assert thresholds["dsr_min"] == SIGNIFICANCE == 0.95
    assert thresholds["pbo_reject_above"] == PBO_REJECT_ABOVE == 0.05
    assert thresholds["min_cscv_blocks"] == MIN_CSCV_BLOCKS == 4
    assert thresholds["max_cscv_combinations"] == MAX_CSCV_COMBINATIONS
    assert thresholds["min_cost_stress_multiplier"] == MIN_COST_STRESS_MULTIPLIER == 2.0
    assert thresholds["min_walk_forward_folds"] == MIN_WALK_FORWARD_FOLDS == 2
    assert thresholds["bootstrap_confidence"] == BOOTSTRAP_CONFIDENCE == 0.95
    assert thresholds["bootstrap_resamples"] == BOOTSTRAP_RESAMPLES == 2000
    assert thresholds["bootstrap_seed"] == BOOTSTRAP_SEED == 42
    assert thresholds["min_bootstrap_block_size"] == MIN_BOOTSTRAP_BLOCK_SIZE == 2
    assert thresholds["min_bootstrap_blocks"] == MIN_BOOTSTRAP_BLOCKS == 4
    assert thresholds["min_btl_target_sharpe"] == MIN_BTL_TARGET_SHARPE == 1.0
    assert SEALED_TRIAL_IDS == frozenset({"trial1"})
    assert SEALED_TRIAL_UNTIL_UTC == "2027-01-27 23:59:00"
    policy["thresholds"]["pbo_reject_above"] = 0.99
    assert policy_summary()["thresholds"]["pbo_reject_above"] == 0.05


# -------------------------------------------------------------------- gate
def test_valid_synthetic_candidate_passes_only_for_manual_review():
    result = evaluate_candidate(_payload())
    assert result["verdict"] == "PASS"
    assert result["failed_gates"] == []
    assert result["eligible_for_manual_review"] is True
    assert result["paper_only"] is True
    assert result["live_enabled"] is False
    assert result["live_effect"] == "none"
    assert result["auto_promotion"] is False
    assert result["action"] == "none"
    assert len(result["gates"]) == 12
    assert all(gate["passed"] for gate in result["gates"])
    assert "manual" in result["reasons"][0]
    assert result["metrics"]["pbo"]["pbo"] == pytest.approx(0.0)
    assert result["metrics"]["psr"] >= 0.95
    assert result["metrics"]["dsr"] >= 0.95
    assert result["metrics"]["min_trl_observations"] < result["metrics"]["n_observations"]
    assert result["metrics"]["min_btl_years"] <= 10.0
    assert result["metrics"]["bootstrap"]["low"] > 0.0
    assert result["metrics"]["bootstrap"]["block_size"] == MIN_BOOTSTRAP_BLOCK_SIZE
    assert result["metrics"]["break_even_cost_multiplier"] > 1.0
    json.dumps(result)


def test_sealed_trial_is_refused_without_evaluating_numbers():
    for payload in (
        {"trial_id": "trial1"},
        {**_payload(), "trial_id": "trial1"},
        {**_payload(), "sealed": True},
    ):
        result = evaluate_candidate(payload)
        assert result["verdict"] == "SEALED"
        assert result["eligible_for_manual_review"] is False
        assert result["live_enabled"] is False
        assert result["metrics"] == {}
        assert result["gates"] == []
        assert result["sealed_until_utc"] == SEALED_TRIAL_UNTIL_UTC
        assert "sealed" in result["reasons"][0].lower()
    json.dumps(result)


def test_incomplete_or_malformed_payload_fails_closed():
    cases = []
    payload = _payload()
    del payload["returns"]
    cases.append((payload, "returns"))
    payload = _payload()
    payload["gross_returns"] = payload["gross_returns"][:-1]
    cases.append((payload, "same length"))
    payload = _payload()
    payload["protocol"]["preregistration_utc"] = "2026-01-01T00:00:00"
    cases.append((payload, "timezone"))
    payload = _payload()
    payload["bootstrap"] = {"confidence": 0.5}
    cases.append((payload, "fixed"))
    payload = _payload()
    payload["cscv"]["matrix"][0].append(1.0)
    cases.append((payload, "equal-length"))
    payload = _payload()
    payload["returns"][3] = float("nan")
    cases.append((payload, "finite number"))
    for bad, fragment in cases:
        result = evaluate_candidate(bad)
        assert result["verdict"] == "INCOMPLETE"
        assert result["eligible_for_manual_review"] is False
        assert result["live_enabled"] is False
        assert result["gates"] == []
        assert any(fragment in problem for problem in result["problems"])
        json.dumps(result)
    not_object = evaluate_candidate(["not", "a", "dict"])
    assert not_object["verdict"] == "INCOMPLETE"


def test_min_observations_gate_fails_closed():
    payload = _payload(n=60)
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["eligible_for_manual_review"] is False
    assert "min_observations" in result["failed_gates"]


@pytest.mark.parametrize("field,value", [
    ("preregistered", False),
    ("fresh_holdout", False),
    ("sample_spent", True),
    ("retuned_after_holdout", True),
])
def test_protocol_gate_failures(field, value):
    payload = _payload()
    payload["protocol"][field] = value
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["failed_gates"] == ["protocol"]


def test_protocol_requires_preregistration_before_holdout():
    payload = _payload()
    payload["protocol"]["preregistration_utc"] = "2026-03-01T00:00:00Z"
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "protocol" in result["failed_gates"]


def test_trial_disclosure_and_cscv_consistency():
    payload = _payload()
    payload["trial_family"]["all_trials_disclosed"] = False
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "trial_disclosure" in result["failed_gates"]

    payload = _payload()
    payload["cscv"]["matrix"] = payload["cscv"]["matrix"][:-1]
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "trial_disclosure" in result["failed_gates"]


def test_dsr_penalty_rejects_wide_trial_sharpe_family_while_psr_passes():
    payload = _payload()
    payload["trial_family"]["trial_sharpes"] = np.linspace(-2.0, 2.0, 10).tolist()
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "dsr" in result["failed_gates"]
    assert "psr" not in result["failed_gates"]


def test_min_btl_gate_rejects_too_short_backtest_for_trials():
    payload = _payload()
    payload["trial_family"]["backtest_years"] = 1.0
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["failed_gates"] == ["min_btl"]


@pytest.mark.parametrize("mutation", [
    "not_included",
    "zero_bps",
    "low_stress",
    "negative_stress",
    "missing_drag",
])
def test_cost_stress_gate_failures(mutation):
    payload = _payload()
    if mutation == "not_included":
        payload["costs"]["included"] = False
    elif mutation == "zero_bps":
        payload["costs"]["round_trip_bps"] = 0.0
    elif mutation == "low_stress":
        payload["costs"]["stress_multiplier"] = 1.5
    elif mutation == "negative_stress":
        returns = np.asarray(payload["returns"])
        payload["cost_stress_returns"] = (returns - 0.02).tolist()
    elif mutation == "missing_drag":
        payload["gross_returns"] = list(payload["returns"])
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "cost_stress" in result["failed_gates"]


def test_benchmark_gate_requires_beating_benchmark():
    payload = _payload()
    payload["benchmark_returns"] = list(payload["returns"])
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "benchmark" in result["failed_gates"]


def test_pbo_gate_rejects_reversing_trial_matrix():
    payload = _payload()
    payload["trial_family"]["n_trials"] = 2
    payload["trial_family"]["trial_sharpes"] = [0.40, 0.60]
    payload["cscv"]["matrix"] = [
        [10.0, 10.0, -10.0, -10.0],
        [-10.0, -10.0, 10.0, 10.0],
    ]
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["failed_gates"] == ["pbo"]
    assert result["metrics"]["pbo"]["pbo"] == pytest.approx(1.0)


def test_pbo_gate_rejects_invalid_cscv_shape_after_schema_parse():
    payload = _payload()
    payload["cscv"]["matrix"] = [row + [0.0] for row in payload["cscv"]["matrix"]]
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "pbo" in result["failed_gates"]
    assert result["metrics"]["pbo"]["error"]


def test_pbo_gate_enforces_minimum_four_cscv_blocks():
    payload = _payload()
    payload["trial_family"]["n_trials"] = 2
    payload["trial_family"]["trial_sharpes"] = [0.40, 0.60]
    payload["cscv"]["matrix"] = [[1.0, 1.0], [0.0, 0.0]]
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["failed_gates"] == ["pbo"]
    assert "at least 4 blocks" in result["metrics"]["pbo"]["error"]
    assert result["metrics"]["pbo"]["pbo"] is None


def test_dsr_gate_fails_closed_when_multi_trial_variance_is_zero():
    payload = _payload()
    payload["trial_family"]["n_trials"] = 2
    payload["trial_family"]["trial_sharpes"] = [0.40, 0.40]
    payload["cscv"]["matrix"] = [
        [1.0, 1.0, 1.0, 1.0],
        [0.0, 0.0, 0.0, 0.0],
    ]
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "dsr" in result["failed_gates"]
    assert "trial_disclosure" in result["failed_gates"]
    assert result["metrics"]["dsr"] is None


@pytest.mark.parametrize("block_size", [0, 1, 61, 240])
def test_bootstrap_block_size_bounds_fail_closed(block_size):
    payload = _payload()
    payload["bootstrap"] = {"block_size": block_size}
    result = evaluate_candidate(payload)
    assert result["verdict"] == "INCOMPLETE"
    assert result["eligible_for_manual_review"] is False
    assert result["gates"] == []
    assert any("bootstrap.block_size" in problem for problem in result["problems"])


def test_pbo_gate_uses_strict_0_05_cutoff(monkeypatch):
    import validation_gate.gate as gate_module

    payload = _payload()
    original = gate_module.cscv_pbo

    def at_threshold(performance, *, max_combinations=20000):
        out = original(performance, max_combinations=max_combinations)
        out["pbo"] = 0.05
        return out

    monkeypatch.setattr(gate_module, "cscv_pbo", at_threshold)
    result = evaluate_candidate(payload)
    assert result["verdict"] == "PASS"
    assert "pbo" not in result["failed_gates"]

    def above_threshold(performance, *, max_combinations=20000):
        out = original(performance, max_combinations=max_combinations)
        out["pbo"] = 0.050001
        return out

    monkeypatch.setattr(gate_module, "cscv_pbo", above_threshold)
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["failed_gates"] == ["pbo"]


@pytest.mark.parametrize("mutation", [
    "purge_below_label",
    "small_gap",
    "not_contiguous",
    "wrong_last_end",
    "single_fold",
    "nonzero_train_start",
    "shrinking_train",
])
def test_walk_forward_gate_rejects_leakage_and_bad_metadata(mutation):
    payload = _payload()
    wf = payload["walk_forward"]
    if mutation == "purge_below_label":
        wf["purge_bars"] = 2
        wf["embargo_bars"] = 2
        wf["label_horizon_bars"] = 5
    elif mutation == "small_gap":
        wf["folds"][0]["test_start"] = 103
    elif mutation == "not_contiguous":
        wf["folds"][1]["test_start"] = 171
        wf["folds"][1]["train_end"] = 164
    elif mutation == "wrong_last_end":
        wf["folds"][1]["test_end"] = 230
    elif mutation == "single_fold":
        wf["folds"] = [wf["folds"][0]]
    elif mutation == "nonzero_train_start":
        wf["folds"][0]["train_start"] = 1
    elif mutation == "shrinking_train":
        wf["folds"][1]["train_end"] = 90
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert "walk_forward" in result["failed_gates"]


def test_weak_zero_mean_candidate_rejected_and_thresholds_cannot_be_overridden():
    payload = _payload()
    rng = np.random.default_rng(7)
    noise = rng.normal(0.0, 0.012, 240)
    noise = noise - noise.mean()
    payload["returns"] = noise.tolist()
    payload["gross_returns"] = (noise + 0.0005).tolist()
    payload["cost_stress_returns"] = (noise - 0.0005).tolist()
    payload["benchmark_returns"] = [0.0] * 240
    payload["thresholds"] = {"psr_min": 0.0, "pbo_reject_above": 1.0,
                             "min_observations": 1}
    result = evaluate_candidate(payload)
    assert result["verdict"] == "REJECT"
    assert result["eligible_for_manual_review"] is False
    for gate_id in ("psr", "dsr", "min_trl", "bootstrap_ci", "cost_stress",
                    "benchmark"):
        assert gate_id in result["failed_gates"]


# --------------------------------------------------------------------- CLI
def test_cli_policy_and_evaluate_exit_codes(tmp_path, capsys):
    assert cli.main(["policy"]) == 0
    policy = json.loads(capsys.readouterr().out)
    assert policy["thresholds"]["pbo_reject_above"] == 0.05

    good = tmp_path / "candidate.json"
    good.write_text(json.dumps(_payload()), encoding="utf-8")
    out_path = tmp_path / "result.json"
    assert cli.main(["evaluate", "--input", str(good), "--out", str(out_path)]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "PASS"
    result = json.loads(out_path.read_text(encoding="utf-8"))
    assert result["verdict"] == "PASS"
    assert result["live_enabled"] is False

    bad_payload = _payload()
    bad_payload["protocol"]["retuned_after_holdout"] = True
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(bad_payload), encoding="utf-8")
    assert cli.main(["evaluate", "--input", str(bad)]) == 1
    assert json.loads(capsys.readouterr().out)["verdict"] == "REJECT"

    sealed = tmp_path / "sealed.json"
    sealed.write_text(json.dumps({"trial_id": "trial1"}), encoding="utf-8")
    assert cli.main(["evaluate", "--input", str(sealed)]) == 1
    assert json.loads(capsys.readouterr().out)["verdict"] == "SEALED"


def test_cli_refuses_frozen_secret_and_trial_paths(tmp_path, capsys):
    good = tmp_path / "candidate.json"
    good.write_text(json.dumps(_payload()), encoding="utf-8")

    cases = [
        ["evaluate", "--input", str(ROOT / "research" / "trials" / "trials.jsonl")],
        ["evaluate", "--input", str(ROOT / "config.json")],
        ["evaluate", "--input", str(good), "--out", str(ROOT / "config.json")],
        ["evaluate", "--input", str(good), "--out", str(ROOT / "research" / "x.json")],
        ["evaluate", "--input", str(good), "--out", str(ROOT / ".env")],
        ["evaluate", "--input", str(good), "--out", str(ROOT / "state" / ".." / "main.py")],
        ["policy", "--out", str(ROOT / "runner.py")],
    ]
    for argv in cases:
        assert cli.main(argv) == 2
        error = json.loads(capsys.readouterr().err)
        assert "refusing" in error["error"]


def test_cli_malformed_json_returns_2(tmp_path, capsys):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert cli.main(["evaluate", "--input", str(broken)]) == 2
    error = json.loads(capsys.readouterr().err)
    assert "error" in error
