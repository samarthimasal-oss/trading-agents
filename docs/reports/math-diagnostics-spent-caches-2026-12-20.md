# Mathematical diagnostics on spent caches — 2026-12-20

Read-only descriptive study. The request was to move toward more mathematics
instead of breakout-style rules. While the pre-registered forward trial is
pending, strategy code, `config.json`, the frozen source digest and funded/live
permissions are locked, and `trial1` bars must not be read. The safe step is
therefore a reusable **mathematical diagnostics layer** computed only over
allow-listed, already-spent research caches. It does not replay entries/exits,
does not model costs, does not change any strategy and is **not evidence of a
tradable edge**.

## 1. What was added

- `api/services/math_service.py`: pure-Python/NumPy-free (stdlib only)
  descriptive statistics over OHLC bars:
  - log-return mean/drift, realized volatility, Parkinson high-low volatility,
    skew and excess kurtosis;
  - autocorrelation lags 1–5, an i.i.d. 95% band `1.96 / sqrt(n)`, and a
    Ljung-Box portmanteau test (10 lags);
  - variance-ratio ladder `q = 2, 4, 8, 16` with the standard homoskedastic
    `z` statistic and two-sided normal `p` value;
  - Hurst exponent via aggregated-variance scaling of non-overlapping block
    sums (`q = 2, 4, 8, 16, 32, 64`, requiring at least 10 blocks per scale);
  - AR(1) calibration on demeaned log closes interpreted as an
    Ornstein-Uhlenbeck process (`phi`, `speed = 1 - phi`, half-life
    `-ln(2) / ln(phi)` when `0 < phi < 1`);
  - efficiency ratio (average 20-bar `|net move| / path length`) and order-3
    permutation entropy normalised by `ln(6)`;
  - a coarse structure label: `H < 0.45` anti-persistent/mean-reverting,
    `H > 0.55` persistent/trending, otherwise near random walk.
- `GET /api/v1/math/diagnostics?dataset=<key>`: auth-protected read-only
  endpoint. Only the 12 hard-coded spent cache keys (XAUUSD/EURUSD/GBPUSD/
  USDJPY × dev M15 / later M15 / one-year H1) are allowed. Any other key,
  including `xauusd_trial1`, is rejected with `422 validation_error`.
- `/math` console page (`Math Diagnostics`): dataset selector, structure
  summary, variance-ratio ladder, distribution/memory cards, OU calibration and
  a methodology panel with explicit "no edge claim / spent cache" notes and
  unavailable/error states.
- `scripts/math_diagnostics.py`: reproducible CLI (`--dataset`, `--all`,
  `--json`).
- Tests: `tests/test_math_service.py` covers chi-square survival, i.i.d.
  near-random-walk behaviour, negative- and positive-autocorrelation regimes,
  OU parameter recovery, malformed/short bars, allow-listed reads and
  rejection of trial-like keys; `tests/test_api_foundation.py` covers auth,
  the live endpoint, allow-list metadata and 422 on unsupported datasets; web
  tests cover rendering, dataset switching and unreadable-cache states.

No file under `agents/`, `core/`, `execution/`, `market/`, `research/`,
`strategies/`, `main.py` or `runner.py` was touched; `config.json` and
`config.paper-candidate.json` were not read or modified for this change; and
`state/bt_XAUUSD_trial1.csv` was never read.

## 2. Observed diagnostics (spent caches)

Reproduce with `python scripts/math_diagnostics.py` (XAUUSD) or
`python scripts/math_diagnostics.py --all`.

| Dataset | Bars | Period (UTC) | Hurst H | VR(2) | VR(4) | VR(8) | VR(16) | AC(1) | LB p (10) | OU phi | OU half-life (bars) | ER (20) | Perm. entropy |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 7,980 | 2026-06-22 00:15 → 2026-10-26 19:15 | 0.4945 | 0.9776 | 0.9495 | 0.9345 | 0.9330 | -0.0224 | 0.1496 | 0.999449 | 1,258.1 | 0.2300 | 0.9998 |
| `xauusd_m15_later` | 5,580 | 2026-09-10 22:15 → 2026-12-09 05:45 | 0.5009 | 0.9691 | 0.9669 | 0.9679 | 1.0433 | -0.0309 | 0.0006 | 0.999617 | 1,811.0 | 0.2432 | 0.9999 |
| `xauusd_h1_year` | 5,820 | 2025-12-03 16:00 → 2026-12-09 05:00 | 0.5272 | 0.9834 | 0.9690 | 0.9762 | 1.0160 | -0.0164 | 0.0059 | 0.999340 | 1,050.6 | 0.2486 | 0.9999 |

