"""Fail-closed, paper-only research validation gate.

This package is a non-frozen research/validation increment.  It never reads
``config.json``, the trial registry, frozen source directories or ``trial1``
bars, never places orders and never enables live trading.  Passing its gates
only marks a candidate as eligible for manual review; it is not a promise of
profitability and it does not promote any strategy.

The statistical primitives live in :mod:`validation_gate.stats` and the
candidate-level policy gate lives in :mod:`validation_gate.gate`.
"""
from __future__ import annotations

from .gate import (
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
    evaluate_candidate,
    policy_summary,
)
from .stats import (
    circular_block_bootstrap_ci,
    cscv_pbo,
    deflated_sharpe_ratio,
    maximum_drawdown,
    minimum_backtest_length_years,
    minimum_track_record_length,
    probabilistic_sharpe_ratio,
    return_moments,
)

__all__ = [
    "BOOTSTRAP_CONFIDENCE",
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEED",
    "GATE_VERSION",
    "MAX_CSCV_COMBINATIONS",
    "MIN_BOOTSTRAP_BLOCK_SIZE",
    "MIN_BOOTSTRAP_BLOCKS",
    "MIN_BTL_TARGET_SHARPE",
    "MIN_COST_STRESS_MULTIPLIER",
    "MIN_CSCV_BLOCKS",
    "MIN_OBSERVATIONS",
    "MIN_WALK_FORWARD_FOLDS",
    "PBO_REJECT_ABOVE",
    "SEALED_TRIAL_IDS",
    "SEALED_TRIAL_UNTIL_UTC",
    "SIGNIFICANCE",
    "circular_block_bootstrap_ci",
    "cscv_pbo",
    "deflated_sharpe_ratio",
    "evaluate_candidate",
    "maximum_drawdown",
    "minimum_backtest_length_years",
    "minimum_track_record_length",
    "policy_summary",
    "probabilistic_sharpe_ratio",
    "return_moments",
]
