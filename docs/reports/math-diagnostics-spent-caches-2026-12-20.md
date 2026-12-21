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
    `z` statistic and two-sided normal `p` value, plus the Lo-MacKinlay
    heteroskedasticity-consistent robust `z` and `p`;
  - Hurst exponent via aggregated-variance scaling of non-overlapping block
    sums (`q = 2, 4, 8, 16, 32, 64`, requiring at least 10 blocks per scale),
    cross-checked with order-1 detrended fluctuation analysis (DFA);
  - circular block-bootstrap 95% intervals (200 resamples, deterministic
    seed, block length scaled to `2 * n^(1/3)`) for AC(1), VR(2) and VR(4);
  - split-half repeats of Hurst, VR(2) and AC(1) with a same-side-of-null
    consistency flag;
  - volatility dynamics: Engle ARCH-LM test at 5 and 10 lags (n x R-squared
    from squared demeaned returns on their own lags), squared-return
    autocorrelation lags 1-5 with a 10-lag Ljung-Box test, and leverage-style
    next-bar proxies (`corr(r_t, r_(t+1)^2)` and the down/up ratio of mean
    `|r_(t+1)|` after negative versus positive bars);
  - range-volatility cross-checks per bar: Parkinson, Garman-Klass and
    Rogers-Satchell (the latter two when `open` is present in the cache);
  - Jarque-Bera normality test from sample skewness and excess kurtosis;
  - causal RiskMetrics-style EWMA volatility scaling (`lambda = 0.94`,
    30-bar squared-return seed) followed by a full re-test of ARCH-LM,
    squared-return memory, skew/kurtosis, Jarque-Bera, autocorrelation and
    variance ratio on the standardized returns, plus the latest EWMA
    per-bar volatility;
  - Hill tail indices on the top 10% of negative returns (losses) and
    positive returns (gains), and a Pareto EVT 99% one-bar loss estimate
    (`VaR = u * (k / (N * 0.01))^(1/alpha)`, `ES = VaR * alpha / (alpha - 1)`),
    using total return observations `N`, the threshold `u`, the `k`
    exceedances and the fitted tail index `alpha`; each side needs at least
    50 observations and the EVT extrapolation is reported only when the
    target probability lies beyond the threshold;
  - empirical one-bar tail risk: 95%/99% historical VaR and expected
    shortfall, worst/best bar, downside deviation below zero and a quantile
    summary;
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
  summary, variance-ratio ladder (homoskedastic and robust), distribution/memory
  cards, volatility dynamics/tail panel (ARCH-LM, squared-return memory,
  leverage proxies, range volatility estimators, Jarque-Bera, historical
  VaR/expected shortfall), tail risk panel, EWMA volatility-scaling panel,
  extreme-value Hill/Pareto panel, OU calibration,
  block-bootstrap/split-half robustness panel and a methodology panel with
  explicit "no edge claim / spent cache" notes and unavailable/error states.
- `scripts/math_diagnostics.py`: reproducible CLI (`--dataset`, `--all`,
  `--json`) with ARCH-LM and Jarque-Bera p columns, 95% expected shortfall,
  scaled ARCH-LM p, loss Hill tail index and EVT 99% VaR.
- Tests: `tests/test_math_service.py` covers chi-square survival, i.i.d.
  near-random-walk behaviour, negative- and positive-autocorrelation regimes,
  OU parameter recovery, robust-variance behaviour under volatility clustering,
  DFA ordering, deterministic block-bootstrap intervals, split-half
  consistency, ARCH-LM sensitivity to clustered versus i.i.d. variance,
  leverage-ratio asymmetry, Jarque-Bera fat-tail rejection, range-volatility
  identities and missing-open fallback, tail-risk ordering, causal EWMA
  standardization and its re-tests, Hill Pareto-index recovery and bounds,
  EVT loss/gain tail estimation, cache reuse and refresh, minimum-length
  handling, malformed/short bars, allow-listed reads and rejection of
  trial-like keys; `tests/test_api_foundation.py` covers auth,
  the live endpoint, robust/DFA/bootstrap/ARCH/tail/scaling/EVT payload fields,
  fail-closed small-tail handling, allow-list
  metadata and 422 on unsupported datasets; web tests cover rendering, dataset
  switching and unreadable-cache states.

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

### Robustness follow-up

The first pass used homoskedastic variance-ratio standard errors, which can
overstate significance. The same day the service gained a Lo-MacKinlay
heteroskedasticity-consistent `z`, a circular block bootstrap (200 resamples,
deterministic seed `20261220`; block length 40 for the 7,980-return XAUUSD dev
cache), order-1 DFA and split-half stability.

