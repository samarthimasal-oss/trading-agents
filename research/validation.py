"""Statistical validation for research runs.

The replay engine already models costs, gaps and next-bar fills.  What it did
not have was a defensible way to decide whether a result survives the search
that produced it.  This module supplies the missing pieces:

* purged, embargoed walk-forward splits (no label overlap across the gap);
* the Deflated Sharpe Ratio (Bailey & Lopez de Prado) for a family of trials;
* the Probability of Backtest Overfitting (CSCV);
* White's Reality Check with a circular block bootstrap;
* Wilson intervals, bootstrap intervals and probability-calibration metrics.

Everything here is dependency-light (NumPy + the standard library) and is used
by research tools only.  The live runner never imports it.
"""
from __future__ import annotations

import itertools
import math
import random
import statistics
from dataclasses import dataclass
from typing import Sequence

import numpy as np

_EULER_GAMMA = 0.5772156649015329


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
    """Per-observation Sharpe, skew and raw kurtosis (not annualised)."""
    sample = finite(values)
    n = int(sample.size)
    out = {"n": n, "mean": None, "sd": None, "sharpe": None,
           "skew": None, "kurtosis": None}
    if n == 0:
        return out
    mean = float(sample.mean())
    out["mean"] = mean
    if n < 2:
        return out
    sd = float(sample.std(ddof=1))
    out["sd"] = sd
    # Guard against floating-point dust on otherwise constant samples.
    if sd <= max(1e-15, abs(mean) * 1e-12) or not math.isfinite(sd):
        return out
    out["sharpe"] = mean / sd
    z = (sample - mean) / sd
    out["skew"] = float(np.mean(z ** 3))
    out["kurtosis"] = float(np.mean(z ** 4))
    return out


# ------------------------------------------------------- purged walk-forward
@dataclass(frozen=True)
class PurgedFold:
    """One expanding-window fold with a purge/embargo gap before the test."""

    index: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int
    purge_bars: int = 0
    embargo_bars: int = 0

    @property
    def train_bars(self) -> int:
        return max(0, self.train_end - self.train_start)

    @property
    def test_bars(self) -> int:
        return max(0, self.test_end - self.test_start)

    @property
    def gap_bars(self) -> int:
        return max(0, self.test_start - self.train_end)

    def train_indices(self) -> np.ndarray:
        return np.arange(self.train_start, self.train_end, dtype=int)

    def test_indices(self) -> np.ndarray:
        return np.arange(self.test_start, self.test_end, dtype=int)

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "train_start": self.train_start,
            "train_end": self.train_end,
            "test_start": self.test_start,
            "test_end": self.test_end,
            "purge_bars": self.purge_bars,
            "embargo_bars": self.embargo_bars,
            "train_bars": self.train_bars,
            "test_bars": self.test_bars,
            "gap_bars": self.gap_bars,
        }


def purged_walk_forward(
    n_samples: int,
    *,
    n_splits: int = 4,
    min_train: int = 210,
    purge_bars: int = 16,
    embargo_bars: int = 0,
    min_test: int = 50,
) -> tuple[PurgedFold, ...]:
    """Expanding temporal folds with a purge/embargo gap.

    The label horizon must not overlap the test window.  ``purge_bars`` is the
    label horizon (16 bars for the M15 system); ``embargo_bars`` adds a further
    serial-correlation buffer.  Training always ends before the test window,
    so no future observations leak into a fold.
    """
    n_samples = int(n_samples)
    n_splits = int(n_splits)
    min_train = int(min_train)
    purge_bars = int(purge_bars)
    embargo_bars = int(embargo_bars)
    min_test = max(1, int(min_test))
    if n_splits < 2:
        raise ValueError("purged walk-forward needs at least two splits")
    if min_train < 1:
        raise ValueError("min_train must be at least 1")
    if purge_bars < 0 or embargo_bars < 0:
        raise ValueError("purge_bars and embargo_bars must be non-negative")
    gap = purge_bars + embargo_bars
    usable = n_samples - min_train - gap
    if usable < n_splits * min_test:
        raise ValueError(
            f"not enough samples: {usable} evaluation bars after "
            f"{min_train} train bars and a {gap}-bar purge/embargo for "
            f"{n_splits} tests of at least {min_test} bars")

    base, remainder = divmod(usable, n_splits)
    sizes = [base + (1 if index < remainder else 0) for index in range(n_splits)]
    folds: list[PurgedFold] = []
    cursor = min_train + gap
    for index, size in enumerate(sizes):
        test_start = cursor
        test_end = cursor + size
        train_end = test_start - purge_bars - embargo_bars
        if train_end < min_train:
            raise ValueError(
                f"fold {index}: purge/embargo ({purge_bars + embargo_bars}) "
                f"leaves only {train_end} train bars (minimum {min_train})")
        folds.append(PurgedFold(
            index=index,
            train_start=0,
            train_end=train_end,
            test_start=test_start,
            test_end=test_end,
            purge_bars=purge_bars,
            embargo_bars=embargo_bars,
        ))
        cursor = test_end
    if cursor != n_samples:
        raise AssertionError("purged fold boundaries do not tile the sample")
    return tuple(folds)