Additional XAUUSD sample statistics:

| Dataset | Realized vol / bar | Parkinson vol / bar | Skew | Excess kurtosis | AC 95% band | LB Q (df 10) | VR(2) z (p) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 0.1449% | 0.1488% | +0.178 | 13.28 | ±0.0219 | 14.54 | -2.00 (0.045) |
| `xauusd_m15_later` | 0.1594% | 0.1643% | +0.563 | 10.98 | ±0.0262 | 30.96 | -2.31 (0.021) |
| `xauusd_h1_year` | 0.3790% | 0.3859% | -1.054 | 18.42 | ±0.0257 | 24.71 | -1.26 (0.207) |

Across all 12 allow-listed spent caches: Hurst ranged 0.477–0.527, VR(2)
0.966–1.037, AC(1) -0.0339 to +0.0367, efficiency ratio 0.2156–0.2486 and
permutation entropy 0.9991–1.0000; every window fell in the coarse
`random_walk` band (H between 0.45 and 0.55).

## 3. How to read these numbers honestly

- **Shape is close to a random walk, with a very small mean-reverting tilt.**
  Lag-1 autocorrelation is negative but tiny (-0.016 to -0.031), VR(2) is
  0.969–0.983, and order-3 permutation entropy is essentially saturated. The
  Ljung-Box test rejects strict i.i.d. returns on the later M15 and H1 windows
  (p = 0.0006 and 0.0059), but the rejected dependence is only a few percent —
  consistent with microstructure noise, bid-ask bounce or small residual
  structure, not a large forecastable move.
- **The OU half-life is not a cycle forecast.** `phi` is 0.9993–0.9996, so the
  implied half-life is 1,051–1,811 bars: longer than the reliable memory of
  these windows. The AR(1) fit mostly reflects slow drift/level changes, not a
  usable oscillation.
- **Effect size versus costs.** Multiplying each bar's realized volatility by
  `|AC(1)|` gives an idealized one-bar reversal swing of about 13.0, 18.5 and
  23.4 XAUUSD points on dev, later and H1. Against the study's 20-point spread
  floor plus $7/lot commission and slippage (and with no entry/exit timing or
  multiple-testing correction), that is not a tradable edge. The variance-ratio
  z-scores also assume homoskedasticity and overlapping windows, so the nominal
  p values are optimistic.
- **Windows are reused.** Dev, later and the one-year H1 caches have already
  been used in earlier studies and overlap each other. Any pattern here is
  in-sample description; no parameter was tuned and no candidate was
  registered.
- **Fat tails are visible.** Excess kurtosis 10.98–18.42 and non-zero skew
  confirm rare large moves, another reason a Gaussian/AR(1) reading would
  overstate the small linear dependence.

## 4. Verdict and next steps

The mathematics does **not** support adding another breakout or mean-reversion
entry rule on these windows. The existing locked forward trial remains the
only path to promotion: keep collecting fresh `trial1` bars, do not peek at
them, and evaluate at or after **2027-01-27 23:59 UTC** with at least 100
candidate trades. If it fails, this diagnostics layer can help specify and
pre-register a genuinely new hypothesis (with costs and multiple-testing
allowances) before a new untouched window is allocated. Live and funded
trading stay disabled.

## 5. Verification

- Python: `junit` 704 tests, 0 failures, 0 errors, 0 skipped.
- Web: 127 tests passed across 31 test files; `npm run typecheck` and
  `npm run build` pass.
- Frozen source digest unchanged:
  `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.
- Secret audit and `git diff --check` clean at commit time.