| Dataset | DFA H | VR(2) z (p, homosk.) | VR(2) z (p, robust) | VR(2) 95% CI | AC(1) 95% CI | Split same side (H / VR2 / AC1) |
|---|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 0.4834 | -2.00 (0.0450) | -1.32 (0.1880) | [0.9460, 1.0100] | [-0.0540, 0.0100] | Y / Y / Y |
| `xauusd_m15_later` | 0.5453 | -2.31 (0.0208) | -1.53 (0.1256) | [0.9375, 0.9980] | [-0.0627, -0.0022] | N / Y / Y |
| `xauusd_h1_year` | 0.5136 | -1.26 (0.2065) | -0.65 (0.5134) | [0.9370, 1.0320] | [-0.0623, 0.0319] | Y / Y / Y |

Across the 12 caches:

- robust VR(2) `p` values ranged 0.0567–0.8258, so **none is significant at
  5%** after allowing for heteroskedasticity;
- DFA H ranged 0.4714–0.5453, consistent with the aggregated-variance Hurst
  estimates being close to 0.5;
- 6 of 36 unadjusted bootstrap intervals excluded their null (2 AC(1), 2
  VR(2), 2 VR(4)); with three correlated metrics per dataset and no
  multiple-testing correction, that is not a discovery;
- split-half sign consistency was 7/12 for Hurst, 8/12 for VR(2) and 8/12 for
  AC(1), with XAUUSD M15 later flipping Hurst sign between halves.

The robust check therefore **weakens, rather than strengthens**, the tiny
mean-reverting tilt: the nominal homoskedastic p-values were mostly an artefact
of assuming constant variance and ignoring multiplicity.

### Volatility dynamics and tails follow-up (2026-12-21)

The next layer tested whether the constant-variance Gaussian assumption holds
at all, and measured tail risk and range-volatility cross-checks.

| Dataset | Realized vol/bar | Parkinson | Garman-Klass | Rogers-Satchell | ARCH-LM Q(5) (p) | ARCH-LM Q(10) (p) | Squared AC(1) | Squared LB Q(10) (p) | Jarque-Bera (p) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 0.1449% | 0.1488% | 0.1489% | 0.1520% | 105.15 (<0.0001) | 113.72 (<0.0001) | +0.0862 | 147.03 (<0.0001) | 58,709.1 (<0.0001) |
| `xauusd_m15_later` | 0.1594% | 0.1643% | 0.1655% | 0.1741% | 132.99 (<0.0001) | 194.98 (<0.0001) | +0.0982 | 288.29 (<0.0001) | 28,342.8 (<0.0001) |
| `xauusd_h1_year` | 0.3790% | 0.3859% | 0.3907% | 0.4009% | 243.80 (<0.0001) | 350.50 (<0.0001) | +0.1340 | 661.59 (<0.0001) | 83,311.1 (<0.0001) |

`p` values are reported as `<0.0001` when the six-decimal payload rounds to
zero; on the underlying samples they are far smaller.

| Dataset | VaR 95% (1 bar) | ES 95% | VaR 99% | ES 99% | Worst bar | Downside dev. (below 0) | Down/up next \|r\| ratio | corr(r_t, r_(t+1)^2) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 0.2117% | 0.3205% | 0.3779% | 0.5442% | -1.7413% | 0.1013% | 0.9605 | +0.0197 |
| `xauusd_m15_later` | 0.2306% | 0.3507% | 0.4158% | 0.5932% | -1.3982% | 0.1098% | 0.9936 | +0.0164 |
| `xauusd_h1_year` | 0.5186% | 0.9284% | 1.1822% | 1.7699% | -5.8846% | 0.2799% | 0.9948 | -0.0408 |

Across all 12 allow-listed spent caches:

- **Heteroskedasticity is universal.** ARCH-LM Q(5) ranged 66.22–558.56 and
  Q(10) 72.50–562.42; every p-value is below the six-decimal floor. Squared
  return autocorrelation at lag 1 was positive everywhere (+0.0615 to +0.2487),
  and squared-return Ljung-Box Q(10) ranged 86.54–697.18 with every p-value
  below the floor. The i.i.d. constant-variance null is rejected in every
  spent cache.
- **Fat tails are universal.** Jarque-Bera statistics ranged 10,682.7–2,632,734
  with every p-value below the floor. Across all 12 caches excess kurtosis
  ranged 6.69–88.48 and skew -4.745 to +0.705 (the three XAUUSD windows had
  excess kurtosis 10.98–18.42 and skew -1.054 to +0.563).
- **Range estimators agree closely.** Garman-Klass 0.0311–0.3907%, Rogers-
  Satchell 0.0311–0.4009%, Parkinson 0.0316–0.3859% and close-to-close realized
  vol 0.0335–0.3790% across the 12 caches, so the volatility level is not an
  artefact of one estimator. They require `open`, which all caches carry; if a
  cache omits it, those two fields fail closed as unavailable.
