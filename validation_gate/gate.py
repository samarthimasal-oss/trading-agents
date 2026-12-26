"""Deterministic, fail-closed research validation and promotion gate.

Policy summary (all thresholds are fixed in code, not overridable by a
candidate payload):

* ``trial1`` and any payload marked ``sealed`` are refused without evaluating
  numbers.  ``trial1`` stays sealed until 2027-01-27 23:59:00 UTC and belongs
  to its registered evaluator, not this research gate.
* At least 100 finite net-return observations.
* Pre-registration timestamp must strictly precede holdout opening; the
  holdout must be fresh, the sample unspent, and the rule not retuned after
  opening the holdout.
* Every trial in the family must be disclosed (``n_trials``, every trial
  Sharpe, CSCV matrix with one row per trial).  N > 1 requires positive
  cross-trial Sharpe variance.
* PSR >= 0.95 and DSR >= 0.95 against a per-observation zero benchmark.
* Realized observations >= MinTRL at 95% confidence; backtest years >= MinBTL
  for the disclosed trial count with target expected max Sharpe 1.0.
* CSCV PBO <= 0.05 (reject above 0.05 per Bailey et al.) with at least two
  configurations, an even number of blocks >= 4, and finite entries.
* Purged, embargoed, expanding walk-forward metadata: at least two folds,
  ``purge_bars >= label_horizon_bars``, each gap >= purge + embargo, contiguous
  test windows, last test window ends at ``n_observations``.
* Costs included, positive round-trip costs, at least 2x cost stress, positive
  net, gross and cost-stress means, and gross > net (positive cost drag).
* Circular block-bootstrap 95% lower bound for the mean net return > 0.
* Net mean and per-observation Sharpe strictly beat the benchmark.
* A PASS is eligibility for manual paper/forward review only.  It never
  enables live trading, never promotes a strategy automatically and never
  modifies ``config.json``, funded size or the trial registry.
"""
from __future__ import annotations

import copy
import math
from datetime import datetime, timezone
from typing import Any

import numpy as np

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

GATE_VERSION = "1.1"
MIN_OBSERVATIONS = 100
SIGNIFICANCE = 0.95
PBO_REJECT_ABOVE = 0.05
MIN_CSCV_BLOCKS = 4
MAX_CSCV_COMBINATIONS = 20000
MIN_COST_STRESS_MULTIPLIER = 2.0
MIN_WALK_FORWARD_FOLDS = 2
BOOTSTRAP_CONFIDENCE = 0.95
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 42
MIN_BOOTSTRAP_BLOCK_SIZE = 2
MIN_BOOTSTRAP_BLOCKS = 4
MIN_BTL_TARGET_SHARPE = 1.0
SEALED_TRIAL_IDS = frozenset({"trial1"})
SEALED_TRIAL_UNTIL_UTC = "2027-01-27 23:59:00"

PAPER_ONLY_NOTE = (
    "Research validation only. A PASS means eligible for manual paper/forward "
    "review, not live trading, not a profit claim and not an automatic "
    "promotion. Live stays disabled, funded size stays 0.00, config.json, the "
    "trial registry and trial1 are never read or modified by this module."
)

POLICY_SOURCES = (
    {
        "key": "psr_mintrl",
        "citation": "Bailey & Lopez de Prado (2012), The Sharpe Ratio Efficient Frontier, Journal of Risk 15(2)",
        "url": "https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf",
    },
    {
        "key": "dsr",
        "citation": "Bailey & Lopez de Prado (2014), The Deflated Sharpe Ratio, Journal of Portfolio Management 40(5), SSRN 2460551",
        "url": "https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf",
    },
    {
        "key": "pbo_cscv",
        "citation": "Bailey, Borwein, Lopez de Prado & Zhu (2015), The Probability of Backtest Overfitting",
        "url": "https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf",
    },
    {
        "key": "minbtl",
        "citation": "Bailey, Borwein, Lopez de Prado & Zhu (2014), Pseudo-Mathematics and Financial Charlatanism, Notices of the AMS 61(5)",
        "url": "https://www.davidhbailey.com/dhbpapers/backtest-pseudo.pdf",
    },
)


