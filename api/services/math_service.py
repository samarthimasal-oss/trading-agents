"""Read-only mathematical diagnostics for spent research caches.

The console already reports what was validated (nothing yet) and what the
current rules adapt.  This module adds the missing descriptive layer: formal
sample-shape statistics (variance ratios, Hurst exponent, AR(1)/OU half-life,
autocorrelation, entropy and efficiency) over *allow-listed spent* caches.

It never reads the pending trial cache, never replays entries/exits, never
uses config secrets and never changes strategy parameters.  These are
descriptive statistics on reused windows, not a tradable edge and not a
candidate registration.
"""
from __future__ import annotations

import csv
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from api.errors import APIError

MIN_BARS = 128
DEFAULT_DATASET = "xauusd_m15_dev"
BOOTSTRAP_RESAMPLES = 200
BOOTSTRAP_SEED = 20261220
EWMA_DECAY = 0.94
EWMA_WARMUP_BARS = 30
EVT_TAIL_FRACTION = 0.10
EVT_PROBABILITY = 0.01

NO_EDGE_NOTE = (
    "Descriptive statistics on an allow-listed spent research cache. "
    "They do not model entries, exits, spread, commission or slippage and "
    "are not evidence of a tradable edge. No candidate is registered or "
    "promoted and live trading stays disabled."
)

_CACHE_DEFS: tuple[tuple[str, str, str, str], ...] = (
    # key, symbol, timeframe, filename
    ("xauusd_m15_dev", "XAUUSD", "M15", "bt_XAUUSD.csv"),
    ("xauusd_m15_later", "XAUUSD", "M15", "bt_XAUUSD_fwd.csv"),
    ("xauusd_h1_year", "XAUUSD", "H1", "bt_XAUUSD_H1_h1.csv"),
    ("eurusd_m15_dev", "EURUSD", "M15", "bt_EURUSD.csv"),
    ("eurusd_m15_later", "EURUSD", "M15", "bt_EURUSD_fwd.csv"),
    ("eurusd_h1_year", "EURUSD", "H1", "bt_EURUSD_H1_h1.csv"),
    ("gbpusd_m15_dev", "GBPUSD", "M15", "bt_GBPUSD.csv"),
    ("gbpusd_m15_later", "GBPUSD", "M15", "bt_GBPUSD_fwd.csv"),
    ("gbpusd_h1_year", "GBPUSD", "H1", "bt_GBPUSD_H1_h1.csv"),
    ("usdjpy_m15_dev", "USDJPY", "M15", "bt_USDJPY.csv"),
    ("usdjpy_m15_later", "USDJPY", "M15", "bt_USDJPY_fwd.csv"),
    ("usdjpy_h1_year", "USDJPY", "H1", "bt_USDJPY_H1_h1.csv"),
)


def _dataset_meta() -> dict[str, dict]:
    items: dict[str, dict] = {}
    for key, symbol, timeframe, filename in _CACHE_DEFS:
        if key.endswith("_m15_dev"):
            window = "dev"
            stage = "dev tuning window (spent)"
        elif key.endswith("_m15_later"):
            window = "later_spent"
            stage = "later forward cache (spent; overlaps dev)"
        else:
            window = "h1_year"
            stage = "one-year H1 window (spent, overlaps dev)"
        items[key] = {
            "key": key,
            "label": f"{symbol} {timeframe} - {stage}",
            "symbol": symbol,
            "timeframe": timeframe,
            "window": window,
            "file": filename,
            "source": f"state/{filename}",
            "spent_cache": True,
            "trial_data": False,
        }
    return items


DATASETS_BY_KEY = _dataset_meta()
DATASET_KEYS = tuple(DATASETS_BY_KEY)


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    rounded = round(float(value), digits)
    return 0.0 if rounded == 0 else rounded


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _variance(values: list[float], ddof: int = 1) -> float | None:
    if len(values) <= ddof:
        return None
    mean = _mean(values)
    return sum((value - mean) ** 2 for value in values) / (len(values) - ddof)


def _ols(x: list[float], y: list[float]) -> dict | None:
    n = len(x)
    if n < 2 or n != len(y):
        return None
    mean_x = _mean(x)
    mean_y = _mean(y)
    sxx = sum((value - mean_x) ** 2 for value in x)
    if sxx <= 0:
        return None
    sxy = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n))
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    residual = sum((y[i] - (intercept + slope * x[i])) ** 2 for i in range(n))
    total = sum((value - mean_y) ** 2 for value in y)
    r2 = None if total <= 0 else 1.0 - residual / total
    return {"slope": slope, "intercept": intercept, "r_squared": r2}