- **Leverage is mixed across symbols.** The down/up next-|return| ratio ranged
  0.9492–1.1424 and `corr(r_t, r_(t+1)^2)` ranged -0.1632 to +0.0339. USDJPY
  showed the clearest leverage-like pattern (ratios 1.12, corr -0.163 to
  -0.052), while XAUUSD showed no consistent effect (ratios 0.961, 0.994,
  0.995; corr +0.020, +0.016, -0.041).
- **One-bar tail risk is large relative to microstructure costs.** Across the
  12 caches, 95% historical VaR ranged 0.0463–0.5186%, 95% expected shortfall
  0.0744–0.9284%, downside deviation 0.0231–0.2799%, and the worst single bar
  ranged -5.885% to -0.383%. These are in-sample one-bar descriptions, not
  forecasts or risk limits.

This reinforces the earlier verdict from a second direction: the data are
strongly conditionally heteroskedastic and fat-tailed, so normal-theory
variance-ratio z-scores and AR(1)/OU Gaussian reading overstate precision. Any
future hypothesis must pre-specify volatility scaling, tail-robust inference and
costs. It still does **not** change any strategy, configuration or permission.

### EWMA volatility scaling and extreme-value tails follow-up (2026-12-21)

To check how much of the clustering is captured by a simple causal volatility
model, returns were divided by the square root of an EWMA variance
(`lambda = 0.94`, seeded on the first 30 squared returns), then the clustering
and dependence checks were re-run on the standardized observations.

| Dataset | Std. obs | Latest EWMA vol/bar | ARCH-LM Q(5) (p) | ARCH-LM Q(10) (p) | Squared AC(1) | Squared LB p | Excess kurtosis | JB p | AC(1) | VR(2) robust p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 7,949 | 0.0986% | 0.88 (0.9718) | 2.49 (0.9910) | +0.0087 | 0.9899 | 30.78 | <0.0001 | -0.0194 | 0.1284 |
| `xauusd_m15_later` | 5,549 | 0.1892% | 16.40 (0.0058) | 19.88 (0.0304) | +0.0331 | 0.0193 | 13.28 | <0.0001 | -0.0273 | 0.0932 |
| `xauusd_h1_year` | 5,789 | 0.3104% | 7.93 (0.1600) | 12.45 (0.2563) | +0.0230 | 0.2518 | 10.01 | <0.0001 | -0.0042 | 0.7664 |

Across all 12 caches:

- **EWMA scaling absorbs most linear variance clustering.** Standardized
  squared-return AC(1) fell from +0.0615–+0.2487 to +0.0045–+0.0331, and the
  scaled ARCH-LM rejected at 5% in only 1 of 12 caches (`xauusd_m15_later`,
  p = 0.0058 at 5 lags and 0.0304 at 10); squared Ljung-Box rejected in that
  same cache only (p = 0.0193). The earlier ARCH and squared-memory rejections
  therefore mostly reflect a slowly moving volatility scale that a simple
  causal EWMA captures.
- **Fat tails survive volatility scaling.** Standardized excess kurtosis
  remained 10.01–75.27 (raw 6.69–88.48) and Jarque-Bera still rejected in all
  12 caches (p < 0.0001). EWMA-z returns remain far from Gaussian, so
  normal-theory standard errors stay unreliable even after variance scaling.
- **Dependence after scaling is tiny and inconsistent.** Standardized AC(1)
  was -0.0406 to +0.0059 and VR(2) 0.9595–1.0059. The robust VR(2) p-value fell
  below 5% in 2 of 12 caches (`gbpusd_m15_dev` 0.0009, `eurusd_m15_dev` 0.0120),
  with effect sizes near -4% and no multiple-testing adjustment; that is not a
  tradable edge and no rule was changed.