class _EvidenceError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def policy_summary() -> dict[str, Any]:
    """Return the fixed gate policy and its primary-source basis."""
    return copy.deepcopy({
        "policy_version": GATE_VERSION,
        "paper_only": True,
        "live_enabled": False,
        "live_effect": "none",
        "auto_promotion": False,
        "sealed_trial_ids": sorted(SEALED_TRIAL_IDS),
        "sealed_until_utc": SEALED_TRIAL_UNTIL_UTC,
        "thresholds": {
            "min_observations": MIN_OBSERVATIONS,
            "psr_min": SIGNIFICANCE,
            "dsr_min": SIGNIFICANCE,
            "pbo_reject_above": PBO_REJECT_ABOVE,
            "min_cscv_blocks": MIN_CSCV_BLOCKS,
            "min_cscv_configs": 2,
            "max_cscv_combinations": MAX_CSCV_COMBINATIONS,
            "min_cost_stress_multiplier": MIN_COST_STRESS_MULTIPLIER,
            "min_walk_forward_folds": MIN_WALK_FORWARD_FOLDS,
            "bootstrap_confidence": BOOTSTRAP_CONFIDENCE,
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "min_bootstrap_block_size": MIN_BOOTSTRAP_BLOCK_SIZE,
            "min_bootstrap_blocks": MIN_BOOTSTRAP_BLOCKS,
            "min_btl_target_sharpe": MIN_BTL_TARGET_SHARPE,
        },
        "sources": list(POLICY_SOURCES),
        "notes": [
            "PSR/DSR use per-observation returns and benchmark_sr=0; no annualisation is applied.",
            "DSR is PSR with the threshold replaced by the expected maximum across N disclosed trials.",
            "PBO is rejected above 0.05 per Bailey et al.'s customary Neyman-Pearson threshold; the frozen research/validation.py docstring's 0.5 comfort wording is not used. CSCV requires an even block count >= 4; 2-block matrices are refused.",
            "Bootstrap block_size must be >= 2 and <= n_observations // 4 (at least four circular blocks). block_size=1 (i.i.d.) and block_size >= n (zero-width CI) are refused.",
            "DSR requires positive cross-trial Sharpe variance whenever n_trials > 1.",
            "MinTRL is in observations and MinBTL in years; MinBTL is necessary, not sufficient.",
            "Passing any gate never enables live trading or changes config.json, funded size or the trial registry.",
        ],
    })


# --------------------------------------------------------------- validation
def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_utc(value: Any, label: str, problems: list[str]) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{label} must be an ISO-8601 timestamp with timezone")
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        problems.append(f"{label} is not a valid ISO-8601 timestamp")
        return None
    if parsed.tzinfo is None:
        problems.append(f"{label} must include a timezone offset")
        return None
    return parsed.astimezone(timezone.utc)


def _number_list(value: Any, label: str, problems: list[str]) -> list[float] | None:
    if not isinstance(value, list):
        problems.append(f"{label} must be a list of finite numbers")
        return None
    if not value:
        problems.append(f"{label} must not be empty")
        return None
    out: list[float] = []
    for index, item in enumerate(value):
        if not _is_number(item):
            problems.append(f"{label}[{index}] must be a finite number")
            return None
        out.append(float(item))
    return out


def _parse_matrix(value: Any, label: str, problems: list[str]) -> list[list[float]] | None:
    if not isinstance(value, list) or not value:
        problems.append(f"{label} must be a non-empty 2-D list of finite numbers")
        return None
    rows: list[list[float]] = []
    width = None
    for row_index, row in enumerate(value):
        if not isinstance(row, list) or not row:
            problems.append(f"{label}[{row_index}] must be a non-empty list")
            return None
        parsed_row: list[float] = []
        for column_index, item in enumerate(row):
            if not _is_number(item):
                problems.append(
                    f"{label}[{row_index}][{column_index}] must be a finite number")
                return None
            parsed_row.append(float(item))
        if width is None:
            width = len(parsed_row)
        elif len(parsed_row) != width:
            problems.append(f"{label} must have equal-length rows")
            return None
        rows.append(parsed_row)
    return rows


