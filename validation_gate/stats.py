"""Primary-source statistical primitives for the fail-closed gate.

Formulas follow the published papers directly:

* PSR / MinTRL: Bailey & Lopez de Prado (2012), "The Sharpe Ratio Efficient
  Frontier", Journal of Risk 15(2), preprint
  https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf
* DSR: Bailey & Lopez de Prado (2014), "The Deflated Sharpe Ratio: Correcting
  for Selection Bias, Backtest Overfitting and Non-Normality", Journal of
  Portfolio Management 40(5), SSRN 2460551; preprint
  https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
* PBO / CSCV: Bailey, Borwein, Lopez de Prado & Zhu (2015), "The Probability of
  Backtest Overfitting", preprint
  https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
* MinBTL: Bailey, Borwein, Lopez de Prado & Zhu (2014), "Pseudo-Mathematics and
  Financial Charlatanism: The Effects of Backtest Overfitting on Out-of-Sample
  Performance", Notices of the AMS 61(5), preprint
  https://www.davidhbailey.com/dhbpapers/backtest-pseudo.pdf

These functions are dependency-light (NumPy + standard library) and are
research-only.  They do not import or modify the frozen ``research`` package.
"""
from __future__ import annotations

import itertools
import math
import statistics
from typing import Sequence

import numpy as np

EULER_GAMMA = 0.5772156649015329


# ------------------------------------------------------------------ helpers
def finite(values) -> np.ndarray:
    """Return a flat float array with non-finite observations removed."""
    array = np.asarray(values, dtype=float).reshape(-1)
    return array[np.isfinite(array)]


def _norm_cdf(value: float) -> float:
    return 0.5 * (1.0 + math.erf(float(value) / math.sqrt(2.0)))


def _norm_ppf(probability: float) -> float:
    return statistics.NormalDist().inv_cdf(float(probability))


def return_moments(values) -> dict:
    """Per-observation mean, Sharpe, skewness and raw kurtosis.

    The Sharpe ratio is not annualised.  Skewness is the third standardised
    central moment; kurtosis is the raw (Pearson) fourth moment, so a Normal
    sample has kurtosis 3.  This matches the PSR/DSR denominator in the source
    paper: ``1 - skew*SR + ((kurtosis - 1) / 4) * SR^2``.
    """
    sample = finite(values)
    n = int(sample.size)
    out = {
        "n": n,
        "mean": None,
        "sd": None,
        "sharpe": None,
        "skew": None,
        "kurtosis": None,
    }
    if n == 0:
        return out
    mean = float(sample.mean())
    out["mean"] = mean
    if n < 2:
        return out
    sd = float(sample.std(ddof=1))
    out["sd"] = sd
    if sd <= max(1e-15, abs(mean) * 1e-12) or not math.isfinite(sd):
        return out
    out["sharpe"] = mean / sd
    z = (sample - mean) / sd
    out["skew"] = float(np.mean(z ** 3))
    out["kurtosis"] = float(np.mean(z ** 4))
    return out


def _sharpe_denominator_sq(moments: dict) -> float | None:
    sharpe = moments.get("sharpe")
    if sharpe is None:
        return None
    skew = float(moments.get("skew") or 0.0)
    kurt = float(moments.get("kurtosis") or 3.0)
    denominator_sq = 1.0 - skew * sharpe + ((kurt - 1.0) / 4.0) * sharpe * sharpe
    if not math.isfinite(denominator_sq) or denominator_sq <= 0.0:
        return None
    return denominator_sq


def _psr_from_moments(moments: dict, threshold: float) -> dict:
    n = int(moments.get("n") or 0)
    sharpe = moments.get("sharpe")
    out = {
        "n": n,
        "sharpe": None if sharpe is None else float(sharpe),
        "threshold_sr": float(threshold),
        "denominator_sq": None,
        "z": None,
        "probability": None,
    }
    if sharpe is None or n < 3:
        return out
    denominator_sq = _sharpe_denominator_sq(moments)
    if denominator_sq is None:
        return out
    z = ((float(sharpe) - float(threshold)) * math.sqrt(n - 1)
         / math.sqrt(denominator_sq))
    out.update({
        "denominator_sq": denominator_sq,
        "z": float(z),
        "probability": float(_norm_cdf(z)),
    })
    return out


# --------------------------------------------------------------- PSR / DSR
def probabilistic_sharpe_ratio(values, *, benchmark_sr: float = 0.0) -> dict:
    """Probability that the true Sharpe ratio exceeds ``benchmark_sr``.

    Uses the full sample length and first four moments.  ``benchmark_sr`` is
    per-observation, matching the return frequency; no annualisation is done
    here.
    """
    moments = return_moments(values)
    result = _psr_from_moments(moments, benchmark_sr)
    result["skew"] = moments.get("skew")
    result["kurtosis"] = moments.get("kurtosis")
    return result