Hill tail indices (top 10% of each side's observations) and a Pareto
extrapolation to a 1% per-bar loss probability:

| Dataset | Loss obs / exceedances | Loss Hill alpha | Loss threshold | Gain Hill alpha | EVT VaR 99% | Historical VaR 99% | EVT ES 99% | Historical ES 99% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `xauusd_m15_dev` | 4,004 / 400 | 2.898 | 0.2117% | 2.616 | 0.3692% | 0.3779% | 0.5637% | 0.5442% |
| `xauusd_m15_later` | 2,893 / 289 | 2.741 | 0.2254% | 2.442 | 0.4107% | 0.4158% | 0.6467% | 0.5932% |
| `xauusd_h1_year` | 2,919 / 291 | 2.112 | 0.5185% | 2.238 | 1.1111% | 1.1822% | 2.1104% | 1.7699% |

Across all 12 caches:

- **Heavy but finite-variance tails.** Loss Hill alpha ranged 2.112–2.909 and
  gain Hill alpha 2.238–2.915. All exceed 2 (finite variance under a Pareto
  tail) and all are below 4 (infinite fourth moment), matching the persistent
  excess kurtosis; gain and loss tails are of similar thickness.
- **EVT VaR agrees with the historical 99% quantile; EVT ES is larger.** The
  Pareto EVT 99% loss estimate was 0.940–1.032x the historical 99% VaR, while
  EVT 99% expected shortfall exceeded the historical ES in all 12 caches
  (+0.4% to +19.2%). The Pareto tail formula
  `ES = VaR * alpha / (alpha - 1)` adds tail mass beyond the empirical
  threshold; these are model-based descriptive tail fits on spent windows, not
  forecasts or risk limits. Each side needs at least 50 observations to fit;
  the threshold is the 90th percentile of that side's observations and the 1%
  per-bar probability is applied to the total return count `N`, not just the
  losing subset.

## 3. How to read these numbers honestly

- **Shape is close to a random walk, with a very small mean-reverting tilt.**
  Lag-1 autocorrelation is negative but tiny (-0.016 to -0.031), VR(2) is
  0.969–0.983, and order-3 permutation entropy is essentially saturated. The
  Ljung-Box test rejects strict i.i.d. returns on the later M15 and H1 windows
  (p = 0.0006 and 0.0059), but the rejected dependence is only a few percent —
  consistent with microstructure noise, bid-ask bounce or small residual
  structure, not a large forecastable move. The robust variance-ratio z and
  block-bootstrap intervals do not confirm the tilt: no robust VR(2) test
  reaches 5%, and the split-half signs are not stable across all caches.
- **The OU half-life is not a cycle forecast.** `phi` is 0.9993–0.9996, so the
  implied half-life is 1,051–1,811 bars: longer than the reliable memory of
  these windows. The AR(1) fit mostly reflects slow drift/level changes, not a
  usable oscillation.
- **Effect size versus costs.** Multiplying each bar's realized volatility by
  `|AC(1)|` gives an idealized one-bar reversal swing of about 13.0, 18.5 and
  23.4 XAUUSD points on dev, later and H1. Against the study's 20-point spread
  floor plus $7/lot commission and slippage (and with no entry/exit timing or
  multiple-testing correction), that is not a tradable edge. The variance-ratio
  z-scores assume homoskedasticity and overlapping windows, so the nominal
  p values are optimistic; the robust z removes even that nominal significance.
- **Windows are reused.** Dev, later and the one-year H1 caches have already
  been used in earlier studies and overlap each other. Any pattern here is
  in-sample description; no parameter was tuned and no candidate was
  registered.
- **Fat tails and conditional heteroskedasticity are strong.** Across all 12
  caches excess kurtosis ranged 6.69–88.48 (10.98–18.42 on XAUUSD) and skew
  -4.745 to +0.705; universal ARCH-LM rejection, universal Jarque-Bera
  rejection and positive squared-return autocorrelation (+0.0615 to +0.2487)
  show returns are neither Gaussian nor constant variance. Three range
  estimators agree with realized volatility, so the clustering is not an
  artefact of one measure. Another reason Gaussian/AR(1) standard errors
  overstate the tiny linear dependence.
- **EWMA scaling and EVT tails narrow the claim.** Causal EWMA scaling removes
  most ARCH and squared-return significance (only `xauusd_m15_later` still
  rejects), so the data are well described as conditionally heteroskedastic
  with a slowly moving scale; standardized excess kurtosis remains 10.0–75.3
  and Jarque-Bera still rejects, so fat tails are real beyond EWMA scaling.
  Hill indices 2.11–2.92 put both tails in the finite-variance,
  infinite-fourth-moment regime; Pareto EVT VaR99 agrees with historical VaR99
  (0.94–1.03x) while EVT ES99 is 0.4–19.2% higher.

## 4. Verdict and next steps

The mathematics does **not** support adding another breakout or mean-reversion
entry rule on these windows. The existing locked forward trial remains the
only path to promotion: keep collecting fresh `trial1` bars, do not peek at
them, and evaluate at or after **2027-01-27 23:59 UTC** with at least 100
candidate trades. If it fails, this diagnostics layer can help specify and
pre-register a genuinely new hypothesis (with costs, volatility scaling,
tail-robust inference and multiple-testing allowances) before a new untouched
window is allocated. Live and funded trading stay disabled.

## 5. Verification

- Python: `junit` 719 tests, 0 failures, 0 errors, 0 skipped.
- Web: 127 tests passed across 31 test files; `npm run typecheck` and
  `npm run build` pass.
- Frozen source digest unchanged:
  `af9e062a9b4bdf328e1a0d2ea599f3b57191e685387ff175b06d10343289bc04`.
- Secret audit and `git diff --check` clean at commit time.