def _parse_payload(payload: dict[str, Any]) -> dict[str, Any]:
    problems: list[str] = []

    def text_field(container: dict, key: str, label: str) -> str | None:
        value = container.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{label} must be a non-empty string")
            return None
        return value.strip()

    candidate_id = text_field(payload, "candidate_id", "candidate_id")
    trial_id = text_field(payload, "trial_id", "trial_id")
    hypothesis = text_field(payload, "hypothesis", "hypothesis")

    protocol_raw = payload.get("protocol")
    protocol: dict[str, Any] = {}
    if not isinstance(protocol_raw, dict):
        problems.append("protocol must be an object")
    else:
        for key in (
            "preregistered", "fresh_holdout", "sample_spent",
            "retuned_after_holdout",
        ):
            value = protocol_raw.get(key)
            if not _is_bool(value):
                problems.append(f"protocol.{key} must be a boolean")
            else:
                protocol[key] = value
        protocol["preregistration_utc"] = _parse_utc(
            protocol_raw.get("preregistration_utc"),
            "protocol.preregistration_utc", problems)
        protocol["holdout_opened_utc"] = _parse_utc(
            protocol_raw.get("holdout_opened_utc"),
            "protocol.holdout_opened_utc", problems)

    family_raw = payload.get("trial_family")
    trial_family: dict[str, Any] = {}
    if not isinstance(family_raw, dict):
        problems.append("trial_family must be an object")
    else:
        n_trials = family_raw.get("n_trials")
        if not _is_int(n_trials) or n_trials < 1:
            problems.append("trial_family.n_trials must be an integer >= 1")
            n_trials = None
        all_disclosed = family_raw.get("all_trials_disclosed")
        if not _is_bool(all_disclosed):
            problems.append("trial_family.all_trials_disclosed must be a boolean")
            all_disclosed = None
        sharpes = _number_list(
            family_raw.get("trial_sharpes"), "trial_family.trial_sharpes",
            problems)
        if n_trials is not None and sharpes is not None and len(sharpes) != n_trials:
            problems.append(
                "trial_family.trial_sharpes must contain exactly n_trials values")
        backtest_years = family_raw.get("backtest_years")
        if not _is_number(backtest_years) or float(backtest_years) <= 0.0:
            problems.append("trial_family.backtest_years must be a positive number")
            backtest_years = None
        trial_family = {
            "n_trials": n_trials,
            "all_trials_disclosed": all_disclosed,
            "trial_sharpes": sharpes,
            "backtest_years": (
                None if backtest_years is None else float(backtest_years)),
        }

    returns = _number_list(payload.get("returns"), "returns", problems)
    gross_returns = _number_list(
        payload.get("gross_returns"), "gross_returns", problems)
    stress_returns = _number_list(
        payload.get("cost_stress_returns"), "cost_stress_returns", problems)
    benchmark_returns = _number_list(
        payload.get("benchmark_returns"), "benchmark_returns", problems)
    if returns is not None:
        for label, values in (
            ("gross_returns", gross_returns),
            ("cost_stress_returns", stress_returns),
            ("benchmark_returns", benchmark_returns),
        ):
            if values is not None and len(values) != len(returns):
                problems.append(f"{label} must have the same length as returns")

    costs_raw = payload.get("costs")
    costs: dict[str, Any] = {}
    if not isinstance(costs_raw, dict):
        problems.append("costs must be an object")
    else:
        included = costs_raw.get("included")
        if not _is_bool(included):
            problems.append("costs.included must be a boolean")
            included = None
        round_trip_bps = costs_raw.get("round_trip_bps")
        if not _is_number(round_trip_bps):
            problems.append("costs.round_trip_bps must be a finite number")
            round_trip_bps = None
        stress_multiplier = costs_raw.get("stress_multiplier")
        if not _is_number(stress_multiplier):
            problems.append("costs.stress_multiplier must be a finite number")
            stress_multiplier = None
        costs = {
            "included": included,
            "round_trip_bps": (
                None if round_trip_bps is None else float(round_trip_bps)),
            "stress_multiplier": (
                None if stress_multiplier is None else float(stress_multiplier)),
        }

    walk_forward_raw = payload.get("walk_forward")
    walk_forward: dict[str, Any] = {}
    if not isinstance(walk_forward_raw, dict):
        problems.append("walk_forward must be an object")
    else:
        for key in ("purge_bars", "embargo_bars", "label_horizon_bars"):
            value = walk_forward_raw.get(key)
            if not _is_int(value) or value < 0:
                problems.append(f"walk_forward.{key} must be an integer >= 0")
        folds_raw = walk_forward_raw.get("folds")
        folds: list[dict[str, int]] = []
        if not isinstance(folds_raw, list):
            problems.append("walk_forward.folds must be a list")
        else:
            for index, fold in enumerate(folds_raw):
                if not isinstance(fold, dict):
                    problems.append(f"walk_forward.folds[{index}] must be an object")
                    continue
                parsed: dict[str, int] = {}
                valid = True
                for key in ("train_start", "train_end", "test_start", "test_end"):
                    value = fold.get(key)
                    if not _is_int(value):
                        problems.append(
                            f"walk_forward.folds[{index}].{key} must be an integer")
                        valid = False
                    else:
                        parsed[key] = value
                if valid:
                    folds.append(parsed)
        walk_forward = {
            "purge_bars": walk_forward_raw.get("purge_bars"),
            "embargo_bars": walk_forward_raw.get("embargo_bars"),
            "label_horizon_bars": walk_forward_raw.get("label_horizon_bars"),
            "folds": folds,
        }

    cscv_raw = payload.get("cscv")
    matrix = None
    if not isinstance(cscv_raw, dict):
        problems.append("cscv must be an object")
    else:
        matrix = _parse_matrix(cscv_raw.get("matrix"), "cscv.matrix", problems)

    block_size = MIN_BOOTSTRAP_BLOCK_SIZE
    bootstrap_raw = payload.get("bootstrap")
    if bootstrap_raw is not None:
        if not isinstance(bootstrap_raw, dict):
            problems.append("bootstrap must be an object when provided")
        else:
            unknown = sorted(set(bootstrap_raw) - {"block_size"})
            if unknown:
                problems.append(
                    "bootstrap only accepts block_size; policy parameters are fixed "
                    f"(got {', '.join(unknown)})")
            if "block_size" in bootstrap_raw:
                value = bootstrap_raw.get("block_size")
                if not _is_int(value) or value < MIN_BOOTSTRAP_BLOCK_SIZE:
                    problems.append(
                        "bootstrap.block_size must be an integer >= "
                        f"{MIN_BOOTSTRAP_BLOCK_SIZE}")
                else:
                    block_size = int(value)
    if returns is not None:
        max_block_size = len(returns) // MIN_BOOTSTRAP_BLOCKS
        if block_size > max_block_size:
            problems.append(
                "bootstrap.block_size must be <= n_observations // "
                f"{MIN_BOOTSTRAP_BLOCKS} ({max_block_size}) so at least "
                f"{MIN_BOOTSTRAP_BLOCKS} circular blocks are resampled; got "
                f"{block_size}")

    if problems:
        raise _EvidenceError(problems)
    return {
        "candidate_id": candidate_id,
        "trial_id": trial_id,
        "hypothesis": hypothesis,
        "protocol": protocol,
        "trial_family": trial_family,
        "returns": returns,
        "gross_returns": gross_returns,
        "cost_stress_returns": stress_returns,
        "benchmark_returns": benchmark_returns,
        "costs": costs,
        "walk_forward": walk_forward,
        "cscv": {"matrix": matrix},
        "bootstrap_block_size": block_size,
    }