def deflated_sharpe_ratio(
    values,
    *,
    n_trials: int = 1,
    trial_sharpes: Sequence[float] | None = None,
    benchmark_sr: float = 0.0,
) -> dict:
    """Deflated Sharpe Ratio across a family of trials.

    ``trial_sharpes`` are the per-observation Sharpe ratios of every trial in
    the family (including failed or abandoned variants).  When ``n_trials`` is
    greater than one, the cross-trial variance is required to estimate the
    expected maximum Sharpe ratio under the multiple-testing null.
    """
    moments = return_moments(values)
    n = int(moments["n"])
    sharpe = moments["sharpe"]
    out = {
        "n": n,
        "sharpe": None if sharpe is None else float(sharpe),
        "sr0": None,
        "dsr": None,
        "z": None,
        "n_trials": 0,
        "trial_sharpe_variance": None,
        "benchmark_sr": float(benchmark_sr),
    }
    n_trials = int(n_trials)
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    out["n_trials"] = n_trials

    variance = 0.0
    if trial_sharpes is not None:
        trial_values = finite(trial_sharpes)
        if trial_values.size >= 2:
            variance = float(np.var(trial_values, ddof=1))
    out["trial_sharpe_variance"] = variance

    if sharpe is None or n < 3:
        return out

    if n_trials > 1:
        if not (variance > 0.0 and math.isfinite(variance)):
            # Multiple trials without disclosed cross-trial variance cannot be
            # deflated honestly; return an undefined DSR rather than treating
            # the expected maximum as zero.
            return out
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        expected_max = math.sqrt(variance) * (
            (1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2
        )
    else:
        expected_max = 0.0
    # The deflated threshold never sits below the user-supplied benchmark.
    expected_max = max(expected_max, float(benchmark_sr or 0.0))

    denominator_sq = _sharpe_denominator_sq(moments)
    if denominator_sq is None:
        return out
    z = ((float(sharpe) - expected_max) * math.sqrt(n - 1)
         / math.sqrt(denominator_sq))
    out.update({
        "sr0": float(expected_max),
        "z": float(z),
        "dsr": float(_norm_cdf(z)),
    })
    return out


# -------------------------------------------------------- MinTRL / MinBTL
def minimum_track_record_length(
    values,
    *,
    benchmark_sr: float = 0.0,
    confidence: float = 0.95,
) -> dict:
    """Minimum number of observations needed to reject SR <= ``benchmark_sr``.

    Returns the continuous requirement (Eq. 13 of Bailey & Lopez de Prado,
    2012) and its ceiling.  ``confidence`` is one-sided in (0, 1); a 95%
    confidence uses ``Phi^-1(0.95)``.  MinTRL is in observations, not years.
    """
    if not 0.0 < float(confidence) < 1.0:
        raise ValueError("confidence must be between 0 and 1")
    moments = return_moments(values)
    sharpe = moments.get("sharpe")
    out = {
        "n": int(moments.get("n") or 0),
        "sharpe": None if sharpe is None else float(sharpe),
        "benchmark_sr": float(benchmark_sr),
        "confidence": float(confidence),
        "min_trl_observations": None,
        "min_trl_ceil": None,
        "z_alpha": _norm_ppf(confidence),
    }
    if sharpe is None or int(moments.get("n") or 0) < 3:
        return out
    excess = float(sharpe) - float(benchmark_sr)
    denominator_sq = _sharpe_denominator_sq(moments)
    if denominator_sq is None or excess <= 0.0:
        return out
    required = 1.0 + denominator_sq * ((out["z_alpha"] / excess) ** 2)
    out["min_trl_observations"] = float(required)
    out["min_trl_ceil"] = int(math.ceil(required))
    return out


def minimum_backtest_length_years(
    n_trials: int,
    *,
    target_expected_max_sharpe: float = 1.0,
) -> dict:
    """MinBTL in years for ``n_trials`` independent configs (Eq. 3.2).

    With a target expected maximum in-sample annualized Sharpe of 1, the paper
    reports that 5 years of data allow about 45 independent configurations.
    The upper bound ``2 ln(N) / E[max]^2`` is also returned.  MinBTL is a
    necessary, not sufficient, condition.
    """
    n_trials = int(n_trials)
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    target = float(target_expected_max_sharpe)
    if not math.isfinite(target) or target <= 0.0:
        raise ValueError("target_expected_max_sharpe must be positive")
    if n_trials == 1:
        expected_max = 0.0
        min_btl = 0.0
        upper_bound = 0.0
    else:
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        expected_max = ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)
        min_btl = (expected_max / target) ** 2
        upper_bound = 2.0 * math.log(n_trials) / (target ** 2)
    return {
        "n_trials": n_trials,
        "target_expected_max_sharpe": target,
        "expected_max_standardized": float(expected_max),
        "min_btl_years": float(min_btl),
        "upper_bound_years": float(upper_bound),
    }