def _chi2_sf(statistic: float, df: int) -> float | None:
    """Upper-tail survival function of chi-square without SciPy."""
    if statistic <= 0 or df <= 0:
        return 1.0 if statistic <= 0 else None
    a = df / 2.0
    x = statistic / 2.0
    if x < a + 1.0:
        term = 1.0 / a
        total = term
        n = 0
        while n < 1000:
            n += 1
            term *= x / (a + n)
            total += term
            if abs(term) <= abs(total) * 1e-14:
                break
        lower = total * math.exp(-x + a * math.log(x) - math.lgamma(a))
        p = 1.0 - lower
    else:
        tiny = 1e-300
        b = x + 1.0 - a
        c = 1.0 / tiny
        d = 1.0 / b
        h = d
        for i in range(1, 1000):
            an = -i * (i - a)
            b += 2.0
            d = an * d + b
            if abs(d) < tiny:
                d = tiny
            c = b + an / c
            if abs(c) < tiny:
                c = tiny
            d = 1.0 / d
            delta = d * c
            h *= delta
            if abs(delta - 1.0) < 1e-14:
                break
        p = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    if not math.isfinite(p):
        return None
    return min(1.0, max(0.0, p))


def _normal_two_sided_p(z: float | None) -> float | None:
    if z is None or not math.isfinite(z):
        return None
    return math.erfc(abs(z) / math.sqrt(2.0))


def _pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3 or len(y) != n:
        return None
    mean_x = _mean(x)
    mean_y = _mean(y)
    sxx = sum((value - mean_x) ** 2 for value in x)
    syy = sum((value - mean_y) ** 2 for value in y)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n))
    return sxy / math.sqrt(sxx * syy)


def _solve_linear(matrix: list[list[float]], vector: list[float]) -> list[float] | None:
    """Solve a small dense linear system with partial pivoting."""
    size = len(vector)
    if size == 0 or len(matrix) != size or any(len(row) != size for row in matrix):
        return None
    augmented = [list(matrix[i]) + [vector[i]] for i in range(size)]
    scale = max(abs(augmented[r][c]) for r in range(size) for c in range(size))
    tiny = max(1e-300, scale * 1e-12)
    for col in range(size):
        pivot = max(range(col, size), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) <= tiny:
            return None
        if pivot != col:
            augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        pivot_value = augmented[col][col]
        for row in range(col + 1, size):
            factor = augmented[row][col] / pivot_value
            if factor == 0.0:
                continue
            for k in range(col, size + 1):
                augmented[row][k] -= factor * augmented[col][k]
    solution = [0.0] * size
    for row in range(size - 1, -1, -1):
        pivot_value = augmented[row][row]
        if abs(pivot_value) <= tiny:
            return None
        total = augmented[row][size] - sum(augmented[row][k] * solution[k]
                                          for k in range(row + 1, size))
        solution[row] = total / pivot_value
    return solution


def _ols_multiple_r2(columns: list[list[float]], y: list[float]) -> float | None:
    """R-squared of OLS y on an intercept plus the supplied columns."""
    nobs = len(y)
    k = len(columns) + 1
    if nobs <= k or any(len(column) != nobs for column in columns):
        return None
    mean_y = _mean(y)
    sst = sum((value - mean_y) ** 2 for value in y)
    if sst <= 0:
        return None
    standardized: list[list[float]] = []
    for column in columns:
        mean_column = _mean(column)
        centered = [value - mean_column for value in column]
        norm = math.sqrt(sum(value * value for value in centered))
        if norm <= 0:
            return None
        standardized.append([value / norm for value in centered])
    k = len(standardized) + 1
    sx = [[0.0] * k for _ in range(k)]
    sy = [0.0] * k
    for t in range(nobs):
        row = [1.0] + [column[t] for column in standardized]
        yv = y[t]
        for i in range(k):
            sy[i] += row[i] * yv
            for j in range(i, k):
                sx[i][j] += row[i] * row[j]
    for i in range(k):
        for j in range(i):
            sx[i][j] = sx[j][i]
    beta = _solve_linear(sx, sy)
    if beta is None:
        return None
    sse = 0.0
    for t in range(nobs):
        fitted = beta[0] + sum(beta[i + 1] * standardized[i][t]
                               for i in range(k - 1))
        residual = y[t] - fitted
        sse += residual * residual
    return max(0.0, min(1.0, 1.0 - sse / sst))


def _arch_lm(returns: list[float], lags: int) -> dict | None:
    """Engle ARCH-LM test: n*R-squared from squared demeaned returns on lags."""
    n = len(returns)
    if lags < 1 or n <= lags + 10:
        return None
    mean = _mean(returns)
    squared = [(value - mean) ** 2 for value in returns]
    y = squared[lags:]
    nobs = len(y)
    columns = [[squared[t - lag] for t in range(lags, n)] for lag in range(1, lags + 1)]
    r2 = _ols_multiple_r2(columns, y)
    if r2 is None:
        return None
    statistic = nobs * r2
    return {
        "lags": lags,
        "observations": nobs,
        "r_squared": r2,
        "statistic": statistic,
        "p_value": _chi2_sf(statistic, lags),
    }