# ------------------------------------------------------------ calculations
def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None:
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _flat_zero_sharpe(values: list[float], moments: dict) -> float | None:
    if moments.get("sharpe") is not None:
        return float(moments["sharpe"])
    mean = moments.get("mean")
    sd = moments.get("sd")
    if mean is not None and sd is not None and sd <= max(1e-15, abs(mean) * 1e-12):
        return 0.0 if abs(mean) <= 1e-15 else None
    return None


def _check_walk_forward(
    walk_forward: dict[str, Any], n_observations: int,
) -> dict[str, Any]:
    purge = int(walk_forward["purge_bars"])
    embargo = int(walk_forward["embargo_bars"])
    label = int(walk_forward["label_horizon_bars"])
    folds = list(walk_forward["folds"])
    violations: list[str] = []
    rows: list[dict[str, int]] = []

    if len(folds) < MIN_WALK_FORWARD_FOLDS:
        violations.append(
            f"need at least {MIN_WALK_FORWARD_FOLDS} folds, got {len(folds)}")
    if purge < label:
        violations.append(
            f"purge_bars {purge} must be >= label_horizon_bars {label}")

    previous: dict[str, int] | None = None
    for index, fold in enumerate(folds):
        train_start = int(fold["train_start"])
        train_end = int(fold["train_end"])
        test_start = int(fold["test_start"])
        test_end = int(fold["test_end"])
        gap = test_start - train_end
        rows.append({
            "index": index,
            "train_start": train_start,
            "train_end": train_end,
            "test_start": test_start,
            "test_end": test_end,
            "gap_bars": gap,
            "train_bars": max(0, train_end - train_start),
            "test_bars": max(0, test_end - test_start),
        })
        if train_start != 0:
            violations.append(
                f"fold {index}: expanding walk-forward train_start must be 0")
        if train_end <= train_start:
            violations.append(
                f"fold {index}: train_end must be greater than train_start")
        if test_end <= test_start:
            violations.append(
                f"fold {index}: test_end must be greater than test_start")
        if test_end > n_observations:
            violations.append(
                f"fold {index}: test_end {test_end} exceeds n_observations {n_observations}")
        if gap < purge + embargo:
            violations.append(
                f"fold {index}: gap {gap} < purge_bars + embargo_bars {purge + embargo}")
        if previous is not None:
            if train_end <= previous["train_end"]:
                violations.append(
                    f"fold {index}: train_end must strictly expand")
            if test_start != previous["test_end"]:
                violations.append(
                    f"fold {index}: test windows must be contiguous "
                    f"(expected start {previous['test_end']}, got {test_start})")
        previous = fold
    if folds and int(folds[-1]["test_end"]) != n_observations:
        violations.append(
            f"last fold test_end {folds[-1]['test_end']} must equal "
            f"n_observations {n_observations}")

    return {
        "purge_bars": purge,
        "embargo_bars": embargo,
        "label_horizon_bars": label,
        "n_folds": len(folds),
        "total_test_bars": int(sum(row["test_bars"] for row in rows)),
        "folds": rows,
        "violations": violations,
    }


def _gate(
    gate_id: str,
    label: str,
    passed: bool,
    observed: Any,
    threshold: Any,
    reason: str | None = None,
) -> dict[str, Any]:
    return {
        "id": gate_id,
        "label": label,
        "passed": bool(passed),
        "status": "pass" if passed else "fail",
        "observed": observed,
        "threshold": threshold,
        "reason": reason or ("passed" if passed else "gate failed"),
    }


def _base_result(
    candidate_id: str | None, trial_id: str | None, verdict: str,
) -> dict[str, Any]:
    return {
        "gate_version": GATE_VERSION,
        "policy": policy_summary(),
        "candidate_id": candidate_id,
        "trial_id": trial_id,
        "verdict": verdict,
        "eligible_for_manual_review": False,
        "paper_only": True,
        "live_enabled": False,
        "live_effect": "none",
        "auto_promotion": False,
        "action": "none",
        "note": PAPER_ONLY_NOTE,
        "metrics": {},
        "gates": [],
        "failed_gates": [],
        "reasons": [],
        "problems": [],
    }