# --------------------------------------------------------------- CSCV PBO
def cscv_pbo(
    performance,
    *,
    max_combinations: int = 20000,
) -> dict:
    """Combinatorially Symmetric Cross-Validation estimate of PBO.

    ``performance`` is a ``(n_configs, n_blocks)`` matrix of finite per-block
    performance values.  All ``C(S, S/2)`` symmetric in-sample / out-of-sample
    splits are evaluated.  For each split the in-sample winner's out-of-sample
    relative rank is ``omega = rank / (n_configs + 1)`` with rank 1 = worst,
    and ``lambda = ln(omega / (1 - omega))``.  PBO is the share with
    ``lambda < 0``.  Bailey et al. call rejecting models with PBO > 0.05 the
    customary Neyman-Pearson choice.
    """
    matrix = np.asarray(performance, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("performance must be a 2-D (configs x blocks) matrix")
    n_configs, n_blocks = matrix.shape
    if n_configs < 2:
        raise ValueError("PBO needs at least two configurations")
    if n_blocks < 2 or n_blocks % 2:
        raise ValueError("PBO needs an even number of blocks (at least two)")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("performance matrix must contain only finite values")

    total_combinations = math.comb(n_blocks, n_blocks // 2)
    if total_combinations > int(max_combinations):
        raise ValueError(
            f"CSCV needs {total_combinations} combinations, above the "
            f"limit of {int(max_combinations)}; reduce the number of blocks"
        )

    below = 0
    logits: list[float] = []
    for chosen in itertools.combinations(range(n_blocks), n_blocks // 2):
        in_sample = list(chosen)
        out_sample = [index for index in range(n_blocks)
                      if index not in chosen]
        is_perf = np.mean(matrix[:, in_sample], axis=1)
        oos_perf = np.mean(matrix[:, out_sample], axis=1)
        best = int(np.argmax(is_perf))
        rank = 1 + int(np.sum(oos_perf < oos_perf[best]))
        omega = rank / (n_configs + 1.0)
        logit = math.log(omega / (1.0 - omega))
        logits.append(logit)
        if logit < 0.0:
            below += 1
    total = len(logits)
    return {
        "pbo": float(below / total),
        "combinations": total,
        "n_configs": int(n_configs),
        "n_blocks": int(n_blocks),
        "median_logit": float(np.median(logits)),
    }


# --------------------------------------------------------------- bootstrap
def _bootstrap_means(
    sample: np.ndarray,
    block_size: int,
    runs: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Vectorised circular block-bootstrap means (chunked for memory)."""
    n = int(sample.size)
    block_size = max(1, int(block_size))
    n_blocks = (n + block_size - 1) // block_size
    offsets = np.arange(block_size, dtype=int)
    means = np.empty(int(runs), dtype=float)
    chunk = 128
    for start in range(0, int(runs), chunk):
        count = min(chunk, int(runs) - start)
        starts = rng.integers(0, n, size=(count, n_blocks))
        indices = (starts[:, :, None] + offsets[None, None, :]) % n
        indices = indices.reshape(count, -1)[:, :n]
        means[start:start + count] = sample[indices].mean(axis=1)
    return means


def circular_block_bootstrap_ci(
    values,
    *,
    block_size: int = 1,
    n_bootstrap: int = 2000,
    confidence: float = 0.95,
    seed: int = 42,
) -> dict:
    """Percentile circular block-bootstrap confidence interval for the mean."""
    sample = finite(values)
    n = int(sample.size)
    out = {
        "n": n,
        "mean": None,
        "low": None,
        "high": None,
        "confidence": float(confidence),
        "block_size": int(block_size),
        "n_bootstrap": int(n_bootstrap),
        "seed": int(seed),
    }
    if n == 0:
        return out
    out["mean"] = float(sample.mean())
    if n == 1:
        out["low"] = out["high"] = out["mean"]
        return out
    confidence = min(max(float(confidence), 0.0), 1.0)
    block_size = max(1, int(block_size))
    runs = max(1, int(n_bootstrap))
    rng = np.random.default_rng(int(seed))
    means = _bootstrap_means(sample, block_size, runs, rng)
    alpha = (1.0 - confidence) / 2.0
    out["low"] = float(np.quantile(means, alpha))
    out["high"] = float(np.quantile(means, 1.0 - alpha))
    return out


def maximum_drawdown(values) -> float | None:
    """Maximum peak-to-trough drawdown of a compounded return series."""
    sample = finite(values)
    if sample.size == 0:
        return None
    if np.any(1.0 + sample <= 0.0):
        return -1.0
    equity = np.concatenate([[1.0], np.cumprod(1.0 + sample)])
    peaks = np.maximum.accumulate(equity)
    drawdowns = equity / peaks - 1.0
    return float(np.min(drawdowns))
