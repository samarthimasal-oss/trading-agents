"""Tests for purged splits and multiple-testing statistics."""
from __future__ import annotations

import numpy as np
import pytest

from research import validation


# ------------------------------------------------------------------- splits
def test_purged_folds_tile_the_sample_and_keep_a_gap():
    folds = validation.purged_walk_forward(
        1000, n_splits=4, min_train=200, purge_bars=16, embargo_bars=4,
        min_test=50)
    assert len(folds) == 4
    assert folds[0].train_start == 0
    assert folds[0].train_bars == 200
    assert folds[0].test_start == 220
    assert folds[0].gap_bars == 20
    for fold in folds:
        assert fold.test_bars >= 50
        assert fold.train_end == fold.test_start - 20
        assert fold.train_end <= fold.test_start - fold.purge_bars - fold.embargo_bars
        assert fold.train_indices()[-1] < fold.test_indices()[0]
    assert folds[-1].test_end == 1000
    for left, right in zip(folds, folds[1:]):
        assert left.test_end == right.test_start
        assert right.train_end > left.train_end
    bars = sum(fold.test_bars for fold in folds)
    assert bars == 1000 - 220


def test_purged_folds_reject_short_samples_and_bad_arguments():
    with pytest.raises(ValueError, match="not enough samples"):
        validation.purged_walk_forward(
            300, n_splits=4, min_train=200, purge_bars=16, min_test=50)
    with pytest.raises(ValueError, match="at least two splits"):
        validation.purged_walk_forward(1000, n_splits=1)
    with pytest.raises(ValueError, match="non-negative"):
        validation.purged_walk_forward(1000, purge_bars=-1)
    with pytest.raises(ValueError, match="min_train"):
        validation.purged_walk_forward(1000, min_train=0)


def test_purged_fold_serialises_to_a_report_row():
    fold = validation.purged_walk_forward(
        600, n_splits=2, min_train=200, purge_bars=8, min_test=50)[1]
    row = fold.as_dict()
    assert row["index"] == 1
    assert row["purge_bars"] == 8
    assert row["train_bars"] == fold.train_end
    assert row["gap_bars"] == fold.test_start - fold.train_end


# -------------------------------------------------------------- deflated SR
def test_deflated_sharpe_grows_with_the_number_of_trials():
    rng = np.random.default_rng(7)
    returns = rng.normal(0.01, 0.01, 500)
    single = validation.deflated_sharpe_ratio(returns)
    many = validation.deflated_sharpe_ratio(
        returns, n_trials=10000,
        trial_sharpes=np.linspace(-1.0, 1.0, 100))
    assert single["dsr"] > 0.95
    assert single["significant"]
    assert many["dsr"] < single["dsr"]
    assert many["n_trials"] == 10000
    assert many["sr0"] > 0.0


def test_deflated_sharpe_handles_degenerate_input():
    out = validation.deflated_sharpe_ratio([0.1] * 100)
    assert out["sharpe"] is None
    assert out["dsr"] is None
    assert not out["significant"]
    assert validation.deflated_sharpe_ratio([0.1, 0.2])["dsr"] is None
    with pytest.raises(ValueError, match="at least 1"):
        validation.deflated_sharpe_ratio([0.1, 0.2, 0.3], n_trials=0)


# ---------------------------------------------------------------------- PBO
def test_pbo_is_zero_when_one_config_dominates_every_block():
    matrix = np.array([[1.0, 1.0, 1.0, 1.0],
                       [0.0, 0.0, 0.0, 0.0]])
    out = validation.probability_of_backtest_overfitting(matrix)
    assert out["pbo"] == pytest.approx(0.0)
    assert out["combinations"] == 6


def test_pbo_is_one_when_the_in_sample_winner_reverses():
    matrix = np.array([[10.0, 10.0, -10.0, -10.0],
                       [-10.0, -10.0, 10.0, 10.0]])
    out = validation.probability_of_backtest_overfitting(matrix)
    assert out["pbo"] == pytest.approx(1.0)
    assert out["median_logit"] < 0.0


def test_pbo_rejects_malformed_matrices():
    with pytest.raises(ValueError, match="two configurations"):
        validation.probability_of_backtest_overfitting(np.zeros((1, 4)))
    with pytest.raises(ValueError, match="even number of blocks"):
        validation.probability_of_backtest_overfitting(np.zeros((2, 3)))
    with pytest.raises(ValueError, match="2-D"):
        validation.probability_of_backtest_overfitting(np.zeros(4))


# ------------------------------------------------------------ reality check
def test_reality_check_detects_a_constant_edge():
    returns = np.full((1, 500), 0.001)
    out = validation.reality_check(returns, n_bootstrap=199)
    assert out["p_value"] <= 0.01
    assert out["best_model"] == 0
    assert out["statistic"] > 0.0


def test_reality_check_cannot_reject_a_null_model():
    out = validation.reality_check(np.zeros((2, 200)), n_bootstrap=199)
    assert out["p_value"] == pytest.approx(1.0)


def test_block_bootstrap_indices_stay_in_range():
    rng = np.random.default_rng(3)
    indices = validation.block_indices(37, 5, rng)
    assert indices.shape == (37,)
    assert indices.min() >= 0
    assert indices.max() < 37
    with pytest.raises(ValueError, match="positive"):
        validation.block_indices(0, 5, rng)


# ---------------------------------------------------------------- intervals
def test_wilson_interval_brackets_the_estimate():
    low, high = validation.wilson_interval(50, 100)
    assert low < 0.5 < high
    assert 0.39 < low < 0.42
    assert 0.58 < high < 0.61
    assert validation.wilson_interval(0, 0) == (None, None)


def test_bootstrap_mean_interval_covers_the_mean():
    values = np.arange(100, dtype=float)
    out = validation.bootstrap_mean_interval(values, n_bootstrap=500)
    assert out["low"] <= out["mean"] <= out["high"]
    constant = validation.bootstrap_mean_interval(
        [5.0] * 20, n_bootstrap=50)
    assert constant["low"] == pytest.approx(5.0)
    assert constant["high"] == pytest.approx(5.0)


# -------------------------------------------------------------- calibration
def test_calibration_is_perfect_for_perfect_predictions():
    out = validation.calibration_summary([0.0, 0.0, 1.0, 1.0],
                                         [0, 0, 1, 1])
    assert out["brier"] == pytest.approx(0.0)
    assert out["ece"] == pytest.approx(0.0)
    assert out["n"] == 4


def test_calibration_flags_overconfidence():
    out = validation.calibration_summary([0.9] * 50, [0] * 50)
    assert out["brier"] == pytest.approx(0.81)
    assert out["ece"] == pytest.approx(0.9)
    assert out["base_rate"] == pytest.approx(0.0)
    assert out["bins"][-1]["count"] == 50


def test_calibration_rejects_mismatched_lengths():
    with pytest.raises(ValueError, match="equal length"):
        validation.brier_score([0.1], [0, 1])
    with pytest.raises(ValueError, match="equal length"):
        validation.calibration_curve([0.1], [])