def evaluate_candidate(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one candidate payload and return a fail-closed JSON result.

    Verdicts:
    * ``SEALED`` - trial id in ``SEALED_TRIAL_IDS`` or payload marked sealed;
      no numeric evidence is evaluated.
    * ``INCOMPLETE`` - missing or malformed evidence; nothing is promoted.
    * ``REJECT`` - evidence parsed, but at least one gate failed.
    * ``PASS`` - every gate passed; eligible for manual paper/forward review
      only.  Always ``live_enabled=False`` and ``live_effect="none"``.
    """
    if not isinstance(payload, dict):
        result = _base_result(None, None, "INCOMPLETE")
        result["problems"] = ["evidence payload must be a JSON object"]
        result["reasons"] = list(result["problems"])
        return result

    raw_trial_id = payload.get("trial_id")
    raw_candidate_id = payload.get("candidate_id")
    candidate_id = raw_candidate_id if isinstance(raw_candidate_id, str) else None
    trial_id = raw_trial_id if isinstance(raw_trial_id, str) else None

    sealed_hit = (
        payload.get("sealed") is True
        or (trial_id is not None and trial_id.strip().lower() in SEALED_TRIAL_IDS)
    )
    if sealed_hit:
        result = _base_result(candidate_id, trial_id, "SEALED")
        result["sealed_until_utc"] = SEALED_TRIAL_UNTIL_UTC
        result["reasons"] = [
            "sealed trial refused without evaluating numbers; trial1 stays "
            f"sealed until {SEALED_TRIAL_UNTIL_UTC} UTC and must use its "
            "registered evaluator"
        ]
        return result

    try:
        evidence = _parse_payload(payload)
    except _EvidenceError as exc:
        result = _base_result(candidate_id, trial_id, "INCOMPLETE")
        result["problems"] = list(exc.problems)
        result["reasons"] = list(exc.problems)
        return result

    returns = np.asarray(evidence["returns"], dtype=float)
    gross = np.asarray(evidence["gross_returns"], dtype=float)
    stress = np.asarray(evidence["cost_stress_returns"], dtype=float)
    benchmark = np.asarray(evidence["benchmark_returns"], dtype=float)
    n = int(returns.size)

    net_moments = return_moments(returns)
    gross_moments = return_moments(gross)
    stress_moments = return_moments(stress)
    benchmark_moments = return_moments(benchmark)
    net_mean = float(net_moments["mean"])
    gross_mean = float(gross_moments["mean"])
    stress_mean = float(stress_moments["mean"])
    benchmark_mean = float(benchmark_moments["mean"])
    net_sharpe = net_moments["sharpe"]
    benchmark_sharpe = _flat_zero_sharpe(evidence["benchmark_returns"], benchmark_moments)

    bootstrap = circular_block_bootstrap_ci(
        returns,
        block_size=evidence["bootstrap_block_size"],
        n_bootstrap=BOOTSTRAP_RESAMPLES,
        confidence=BOOTSTRAP_CONFIDENCE,
        seed=BOOTSTRAP_SEED,
    )
    psr = probabilistic_sharpe_ratio(returns, benchmark_sr=0.0)
    n_trials = int(evidence["trial_family"]["n_trials"])
    trial_sharpes = evidence["trial_family"]["trial_sharpes"]
    dsr = deflated_sharpe_ratio(
        returns, n_trials=n_trials, trial_sharpes=trial_sharpes,
        benchmark_sr=0.0)
    min_trl = minimum_track_record_length(
        returns, benchmark_sr=0.0, confidence=SIGNIFICANCE)
    min_btl = minimum_backtest_length_years(
        n_trials, target_expected_max_sharpe=MIN_BTL_TARGET_SHARPE)

    pbo_error = None
    cscv_matrix = evidence["cscv"]["matrix"]
    cscv_blocks = len(cscv_matrix[0]) if cscv_matrix else 0
    if cscv_blocks < MIN_CSCV_BLOCKS:
        pbo = None
        pbo_error = (
            f"CSCV needs at least {MIN_CSCV_BLOCKS} blocks, got {cscv_blocks}")
    else:
        try:
            pbo = cscv_pbo(
                cscv_matrix,
                max_combinations=MAX_CSCV_COMBINATIONS,
            )
        except ValueError as exc:
            pbo = None
            pbo_error = str(exc)

    walk_forward = _check_walk_forward(
        evidence["walk_forward"], n_observations=n)
    drawdown = maximum_drawdown(returns)
    cost_drag = gross_mean - net_mean
    break_even_multiplier = (
        gross_mean / cost_drag if cost_drag > 0.0 and gross_mean > 0.0 else None)

    metrics: dict[str, Any] = {
        "n_observations": n,
        "mean_net": _round(net_mean, 8),
        "mean_gross": _round(gross_mean, 8),
        "mean_cost_stress": _round(stress_mean, 8),
        "mean_benchmark": _round(benchmark_mean, 8),
        "cost_drag_per_period": _round(cost_drag, 8),
        "break_even_cost_multiplier": _round(break_even_multiplier, 6),
        "sharpe_net": _round(net_sharpe, 6),
        "sharpe_benchmark": _round(benchmark_sharpe, 6),
        "skew_net": _round(net_moments.get("skew"), 6),
        "kurtosis_net": _round(net_moments.get("kurtosis"), 6),
        "max_drawdown_pct": _round(
            None if drawdown is None else drawdown * 100.0, 4),
        "psr": _round(psr.get("probability"), 6),
        "dsr": _round(dsr.get("dsr"), 6),
        "dsr_sr0": _round(dsr.get("sr0"), 6),
        "trial_sharpe_variance": _round(
            dsr.get("trial_sharpe_variance"), 8),
        "n_trials": n_trials,
        "backtest_years": evidence["trial_family"]["backtest_years"],
        "min_trl_observations": _round(
            min_trl.get("min_trl_observations"), 4),
        "min_trl_ceil": min_trl.get("min_trl_ceil"),
        "min_btl_years": _round(min_btl.get("min_btl_years"), 6),
        "min_btl_upper_bound_years": _round(
            min_btl.get("upper_bound_years"), 6),
        "bootstrap": {
            "mean": _round(bootstrap.get("mean"), 8),
            "low": _round(bootstrap.get("low"), 8),
            "high": _round(bootstrap.get("high"), 8),
            "confidence": bootstrap.get("confidence"),
            "block_size": bootstrap.get("block_size"),
            "n_bootstrap": bootstrap.get("n_bootstrap"),
            "seed": bootstrap.get("seed"),
        },
        "pbo": None if pbo is None else {
            "pbo": _round(pbo.get("pbo"), 6),
            "combinations": pbo.get("combinations"),
            "n_configs": pbo.get("n_configs"),
            "n_blocks": pbo.get("n_blocks"),
            "median_logit": _round(pbo.get("median_logit"), 6),
            "error": None,
        },
        "walk_forward": {
            "purge_bars": walk_forward["purge_bars"],
            "embargo_bars": walk_forward["embargo_bars"],
            "label_horizon_bars": walk_forward["label_horizon_bars"],
            "n_folds": walk_forward["n_folds"],
            "total_test_bars": walk_forward["total_test_bars"],
            "violations": walk_forward["violations"],
        },
    }
    if pbo is None:
        metrics["pbo"] = {"pbo": None, "error": pbo_error}

    gates: list[dict[str, Any]] = []

    gates.append(_gate(
        "min_observations",
        "Enough finite net-return observations",
        n >= MIN_OBSERVATIONS,
        {"n_observations": n},
        {"min_observations": MIN_OBSERVATIONS},
        None if n >= MIN_OBSERVATIONS else f"need >= {MIN_OBSERVATIONS} observations, got {n}",
    ))

    protocol = evidence["protocol"]
    protocol_failures: list[str] = []
    if not protocol["preregistered"]:
        protocol_failures.append("preregistered is false")
    if not protocol["fresh_holdout"]:
        protocol_failures.append("holdout is not marked fresh")
    if protocol["sample_spent"]:
        protocol_failures.append("sample is already spent")
    if protocol["retuned_after_holdout"]:
        protocol_failures.append("rule was retuned after opening the holdout")
    if protocol["preregistration_utc"] >= protocol["holdout_opened_utc"]:
        protocol_failures.append(
            "preregistration_utc must strictly precede holdout_opened_utc")
    gates.append(_gate(
        "protocol",
        "Pre-registered fresh holdout, no post-holdout tuning",
        not protocol_failures,
        {
            "preregistered": protocol["preregistered"],
            "fresh_holdout": protocol["fresh_holdout"],
            "sample_spent": protocol["sample_spent"],
            "retuned_after_holdout": protocol["retuned_after_holdout"],
            "preregistration_utc": protocol["preregistration_utc"].isoformat().replace("+00:00", "Z"),
            "holdout_opened_utc": protocol["holdout_opened_utc"].isoformat().replace("+00:00", "Z"),
        },
        {
            "preregistered": True,
            "fresh_holdout": True,
            "sample_spent": False,
            "retuned_after_holdout": False,
            "preregistration_before_holdout": True,
        },
        "; ".join(protocol_failures) if protocol_failures else None,
    ))

    family = evidence["trial_family"]
    matrix_configs = len(evidence["cscv"]["matrix"])
    disclosure_failures: list[str] = []
    if not family["all_trials_disclosed"]:
        disclosure_failures.append("all_trials_disclosed is false")
    variance = dsr.get("trial_sharpe_variance")
    if n_trials > 1 and not (variance is not None and variance > 0.0):
        disclosure_failures.append(
            "n_trials > 1 requires positive cross-trial Sharpe variance")
    if matrix_configs != n_trials:
        disclosure_failures.append(
            f"CSCV matrix has {matrix_configs} configs but n_trials is {n_trials}; "
            "every disclosed trial/config must be included")
    gates.append(_gate(
        "trial_disclosure",
        "Every trial in the family is disclosed and included",
        not disclosure_failures,
        {
            "n_trials": n_trials,
            "trial_sharpes_disclosed": len(family["trial_sharpes"]),
            "all_trials_disclosed": family["all_trials_disclosed"],
            "trial_sharpe_variance": _round(variance, 8),
            "cscv_configs": matrix_configs,
        },
        {
            "all_trials_disclosed": True,
            "trial_sharpes_length": n_trials,
            "positive_variance_when_n_gt_1": True,
            "cscv_configs_equals_n_trials": True,
        },
        "; ".join(disclosure_failures) if disclosure_failures else None,
    ))

    btl_years = float(min_btl["min_btl_years"])
    backtest_years = float(family["backtest_years"])
    gates.append(_gate(
        "min_btl",
        "Backtest length at least MinBTL for disclosed trials",
        backtest_years >= btl_years,
        {
            "backtest_years": backtest_years,
            "min_btl_years": _round(btl_years, 6),
            "upper_bound_years": _round(min_btl["upper_bound_years"], 6),
        },
        {"min_btl_years": _round(btl_years, 6),
         "target_expected_max_sharpe": MIN_BTL_TARGET_SHARPE},
        None if backtest_years >= btl_years else (
            f"backtest_years {backtest_years} < MinBTL {_round(btl_years, 3)}"),
    ))

    psr_value = psr.get("probability")
    psr_ok = psr_value is not None and float(psr_value) >= SIGNIFICANCE
    gates.append(_gate(
        "psr",
        "Probabilistic Sharpe Ratio at least 0.95",
        psr_ok,
        _round(psr_value, 6),
        {"psr_min": SIGNIFICANCE, "benchmark_sr": 0.0},
        None if psr_ok else (
            "PSR undefined (degenerate moments or too few observations)"
            if psr_value is None else
            f"PSR {_round(psr_value, 4)} < {SIGNIFICANCE}"),
    ))

    dsr_value = dsr.get("dsr")
    dsr_variance = dsr.get("trial_sharpe_variance")
    dsr_variance_ok = n_trials == 1 or (
        dsr_variance is not None and float(dsr_variance) > 0.0)
    dsr_ok = (
        dsr_variance_ok
        and dsr_value is not None
        and float(dsr_value) >= SIGNIFICANCE
    )
    if not dsr_variance_ok:
        dsr_reason = (
            "DSR undefined: n_trials > 1 requires positive cross-trial "
            "Sharpe variance")
    elif dsr_value is None:
        dsr_reason = "DSR undefined (degenerate moments or too few observations)"
    elif not dsr_ok:
        dsr_reason = f"DSR {_round(dsr_value, 4)} < {SIGNIFICANCE}"
    else:
        dsr_reason = None
    gates.append(_gate(
        "dsr",
        "Deflated Sharpe Ratio at least 0.95",
        dsr_ok,
        _round(dsr_value, 6),
        {"dsr_min": SIGNIFICANCE, "n_trials": n_trials,
         "sr0": _round(dsr.get("sr0"), 6)},
        dsr_reason,
    ))

    required_obs = min_trl.get("min_trl_observations")
    trl_ok = required_obs is not None and n >= float(required_obs)
    gates.append(_gate(
        "min_trl",
        "Track record at least MinTRL at 95% confidence",
        trl_ok,
        {"n_observations": n,
         "min_trl_observations": _round(required_obs, 4)},
        {"confidence": SIGNIFICANCE, "benchmark_sr": 0.0},
        None if trl_ok else (
            "MinTRL undefined (Sharpe <= 0 or degenerate moments)"
            if required_obs is None else
            f"n {n} < MinTRL {_round(required_obs, 2)}"),
    ))

    boot_low = bootstrap.get("low")
    boot_ok = boot_low is not None and float(boot_low) > 0.0
    gates.append(_gate(
        "bootstrap_ci",
        "Bootstrap 95% lower bound for mean net return above zero",
        boot_ok,
        {"mean": _round(bootstrap.get("mean"), 8),
         "low": _round(boot_low, 8),
         "high": _round(bootstrap.get("high"), 8)},
        {"confidence": BOOTSTRAP_CONFIDENCE, "low_gt": 0.0,
         "n_bootstrap": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED,
         "block_size": evidence["bootstrap_block_size"]},
        None if boot_ok else (
            "bootstrap lower bound undefined" if boot_low is None else
            f"bootstrap lower bound {_round(boot_low, 6)} <= 0"),
    ))

    costs = evidence["costs"]
    cost_failures: list[str] = []
    if not costs["included"]:
        cost_failures.append("costs.included is false")
    if costs["round_trip_bps"] <= 0.0:
        cost_failures.append("costs.round_trip_bps must be positive")
    if costs["stress_multiplier"] < MIN_COST_STRESS_MULTIPLIER:
        cost_failures.append(
            f"costs.stress_multiplier {costs['stress_multiplier']} < "
            f"{MIN_COST_STRESS_MULTIPLIER}")
    if net_mean <= 0.0:
        cost_failures.append("net mean must be positive")
    if gross_mean <= net_mean:
        cost_failures.append("gross mean must exceed net mean (positive cost drag)")
    if stress_mean <= 0.0:
        cost_failures.append("cost-stress mean must stay positive")
    if stress_mean > net_mean + 1e-12:
        cost_failures.append("cost-stress mean cannot exceed baseline net mean")
    gates.append(_gate(
        "cost_stress",
        "Costs included, 2x stress positive, break-even reported",
        not cost_failures,
        {
            "included": costs["included"],
            "round_trip_bps": costs["round_trip_bps"],
            "stress_multiplier": costs["stress_multiplier"],
            "mean_gross": _round(gross_mean, 8),
            "mean_net": _round(net_mean, 8),
            "mean_cost_stress": _round(stress_mean, 8),
            "cost_drag_per_period": _round(cost_drag, 8),
            "break_even_cost_multiplier": _round(break_even_multiplier, 6),
        },
        {
            "included": True,
            "round_trip_bps_gt": 0.0,
            "stress_multiplier_gte": MIN_COST_STRESS_MULTIPLIER,
            "mean_gross_gt_net_gt_0": True,
            "mean_cost_stress_gt_0": True,
        },
        "; ".join(cost_failures) if cost_failures else None,
    ))

    benchmark_failures: list[str] = []
    if net_mean <= benchmark_mean:
        benchmark_failures.append(
            f"net mean {_round(net_mean, 6)} <= benchmark mean "
            f"{_round(benchmark_mean, 6)}")
    if net_sharpe is None:
        benchmark_failures.append("net Sharpe undefined")
    elif benchmark_sharpe is None:
        benchmark_failures.append("benchmark Sharpe undefined")
    elif net_sharpe <= benchmark_sharpe:
        benchmark_failures.append(
            f"net Sharpe {_round(net_sharpe, 6)} <= benchmark Sharpe "
            f"{_round(benchmark_sharpe, 6)}")
    gates.append(_gate(
        "benchmark",
        "Net mean and Sharpe strictly beat the benchmark",
        not benchmark_failures,
        {
            "mean_net": _round(net_mean, 8),
            "mean_benchmark": _round(benchmark_mean, 8),
            "sharpe_net": _round(net_sharpe, 6),
            "sharpe_benchmark": _round(benchmark_sharpe, 6),
        },
        {"mean_net_gt_benchmark": True, "sharpe_net_gt_benchmark": True},
        "; ".join(benchmark_failures) if benchmark_failures else None,
    ))

    if pbo is None:
        pbo_ok = False
        pbo_observed = None
        pbo_reason = f"CSCV PBO unavailable: {pbo_error}"
    else:
        pbo_value = float(pbo["pbo"])
        pbo_ok = pbo_value <= PBO_REJECT_ABOVE
        pbo_observed = {
            "pbo": _round(pbo_value, 6),
            "n_configs": pbo["n_configs"],
            "n_blocks": pbo["n_blocks"],
            "combinations": pbo["combinations"],
            "median_logit": _round(pbo["median_logit"], 6),
        }
        pbo_reason = None if pbo_ok else (
            f"PBO {_round(pbo_value, 4)} > {PBO_REJECT_ABOVE}")
    gates.append(_gate(
        "pbo",
        "CSCV Probability of Backtest Overfitting at most 0.05",
        pbo_ok,
        pbo_observed,
        {"pbo_reject_above": PBO_REJECT_ABOVE, "min_blocks": MIN_CSCV_BLOCKS,
         "min_configs": 2},
        pbo_reason,
    ))

    wf_ok = not walk_forward["violations"]
    gates.append(_gate(
        "walk_forward",
        "Purged, embargoed, expanding walk-forward metadata",
        wf_ok,
        {
            "n_folds": walk_forward["n_folds"],
            "total_test_bars": walk_forward["total_test_bars"],
            "purge_bars": walk_forward["purge_bars"],
            "embargo_bars": walk_forward["embargo_bars"],
            "label_horizon_bars": walk_forward["label_horizon_bars"],
            "violations": walk_forward["violations"],
        },
        {
            "min_folds": MIN_WALK_FORWARD_FOLDS,
            "purge_bars_gte_label_horizon_bars": True,
            "gap_bars_gte_purge_plus_embargo": True,
            "expanding_train_start_0": True,
            "contiguous_non_overlapping_tests": True,
            "last_test_end_equals_n_observations": True,
        },
        "; ".join(walk_forward["violations"]) if walk_forward["violations"] else None,
    ))

    failed = [gate for gate in gates if not gate["passed"]]
    failed_ids = [gate["id"] for gate in failed]
    result = _base_result(evidence["candidate_id"], evidence["trial_id"], "PASS")
    result["metrics"] = metrics
    result["gates"] = gates
    result["failed_gates"] = failed_ids
    if failed:
        result["verdict"] = "REJECT"
        result["reasons"] = [f"{gate['id']}: {gate['reason']}" for gate in failed]
    else:
        result["eligible_for_manual_review"] = True
        result["reasons"] = [
            "all research gates passed: eligible for manual paper/forward "
            "review only; live remains disabled and no automatic promotion occurs"
        ]
    return result