# ------------------------------------------------------------- deflated SR
def deflated_sharpe_ratio(
    values,
    *,
    n_trials: int = 1,
    trial_sharpes: Sequence[float] | None = None,
    benchmark_sr: float = 0.0,
) -> dict:
    """Probability that the observed Sharpe beats the multiple-testing null.

    ``values`` are per-trade or per-period returns; the Sharpe is not
    annualised.  ``trial_sharpes`` is every Sharpe tried in the family (not just
    the winner).  A result is conventionally interesting when ``dsr >= 0.95``.
    """
    moments = return_moments(values)
    n = int(moments["n"])
    sharpe = moments["sharpe"]
    out = {"n": n, "sharpe": sharpe, "sr0": None, "dsr": None,
           "z": None, "significant": False, "n_trials": 0,
           "trial_sharpe_variance": None}
    if sharpe is None or n < 3:
        return out

    n_trials = int(n_trials)
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    variance = 0.0
    if trial_sharpes is not None:
        trial_values = finite(trial_sharpes)
        if trial_values.size:
            n_trials = max(n_trials, int(trial_values.size))
            if trial_values.size >= 2:
                variance = float(np.var(trial_values, ddof=1))
    out["n_trials"] = n_trials
    out["trial_sharpe_variance"] = variance

    if n_trials > 1 and variance > 0.0:
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        expected_max = math.sqrt(variance) * (
            (1.0 - _EULER_GAMMA) * z1 + _EULER_GAMMA * z2)
    else:
        expected_max = 0.0
    expected_max = max(expected_max, float(benchmark_sr or 0.0))

    skew = float(moments["skew"] or 0.0)
    kurt = float(moments["kurtosis"] or 3.0)
    denominator_sq = (1.0 - skew * sharpe
                      + ((kurt - 1.0) / 4.0) * sharpe * sharpe)
    if denominator_sq <= 0.0 or not math.isfinite(denominator_sq):
        return out
    z = ((sharpe - expected_max) * math.sqrt(n - 1)
         / math.sqrt(denominator_sq))
    dsr = _norm_cdf(z)
    out.update({"sr0": expected_max, "z": z, "dsr": dsr,
                "significant": bool(dsr >= 0.95)})
    return out