def _squared_memory(returns: list[float]) -> dict:
    """Autocorrelation and Ljung-Box portmanteau on squared demeaned returns."""
    n = len(returns)
    mean = _mean(returns)
    squared = [(value - mean) ** 2 for value in returns]
    ac = {f"lag{lag}": _autocorr(squared, lag) for lag in (1, 2, 3, 4, 5)}
    lb_lags = min(10, n // 5)
    statistic = None
    p_value = None
    if n > 1 and lb_lags >= 1:
        rho_sum = 0.0
        for lag in range(1, lb_lags + 1):
            rho = _autocorr(squared, lag)
            if rho is not None:
                rho_sum += rho * rho / (n - lag)
        statistic = n * (n + 2) * rho_sum
        p_value = _chi2_sf(statistic, lb_lags)
    return {
        "autocorrelation": ac,
        "ljung_box": {
            "statistic": statistic,
            "df": lb_lags,
            "p_value": p_value,
        },
    }


def _leverage(returns: list[float]) -> dict | None:
    """Next-bar volatility response to the sign of the previous return."""
    n = len(returns)
    if n < 10:
        return None
    correlation = _pearson(returns[:-1], [value * value for value in returns[1:]])
    down = [abs(returns[i + 1]) for i in range(n - 1) if returns[i] < 0]
    up = [abs(returns[i + 1]) for i in range(n - 1) if returns[i] > 0]
    ratio = None
    if down and up:
        mean_up = _mean(up)
        if mean_up > 0:
            ratio = _mean(down) / mean_up
    return {
        "return_next_squared_correlation": correlation,
        "down_vs_up_next_abs_ratio": ratio,
        "down_observations": len(down),
        "up_observations": len(up),
    }


def _ewma_standardized(returns: list[float], decay: float = EWMA_DECAY,
                       warmup: int = EWMA_WARMUP_BARS
                       ) -> tuple[list[float], float] | None:
    """Causal RiskMetrics-style EWMA standardisation and final variance."""
    n = len(returns)
    if n <= warmup + 20 or warmup < 2 or not 0.0 < decay < 1.0:
        return None
    seed = returns[:warmup]
    variance = sum(value * value for value in seed) / warmup
    if variance <= 0 or not math.isfinite(variance):
        return None
    standardized: list[float] = []
    for index in range(warmup, n):
        variance = decay * variance + (1.0 - decay) * returns[index - 1] ** 2
        if variance <= 0 or not math.isfinite(variance):
            return None
        standardized.append(returns[index] / math.sqrt(variance))
    return standardized, variance


def _volatility_scaling(returns: list[float], decay: float = EWMA_DECAY,
                        warmup: int = EWMA_WARMUP_BARS) -> dict | None:
    """Re-run dependence and clustering checks on causal EWMA-z returns."""
    fitted = _ewma_standardized(returns, decay=decay, warmup=warmup)
    if fitted is None:
        return None
    standardized, latest_variance = fitted
    n = len(standardized)
    mean = _mean(standardized)
    m2 = sum((value - mean) ** 2 for value in standardized) / n
    skew = None
    kurtosis = None
    if m2 > 0:
        skew = (sum((value - mean) ** 3 for value in standardized) / n) / (m2 ** 1.5)
        kurtosis = ((sum((value - mean) ** 4 for value in standardized) / n)
                    / (m2 ** 2) - 3.0)
    variance_ratio = _variance_ratio(standardized, 2)
    squared_memory = _squared_memory(standardized)
    arch_lm = [item for item in (_arch_lm(standardized, 5),
                                 _arch_lm(standardized, 10))
               if item is not None]
    return {
        "ewma_decay": decay,
        "warmup_observations": warmup,
        "observations": n,
        "latest_ewma_volatility_pct": math.sqrt(latest_variance) * 100.0,
        "skew": skew,
        "excess_kurtosis": kurtosis,
        "jarque_bera": _jarque_bera(skew, kurtosis, n),
        "autocorrelation_lag1": _autocorr(standardized, 1),
        "variance_ratio_q2": (variance_ratio["ratio"]
                              if variance_ratio is not None else None),
        "variance_ratio_q2_p_robust": (
            variance_ratio.get("p_value_robust")
            if variance_ratio is not None else None
        ),
        "squared_autocorrelation_lag1": squared_memory["autocorrelation"]["lag1"],
        "squared_ljung_box_p": squared_memory["ljung_box"]["p_value"],
        "arch_lm": arch_lm,
    }


def _autocorr(returns: list[float], lag: int) -> float | None:
    n = len(returns)
    if n <= lag + 1:
        return None
    mean = _mean(returns)
    denominator = sum((value - mean) ** 2 for value in returns)
    if denominator <= 0:
        return None
    numerator = sum((returns[i] - mean) * (returns[i - lag] - mean)
                    for i in range(lag, n))
    return numerator / denominator


def _variance_ratio(returns: list[float], q: int,
                    include_robust: bool = True) -> dict | None:
    n = len(returns)
    if q < 2 or n < 2 * q + 2:
        return None
    mean = _mean(returns)
    var1 = _variance(returns)
    if var1 is None or var1 <= 0:
        return None
    prefix = [0.0]
    for value in returns:
        prefix.append(prefix[-1] + value)
    sums = [prefix[i + q] - prefix[i] for i in range(n - q + 1)]
    var_q = _variance(sums)
    if var_q is None:
        return None
    ratio = var_q / (q * var1)
    se = math.sqrt(2.0 * (2 * q - 1) * (q - 1) / (3.0 * q * n))
    z = (ratio - 1.0) / se if se > 0 else None
    item: dict[str, Any] = {
        "q": q,
        "ratio": ratio,
        "z": z,
        "z_homoskedastic": z,
        "p_value": _normal_two_sided_p(z),
        "p_value_homoskedastic": _normal_two_sided_p(z),
        "se": se,
    }
    if include_robust:
        # Lo-MacKinlay heteroskedasticity-consistent asymptotic variance.
        centered = [value - mean for value in returns]
        squares = [value * value for value in centered]
        denominator = sum(squares)
        se_robust = None
        z_robust = None
        if denominator > 0:
            denominator_sq = denominator * denominator
            theta = 0.0
            for lag in range(1, q):
                covariance = sum(squares[t] * squares[t - lag]
                                 for t in range(lag, n))
                delta = covariance / denominator_sq
                theta += (2.0 * (q - lag) / q) ** 2 * delta
            if theta > 0:
                se_robust = math.sqrt(theta)
                z_robust = (ratio - 1.0) / se_robust if se_robust > 0 else None
        item["z_robust"] = z_robust
        item["p_value_robust"] = _normal_two_sided_p(z_robust)
        item["se_robust"] = se_robust
    return item


def _hurst_aggregated(returns: list[float]) -> dict | None:
    n = len(returns)
    block_sizes = [q for q in (2, 4, 8, 16, 32, 64)
                   if n // q >= 10]
    if len(block_sizes) < 3:
        return None
    xs: list[float] = []
    ys: list[float] = []
    for q in block_sizes:
        blocks = [sum(returns[i:i + q]) for i in range(0, n - q + 1, q)]
        variance = _variance(blocks)
        if variance is None or variance <= 0:
            continue
        xs.append(math.log(q))
        ys.append(math.log(variance))
    if len(xs) < 3:
        return None
    fit = _ols(xs, ys)
    if fit is None:
        return None
    return {
        "value": fit["slope"] / 2.0,
        "r_squared": fit["r_squared"],
        "method": "aggregated_variance",
        "block_sizes": block_sizes,
    }


def _hurst_dfa(returns: list[float]) -> dict | None:
    """Detrended fluctuation analysis (order 1) on the return profile."""
    n = len(returns)
    scales = [scale for scale in (8, 16, 32, 64, 128, 256)
              if n // scale >= 8]
    if len(scales) < 3:
        return None
    mean = _mean(returns)
    profile = [0.0]
    for value in returns:
        profile.append(profile[-1] + (value - mean))
    xs: list[float] = []
    ys: list[float] = []
    used_scales: list[int] = []
    for scale in scales:
        segments = n // scale
        x_mean = (scale - 1) / 2.0
        sxx = scale * (scale * scale - 1) / 12.0
        if segments < 4 or sxx <= 0:
            continue
        fluct_sq: list[float] = []
        for index in range(segments):
            segment = profile[index * scale:(index + 1) * scale]
            seg_mean = sum(segment) / scale
            sxy = sum((offset - x_mean) * (segment[offset] - seg_mean)
                      for offset in range(scale))
            slope = sxy / sxx
            syy = sum((value - seg_mean) ** 2 for value in segment)
            sse = syy - slope * sxy
            fluct_sq.append(max(0.0, sse) / scale)
        if not fluct_sq:
            continue
        mean_f2 = sum(fluct_sq) / len(fluct_sq)
        if mean_f2 <= 0:
            continue
        xs.append(math.log(scale))
        ys.append(0.5 * math.log(mean_f2))
        used_scales.append(scale)
    if len(xs) < 3:
        return None
    fit = _ols(xs, ys)
    if fit is None:
        return None
    return {
        "value": fit["slope"],
        "r_squared": fit["r_squared"],
        "method": "dfa_order1",
        "scales": used_scales,
    }


def _percentile_sorted(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    position = (len(values) - 1) * probability
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    fraction = position - lower
    return values[lower] + (values[upper] - values[lower]) * fraction


def _percentile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    return _percentile_sorted(sorted(values), probability)


def _tail_risk(returns: list[float]) -> dict | None:
    """Empirical one-bar value-at-risk, expected shortfall and range."""
    n = len(returns)
    if n < 20:
        return None
    ordered = sorted(returns)
    q01 = _percentile_sorted(ordered, 0.01)
    q05 = _percentile_sorted(ordered, 0.05)
    q50 = _percentile_sorted(ordered, 0.50)
    q95 = _percentile_sorted(ordered, 0.95)
    q99 = _percentile_sorted(ordered, 0.99)
    if None in (q01, q05, q50, q95, q99):
        return None
    tail95 = [value for value in ordered if value <= q05]
    tail99 = [value for value in ordered if value <= q01]
    downside = math.sqrt(sum(min(value, 0.0) ** 2 for value in returns) / n)

    def pct(value: float | None) -> float | None:
        return None if value is None else value * 100.0

    return {
        "var_95_pct": pct(-q05),
        "expected_shortfall_95_pct": pct(-_mean(tail95)) if tail95 else None,
        "var_99_pct": pct(-q01),
        "expected_shortfall_99_pct": pct(-_mean(tail99)) if tail99 else None,
        "worst_bar_pct": pct(ordered[0]),
        "best_bar_pct": pct(ordered[-1]),
        "downside_semideviation_pct": pct(downside),
        "quantiles_pct": {
            "p01": pct(q01),
            "p05": pct(q05),
            "p50": pct(q50),
            "p95": pct(q95),
            "p99": pct(q99),
        },
    }


def _hill_tail(values: list[float],
               fraction: float = EVT_TAIL_FRACTION) -> dict | None:
    """Hill tail index for positive values above their top-tail threshold."""
    n = len(values)
    if n < 50 or not 0.0 < fraction < 1.0:
        return None
    exceedances = int(n * fraction)
    if exceedances < 5 or exceedances >= n:
        return None
    ordered = sorted(values, reverse=True)
    threshold = ordered[exceedances]
    if threshold <= 0:
        return None
    logs = [math.log(value / threshold) for value in ordered[:exceedances]
            if value > 0]
    if len(logs) != exceedances:
        return None
    total = sum(logs)
    if total <= 0:
        return None
    tail_index = exceedances / total
    if not math.isfinite(tail_index) or tail_index <= 0:
        return None
    return {
        "observations": n,
        "exceedances": exceedances,
        "threshold": threshold,
        "tail_index": tail_index,
    }


def _extreme_tail_risk(returns: list[float],
                       fraction: float = EVT_TAIL_FRACTION,
                       probability: float = EVT_PROBABILITY) -> dict | None:
    """Hill tail indices on both sides and a Pareto EVT 99% loss estimate."""
    if len(returns) < 200 or not 0.0 < probability < 1.0:
        return None
    losses = [-value for value in returns if value < 0]
    gains = [value for value in returns if value > 0]
    loss_fit = _hill_tail(losses, fraction)
    gain_fit = _hill_tail(gains, fraction)
    if loss_fit is None and gain_fit is None:
        return None
    var99 = None
    es99 = None
    if loss_fit is not None:
        ratio = (loss_fit["exceedances"]
                 / (len(returns) * probability))
        if ratio >= 1.0:
            alpha = loss_fit["tail_index"]
            var99 = loss_fit["threshold"] * ratio ** (1.0 / alpha)
            if alpha > 1.0:
                es99 = var99 * alpha / (alpha - 1.0)

    def pct(value: float | None) -> float | None:
        return None if value is None else value * 100.0

    return {
        "tail_fraction": fraction,
        "evt_probability": probability,
        "observations": len(returns),
        "loss_observations": len(losses),
        "loss_exceedances": loss_fit["exceedances"] if loss_fit else None,
        "loss_threshold_pct": pct(loss_fit["threshold"]) if loss_fit else None,
        "loss_hill_tail_index": loss_fit["tail_index"] if loss_fit else None,
        "evt_var_99_pct": pct(var99),
        "evt_expected_shortfall_99_pct": pct(es99),
        "gain_observations": len(gains),
        "gain_exceedances": gain_fit["exceedances"] if gain_fit else None,
        "gain_threshold_pct": pct(gain_fit["threshold"]) if gain_fit else None,
        "gain_hill_tail_index": gain_fit["tail_index"] if gain_fit else None,
    }


def _jarque_bera(skew: float | None, excess_kurtosis: float | None,
                 observations: int) -> dict | None:
    if skew is None or excess_kurtosis is None or observations < 8:
        return None
    statistic = observations / 6.0 * (skew * skew + 0.25 * excess_kurtosis * excess_kurtosis)
    return {
        "statistic": statistic,
        "df": 2,
        "p_value": _chi2_sf(statistic, 2),
    }


def _range_volatilities(bars: list[dict]) -> dict:
    """Parkinson, Garman-Klass and Rogers-Satchell range volatility per bar."""
    ranges = [math.log(bar["high"] / bar["low"]) for bar in bars
              if bar["high"] > 0 and bar["low"] > 0 and bar["high"] >= bar["low"]]
    parkinson = None
    if ranges:
        mean_sq = sum(value * value for value in ranges) / len(ranges)
        parkinson = math.sqrt(max(0.0, mean_sq) / (4.0 * math.log(2.0)))

    gk_terms: list[float] = []
    rs_terms: list[float] = []
    for bar in bars:
        open_price = bar.get("open")
        high, low, close = bar["high"], bar["low"], bar["close"]
        if open_price is None or open_price <= 0:
            continue
        if high < low or high <= 0 or low <= 0 or close <= 0:
            continue
        hl = math.log(high / low)
        co = math.log(close / open_price)
        hc = math.log(high / close)
        ho = math.log(high / open_price)
        lc = math.log(low / close)
        lo = math.log(low / open_price)
        gk_terms.append(0.5 * hl * hl - (2.0 * math.log(2.0) - 1.0) * co * co)
        rs_terms.append(hc * ho + lc * lo)

    def root_mean(terms: list[float]) -> float | None:
        if not terms:
            return None
        mean_value = sum(terms) / len(terms)
        return math.sqrt(mean_value) if mean_value > 0 else None

    return {
        "parkinson": parkinson,
        "garman_klass": root_mean(gk_terms),
        "rogers_satchell": root_mean(rs_terms),
    }


def _block_bootstrap(returns: list[float],
                     resamples: int = BOOTSTRAP_RESAMPLES,
                     seed: int = BOOTSTRAP_SEED) -> dict | None:
    """Circular block-bootstrap percentile intervals for AC(1), VR(2), VR(4)."""
    n = len(returns)
    if n < 64 or resamples < 10:
        return None
    block_length = max(4, min(n // 4, int(round(2.0 * n ** (1.0 / 3.0)))))
    rng = random.Random(seed)
    ac_samples: list[float] = []
    vr2_samples: list[float] = []
    vr4_samples: list[float] = []
    for _ in range(resamples):
        sample: list[float] = []
        while len(sample) < n:
            start = rng.randrange(n)
            end = start + block_length
            if end <= n:
                sample.extend(returns[start:end])
            else:
                sample.extend(returns[start:])
                sample.extend(returns[:end - n])
        if len(sample) > n:
            del sample[n:]
        ac = _autocorr(sample, 1)
        if ac is not None:
            ac_samples.append(ac)
        vr2 = _variance_ratio(sample, 2, include_robust=False)
        if vr2 is not None:
            vr2_samples.append(vr2["ratio"])
        vr4 = _variance_ratio(sample, 4, include_robust=False)
        if vr4 is not None:
            vr4_samples.append(vr4["ratio"])

    def interval(samples: list[float]) -> list[float | None] | None:
        if not samples:
            return None
        return [_percentile(samples, 0.025), _percentile(samples, 0.975)]

    return {
        "method": "circular_block",
        "resamples": resamples,
        "block_length": block_length,
        "seed": seed,
        "ci95": {
            "autocorrelation_lag1": interval(ac_samples),
            "variance_ratio_q2": interval(vr2_samples),
            "variance_ratio_q4": interval(vr4_samples),
        },
    }


def _split_half(returns: list[float]) -> dict | None:
    """Compare memory and variance ratio in the first and second half."""
    n = len(returns)
    if n < 160:
        return None
    mid = n // 2
    halves: list[dict] = []
    for part in (returns[:mid], returns[mid:]):
        vr2 = _variance_ratio(part, 2, include_robust=False)
        halves.append({
            "returns": len(part),
            "hurst": (_hurst_aggregated(part) or {}).get("value"),
            "variance_ratio_q2": vr2["ratio"] if vr2 else None,
            "autocorrelation_lag1": _autocorr(part, 1),
        })
    first, second = halves
    consistent: dict[str, bool | None] = {}
    for key, reference in (("hurst", 0.5), ("variance_ratio_q2", 1.0),
                           ("autocorrelation_lag1", 0.0)):
        left = first[key]
        right = second[key]
        if left is None or right is None:
            consistent[key] = None
        else:
            consistent[key] = ((left - reference) > 0) == ((right - reference) > 0)
    return {
        "first": first,
        "second": second,
        "same_side_of_null": consistent,
    }


def _ou_calibration(closes: list[float]) -> dict | None:
    if len(closes) < 3:
        return None
    logs = [math.log(value) for value in closes if value > 0]
    if len(logs) != len(closes):
        return None
    mean = _mean(logs)
    y = [value - mean for value in logs]
    denominator = sum(value * value for value in y[:-1])
    if denominator <= 0:
        return None
    phi = sum(y[i] * y[i - 1] for i in range(1, len(y))) / denominator
    residual = [y[i] - phi * y[i - 1] for i in range(1, len(y))]
    sse = sum(value * value for value in residual)
    sst = sum(value * value for value in y)
    r2 = None if sst <= 0 else 1.0 - sse / sst
    half_life = None
    if 0.0 < phi < 1.0:
        half_life = -math.log(2.0) / math.log(phi)
    return {
        "phi": phi,
        "half_life_bars": half_life,
        "r_squared": r2,
        "speed": 1.0 - phi,
    }


def _efficiency_ratio(returns: list[float], block: int = 20) -> float | None:
    if len(returns) < block:
        return None
    ratios: list[float] = []
    for start in range(0, len(returns) - block + 1, block):
        segment = returns[start:start + block]
        denominator = sum(abs(value) for value in segment)
        if denominator > 0:
            ratios.append(abs(sum(segment)) / denominator)
    return _mean(ratios) if ratios else None


def _permutation_entropy(returns: list[float], order: int = 3) -> float | None:
    if len(returns) < order + 1:
        return None
    counts: dict[tuple[int, ...], int] = {}
    for start in range(0, len(returns) - order + 1):
        window = returns[start:start + order]
        pattern = tuple(sorted(range(order), key=lambda i: (window[i], i)))
        counts[pattern] = counts.get(pattern, 0) + 1
    total = sum(counts.values())
    if total <= 0:
        return None
    entropy = 0.0
    for count in counts.values():
        p = count / total
        if p > 0:
            entropy -= p * math.log(p)
    max_entropy = math.log(math.factorial(order))
    return entropy / max_entropy if max_entropy > 0 else None


def _clean_bars(rows: list[dict] | tuple[dict, ...]) -> list[dict]:
    cleaned: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        open_price = _finite(row.get("open"))
        if open_price is not None and open_price <= 0:
            open_price = None
        high = _finite(row.get("high"))
        low = _finite(row.get("low"))
        close = _finite(row.get("close"))
        if high is None or low is None or close is None:
            continue
        if high <= 0 or low <= 0 or close <= 0 or high < low:
            continue
        cleaned.append({
            "time": str(row.get("time") if row.get("time") is not None else ""),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
        })
    return cleaned


def _structure(metrics: dict) -> dict:
    hurst = (metrics.get("hurst") or {}).get("value")
    vr2 = next((item["ratio"] for item in metrics.get("variance_ratio", [])
                if item["q"] == 2), None)
    ac1 = (metrics.get("autocorrelation") or {}).get("lag1")
    if hurst is None:
        return {
            "code": "unknown",
            "label": "STRUCTURE UNCLEAR",
            "detail": "Not enough clean bars to estimate persistence.",
        }
    if hurst < 0.45:
        code, label = "mean_reverting", "ANTI-PERSISTENT / MEAN-REVERTING BIAS"
    elif hurst > 0.55:
        code, label = "trending", "PERSISTENT / TRENDING BIAS"
    else:
        code, label = "random_walk", "NEAR RANDOM WALK"
    parts = [f"Hurst H={hurst:.3f} (0.5 is a random walk)"]
    if vr2 is not None:
        parts.append(f"VR(2)={vr2:.3f}")
    if ac1 is not None:
        parts.append(f"lag-1 autocorrelation {ac1:+.3f}")
    return {
        "code": code,
        "label": label,
        "detail": "; ".join(parts) + ". Descriptive only; costs and "
                  "out-of-sample validation are not applied.",
    }


def analyze_bars(rows: list[dict] | tuple[dict, ...],
                 bootstrap_resamples: int = BOOTSTRAP_RESAMPLES,
                 bootstrap_seed: int = BOOTSTRAP_SEED) -> dict:
    """Compute descriptive mathematical diagnostics for OHLC bars."""
    bars = _clean_bars(rows)
    if len(bars) < MIN_BARS:
        return {
            "available": False,
            "reason": f"only {len(bars)} valid bars; at least {MIN_BARS} are required",
        }
    closes = [bar["close"] for bar in bars]
    returns: list[float] = []
    for index in range(1, len(closes)):
        previous = closes[index - 1]
        current = closes[index]
        if previous > 0 and current > 0:
            value = math.log(current / previous)
            if math.isfinite(value):
                returns.append(value)
    if len(returns) < MIN_BARS - 1:
        return {
            "available": False,
            "reason": f"only {len(returns)} valid log returns; at least {MIN_BARS - 1} are required",
        }

    volatility = _variance(returns)
    std = math.sqrt(volatility) if volatility is not None and volatility > 0 else None
    mean = _mean(returns)
    skew = None
    kurtosis = None
    if std is not None:
        m2 = sum((value - mean) ** 2 for value in returns) / len(returns)
        if m2 > 0:
            skew = (sum((value - mean) ** 3 for value in returns) / len(returns)) / (m2 ** 1.5)
            kurtosis = ((sum((value - mean) ** 4 for value in returns) / len(returns))
                        / (m2 ** 2) - 3.0)

    range_vols = _range_volatilities(bars)
    parkinson = range_vols["parkinson"]
    jarque_bera = _jarque_bera(skew, kurtosis, len(returns))

    ac_lags = {f"lag{lag}": _autocorr(returns, lag) for lag in (1, 2, 3, 4, 5)}
    ci95 = 1.96 / math.sqrt(len(returns))
    lb_lags = min(10, len(returns) // 5)
    lb_stat = None
    lb_p = None
    if lb_lags >= 1:
        n = len(returns)
        rho_sum = 0.0
        for lag in range(1, lb_lags + 1):
            rho = _autocorr(returns, lag)
            if rho is not None:
                rho_sum += rho * rho / (n - lag)
        lb_stat = n * (n + 2) * rho_sum
        lb_p = _chi2_sf(lb_stat, lb_lags)

    vrs = [item for item in (_variance_ratio(returns, q) for q in (2, 4, 8, 16))
           if item is not None]
    hurst = _hurst_aggregated(returns)
    dfa = _hurst_dfa(returns)
    ou = _ou_calibration(closes)
    efficiency = _efficiency_ratio(returns)
    entropy = _permutation_entropy(returns)
    bootstrap = _block_bootstrap(returns, bootstrap_resamples, bootstrap_seed)
    split_half = _split_half(returns)
    arch_lm = [item for item in (_arch_lm(returns, 5), _arch_lm(returns, 10))
               if item is not None]
    squared_memory = _squared_memory(returns)
    leverage = _leverage(returns)
    tail_risk = _tail_risk(returns)
    volatility_scaling = _volatility_scaling(returns)
    extreme_tail_risk = _extreme_tail_risk(returns)

    metrics = {
        "drift_per_bar_pct": mean * 100.0,
        "volatility_per_bar_pct": std * 100.0 if std is not None else None,
        "parkinson_volatility_pct": parkinson * 100.0 if parkinson is not None else None,
        "garman_klass_volatility_pct": (range_vols["garman_klass"] * 100.0
                                        if range_vols["garman_klass"] is not None else None),
        "rogers_satchell_volatility_pct": (range_vols["rogers_satchell"] * 100.0
                                           if range_vols["rogers_satchell"] is not None else None),
        "skew": skew,
        "excess_kurtosis": kurtosis,
        "jarque_bera": jarque_bera,
        "autocorrelation": ac_lags,
        "autocorrelation_ci95": ci95,
        "ljung_box": {
            "statistic": lb_stat,
            "df": lb_lags,
            "p_value": lb_p,
        },
        "variance_ratio": vrs,
        "hurst": hurst,
        "hurst_dfa": dfa,
        "ou": ou,
        "efficiency_ratio": efficiency,
        "permutation_entropy": entropy,
        "bootstrap": bootstrap,
        "split_half": split_half,
        "volatility_dynamics": {
            "arch_lm": arch_lm,
            "squared_autocorrelation": squared_memory["autocorrelation"],
            "squared_ljung_box": squared_memory["ljung_box"],
            "leverage": leverage,
        },
        "tail_risk": tail_risk,
        "volatility_scaling": volatility_scaling,
        "extreme_tail_risk": extreme_tail_risk,
    }
    payload = {
        "available": True,
        "observations": len(bars),
        "returns": len(returns),
        "period": [bars[0]["time"], bars[-1]["time"]],
        "last_close": closes[-1],
        "metrics": metrics,
        "structure": _structure(metrics),
        "note": NO_EDGE_NOTE,
    }
    return _round_nested(payload)


def _round_nested(value: Any, digits: int = 6) -> Any:
    if isinstance(value, dict):
        return {key: _round_nested(item, digits) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_nested(item, digits) for item in value]
    if isinstance(value, float):
        return _round(value, digits)
    return value


def _read_candles(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("the cache has no header row")
        fieldnames = {name.strip() for name in reader.fieldnames if name}
        missing = {"time", "high", "low", "close"} - fieldnames
        if missing:
            raise ValueError("the cache is missing columns: "
                             + ", ".join(sorted(missing)))
        rows: list[dict] = []
        for raw in reader:
            row = {str(key).strip(): value for key, value in raw.items() if key}
            try:
                high = float(row["high"])
                low = float(row["low"])
                close = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if not all(math.isfinite(item) and item > 0
                       for item in (high, low, close)):
                continue
            if high < low:
                continue
            open_price = None
            if row.get("open") not in (None, ""):
                try:
                    candidate = float(row["open"])
                except (TypeError, ValueError):
                    candidate = None
                if candidate is not None and math.isfinite(candidate) and candidate > 0:
                    open_price = candidate
            rows.append({
                "time": str(row.get("time") or "").strip(),
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
            })
        return rows


class MathDiagnosticsService:
    def __init__(self, root: str | Path,
                 clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self._clock = clock
        self._analysis_cache: dict[tuple[str, int, int], dict] = {}

    def dataset_list(self) -> list[dict]:
        items = []
        for key in DATASET_KEYS:
            meta = DATASETS_BY_KEY[key]
            path = self.root / "state" / meta["file"]
            items.append({
                "key": key,
                "label": meta["label"],
                "symbol": meta["symbol"],
                "timeframe": meta["timeframe"],
                "window": meta["window"],
                "source": meta["source"],
                "available": path.is_file(),
                "spent_cache": True,
                "trial_data": False,
            })
        return items

    def diagnostics(self, dataset: str | None = None) -> dict:
        key = (dataset or DEFAULT_DATASET).strip()
        meta = DATASETS_BY_KEY.get(key)
        if meta is None:
            raise APIError(422, "validation_error",
                           f"unsupported dataset {key!r}; only spent research "
                           "caches in the allow-list are readable")
        datasets = self.dataset_list()
        base: dict[str, Any] = {
            "available": False,
            "dataset": key,
            "label": meta["label"],
            "symbol": meta["symbol"],
            "timeframe": meta["timeframe"],
            "window": meta["window"],
            "source": meta["source"],
            "spent_cache": True,
            "trial_data": False,
            "note": NO_EDGE_NOTE,
            "default_dataset": DEFAULT_DATASET,
            "datasets": datasets,
            "as_of_utc": datetime.fromtimestamp(
                self._clock(), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        }
        path = self.root / "state" / meta["file"]
        try:
            stat = path.stat()
        except FileNotFoundError:
            return {**base, "reason": f"{meta['source']} does not exist"}
        except OSError as exc:
            return {**base, "reason": f"{meta['source']} could not be read: {exc}"}
        cache_key = (key, stat.st_mtime_ns, stat.st_size)
        analysis = self._analysis_cache.get(cache_key)
        if analysis is None:
            try:
                rows = _read_candles(path)
            except FileNotFoundError:
                return {**base, "reason": f"{meta['source']} does not exist"}
            except OSError as exc:
                return {**base, "reason": f"{meta['source']} could not be read: {exc}"}
            except (ValueError, csv.Error) as exc:
                return {**base, "reason": f"{meta['source']} is not a valid bar cache: {exc}"}
            analysis = analyze_bars(rows)
            if not analysis.get("available"):
                return {**base, "reason": f"{meta['source']}: {analysis.get('reason', 'unusable bars')}"}
            self._analysis_cache[cache_key] = analysis
        return {**base, **analysis}


__all__ = [
    "BOOTSTRAP_RESAMPLES",
    "BOOTSTRAP_SEED",
    "DATASETS_BY_KEY",
    "DATASET_KEYS",
    "DEFAULT_DATASET",
    "MIN_BARS",
    "MathDiagnosticsService",
    "NO_EDGE_NOTE",
    "analyze_bars",
]