# -------------------------------------------------------------------- PBO
def probability_of_backtest_overfitting(
    performance,
    *,
    max_combinations: int = 5000,
    seed: int = 42,
) -> dict:
    """CSCV estimate of the probability that the selected config underperforms.

    ``performance`` is a ``(n_configs, n_blocks)`` matrix of per-block
    performance (mean return or Sharpe).  All symmetric in-sample/out-of-sample
    block combinations are evaluated; the selected in-sample winner's OOS rank
    is compared with the cross-sectional median.  ``pbo < 0.5`` is the usual
    comfort threshold.
    """
    matrix = np.asarray(performance, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("performance must be a 2-D (configs x blocks) matrix")
    n_configs, n_blocks = matrix.shape
    if n_configs < 2:
        raise ValueError("PBO needs at least two configurations")
    if n_blocks < 2 or n_blocks % 2:
        raise ValueError("PBO needs an even number of blocks (at least two)")
    if not np.any(np.isfinite(matrix)):
        raise ValueError("performance matrix has no finite values")

    combinations = list(itertools.combinations(range(n_blocks), n_blocks // 2))
    if len(combinations) > int(max_combinations):
        combinations = random.Random(seed).sample(
            combinations, int(max_combinations))

    below = 0
    logits: list[float] = []
    for chosen in combinations:
        in_sample = list(chosen)
        out_sample = [index for index in range(n_blocks)
                      if index not in chosen]
        is_perf = np.nanmean(matrix[:, in_sample], axis=1)
        oos_perf = np.nanmean(matrix[:, out_sample], axis=1)
        if not np.any(np.isfinite(is_perf)):
            continue
        best = int(np.nanargmax(is_perf))
        rank = 1 + int(np.sum(oos_perf < oos_perf[best]))   # 1 = worst
        omega = rank / (n_configs + 1.0)
        logit = math.log(omega / (1.0 - omega))
        logits.append(logit)
        if omega < 0.5:
            below += 1
    total = len(logits)
    if total == 0:
        return {"pbo": None, "combinations": 0, "n_configs": n_configs,
                "n_blocks": n_blocks, "median_logit": None}
    return {
        "pbo": round(below / total, 4),
        "combinations": total,
        "n_configs": n_configs,
        "n_blocks": n_blocks,
        "median_logit": round(float(np.median(logits)), 4),
        "below_median_share": round(below / total, 4),
    }


# ---------------------------------------------------------- reality check
def block_indices(n_observations: int, block_size: int,
                  rng: np.random.Generator) -> np.ndarray:
    """Circular block-bootstrap indices for one resample."""
    n_observations = int(n_observations)
    block_size = max(1, int(block_size))
    if n_observations < 1:
        raise ValueError("n_observations must be positive")
    indices = np.empty(n_observations, dtype=int)
    position = 0
    while position < n_observations:
        start = int(rng.integers(0, n_observations))
        length = min(block_size, n_observations - position)
        indices[position:position + length] = (
            start + np.arange(length)) % n_observations
        position += length
    return indices


def reality_check(
    returns,
    benchmark=None,
    *,
    block_size: int = 1,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> dict:
    """White's Reality Check for "does any model beat the benchmark?".

    ``returns`` is ``(n_models, n_observations)`` (a 1-D array is one model).
    The test statistic is the best model's mean excess return.  The null is no
    superior predictive ability after data snooping; a small p-value is
    evidence against it.  This is the White/Politis-Romano version, not the
    studentised Hansen SPA.
    """
    array = np.asarray(returns, dtype=float)
    if array.ndim == 1:
        array = array.reshape(1, -1)
    if array.ndim != 2:
        raise ValueError("returns must be 1-D or 2-D")
    n_models, n_observations = array.shape
    if n_observations < 2:
        raise ValueError("reality check needs at least two observations")
    if benchmark is None:
        bench = np.zeros(n_observations)
    else:
        bench = np.asarray(benchmark, dtype=float).reshape(-1)
        if bench.size != n_observations:
            raise ValueError("benchmark length does not match returns")
    excess = array - bench
    means = np.nanmean(excess, axis=1)
    if not np.any(np.isfinite(means)):
        return {"p_value": None, "statistic": None, "best_model": None,
                "n_models": n_models, "n_observations": n_observations,
                "block_size": int(block_size),
                "n_bootstrap": int(n_bootstrap)}
    statistic = float(np.sqrt(n_observations) * np.nanmax(means))
    rng = np.random.default_rng(int(seed))
    exceeds = 0
    for _ in range(max(1, int(n_bootstrap))):
        indices = block_indices(n_observations, block_size, rng)
        resampled = excess[:, indices]
        centred = np.nanmean(resampled, axis=1) - means
        statistic_star = float(np.sqrt(n_observations) * np.nanmax(centred))
        if statistic_star >= statistic:
            exceeds += 1
    runs = max(1, int(n_bootstrap))
    p_value = (exceeds + 1.0) / (runs + 1.0)
    return {
        "p_value": round(p_value, 4),
        "statistic": round(statistic, 4),
        "best_model": int(np.nanargmax(means)),
        "best_mean_excess": round(float(np.nanmax(means)), 6),
        "n_models": n_models,
        "n_observations": n_observations,
        "block_size": int(block_size),
        "n_bootstrap": runs,
    }


# --------------------------------------------------------------- intervals
def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple:
    """Wilson score interval for a binomial proportion."""
    n = int(n)
    successes = int(successes)
    if n <= 0:
        return (None, None)
    successes = min(max(successes, 0), n)
    p = successes / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    half = (z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n))
            / denominator)
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap_mean_interval(
    values,
    *,
    n_bootstrap: int = 2000,
    confidence: float = 0.95,
    block_size: int = 1,
    seed: int = 42,
) -> dict:
    """Percentile bootstrap interval for the mean."""
    sample = finite(values)
    n = int(sample.size)
    out = {"n": n, "mean": None, "low": None, "high": None,
           "confidence": float(confidence), "block_size": int(block_size)}
    if n == 0:
        return out
    out["mean"] = float(sample.mean())
    if n == 1:
        out["low"] = out["high"] = out["mean"]
        return out
    confidence = min(max(float(confidence), 0.0), 1.0)
    rng = np.random.default_rng(int(seed))
    means = np.empty(max(1, int(n_bootstrap)), dtype=float)
    for index in range(means.size):
        indices = block_indices(n, block_size, rng)
        means[index] = float(sample[indices].mean())
    alpha = (1.0 - confidence) / 2.0
    out["low"] = float(np.quantile(means, alpha))
    out["high"] = float(np.quantile(means, 1.0 - alpha))
    return out


# ------------------------------------------------------------- calibration
def brier_score(probabilities, outcomes) -> dict:
    """Brier score for binary outcomes (lower is better)."""
    p = finite(probabilities)
    y = finite(outcomes)
    if p.size != y.size:
        raise ValueError("probabilities and outcomes must have equal length")
    if p.size == 0:
        return {"n": 0, "brier": None, "base_rate": None}
    p = np.clip(p, 0.0, 1.0)
    y = (y > 0.5).astype(float)
    return {
        "n": int(p.size),
        "brier": round(float(np.mean((p - y) ** 2)), 6),
        "base_rate": round(float(y.mean()), 6),
    }


def calibration_curve(probabilities, outcomes, *, bins: int = 10) -> dict:
    """Reliability bins plus expected calibration error."""
    p = finite(probabilities)
    y = finite(outcomes)
    if p.size != y.size:
        raise ValueError("probabilities and outcomes must have equal length")
    bins = max(1, int(bins))
    if p.size == 0:
        return {"n": 0, "bins": [], "ece": None, "brier": None,
                "base_rate": None}
    p = np.clip(p, 0.0, 1.0)
    y = (y > 0.5).astype(float)
    edges = np.linspace(0.0, 1.0, bins + 1)
    rows = []
    ece = 0.0
    for index in range(bins):
        low, high = float(edges[index]), float(edges[index + 1])
        if index == bins - 1:
            mask = (p >= low) & (p <= high)
        else:
            mask = (p >= low) & (p < high)
        count = int(np.sum(mask))
        if count == 0:
            rows.append({"bin": index, "low": low, "high": high,
                         "count": 0, "mean_predicted": None,
                         "observed": None})
            continue
        mean_predicted = float(p[mask].mean())
        observed = float(y[mask].mean())
        rows.append({"bin": index, "low": low, "high": high,
                     "count": count, "mean_predicted": round(mean_predicted, 6),
                     "observed": round(observed, 6)})
        ece += count * abs(mean_predicted - observed)
    brier = float(np.mean((p - y) ** 2))
    return {
        "n": int(p.size),
        "bins": rows,
        "ece": round(ece / p.size, 6),
        "brier": round(brier, 6),
        "base_rate": round(float(y.mean()), 6),
    }


def calibration_summary(probabilities, outcomes, *, bins: int = 10) -> dict:
    """Convenience wrapper combining Brier and reliability bins."""
    curve = calibration_curve(probabilities, outcomes, bins=bins)
    brier = brier_score(probabilities, outcomes)
    return {
        "n": curve["n"],
        "brier": brier["brier"],
        "base_rate": brier["base_rate"],
        "ece": curve["ece"],
        "bins": curve["bins"],
    }
