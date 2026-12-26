# Validation and overfitting-control research - primary-source review (2026-12-24)

**Status: research review only. No new strategy was tested, no holdout was
opened, no spent sample was re-tuned and no live permission changed.** The
evidence verdict remains **NO VALIDATED POSITIVE EDGE**: 0 passed official
trials, 5 failed after costs and 1 sealed pending (`trial1`, locked until
2027-01-27 23:59:00 UTC). The four separate non-frozen pre-registered lab
hypotheses were all rejected (0 passed / 4 rejected). Live stays disabled and
funded size stays `0.00`.

## 1. Why validation is the bottleneck

The repository already has a frozen validation module and a research registry,
but the evidence record is still negative: every completed official trial and
every separate pre-registered lab failed after costs. The primary literature
reviewed below explains why "try more variants until one looks good" is
especially dangerous in finance: with enough trials, even random or skill-less
series can produce high in-sample Sharpe ratios and statistically significant
backtests that fail out of sample.

The purpose of this review is therefore to harden the **rejection** side. The
shipped gate cannot create an edge and cannot prove profitability; it exists to
refuse candidates without honest, complete, cost-stressed, multiple-testing-aware
evidence.

## 2. Sources and access notes

| Source | Identifier / author | What was verified | Access |
|---|---|---|---|
| [The Sharpe Ratio Efficient Frontier](https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf) | Bailey & Lopez de Prado, *Journal of Risk* 15(2), 2012 (SSRN 1821643) | PSR and MinTRL formulas; MinTRL in observations; 95% example | Author PDF downloaded and text extracted |
| [The Deflated Sharpe Ratio](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) | Bailey & Lopez de Prado, *Journal of Portfolio Management* 40(5), 2014 (SSRN 2460551) | Expected maximum Sharpe across `N` trials; DSR = PSR with deflated threshold; 0.95 confidence; trial count and cross-trial Sharpe variance required | Author PDF downloaded and text extracted |
| [The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) | Bailey, Borwein, Lopez de Prado & Zhu, working paper dated Feb 2015 | CSCV symmetric IS/OOS splits, `omega`/`lambda` rank logit, PBO; `S=16` gives 12,780 combinations; customary rejection when PBO > 0.05 | Author PDF downloaded and text extracted |
| [Pseudo-Mathematics and Financial Charlatanism](https://www.davidhbailey.com/dhbpapers/backtest-pseudo.pdf) | Bailey, Borwein, Lopez de Prado & Zhu, *Notices of the AMS* 61(5), 2014 | MinBTL formula and bound; 5 years allow about 45 independent configurations at target expected max Sharpe 1; MinBTL is necessary, not sufficient | Author PDF downloaded and text extracted |
| [Statistical Overfitting and Backtest Performance](https://www.davidhbailey.com/dhbpapers/overfitting.pdf) | Bailey, Ger, Lopez de Prado, Sim & Wu, 7 Oct 2014 | Random-walk overfitting simulator: optimized rules that look good in-sample fail out of sample | Author PDF downloaded and text extracted |
| [Backtesting Strategies Based on Multiple Signals](https://www.nber.org/papers/w21329) | Novy-Marx, NBER Working Paper 21329, July 2015, DOI [10.3386/w21329](https://doi.org/10.3386/w21329) | Multi-signal combinations severely overfit; randomly generated signals can look highly significant; selecting best `k` of `n` is almost as biased as best of `n^k` | NBER landing page fetched; direct PDF blocked |
| [A Taxonomy of Anomalies and Their Trading Costs](https://www.nber.org/papers/w20721) | Novy-Marx & Velikov, NBER Working Paper 20721, Dec 2014, DOI [10.3386/w20721](https://doi.org/10.3386/w20721) | Costs reduce profitability and statistical significance; buy/hold spread most effective simple mitigation; few anomalies with one-sided monthly turnover > 50% stay significant net | NBER landing page fetched; direct PDF blocked |
| [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) | scikit-learn documentation | Time-ordered train/test splits; expanding train sets; `gap` excludes samples before test | Official docs fetched |
| [Common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html) | scikit-learn documentation | Data leakage; test data must never drive model choices; reproducibility | Official docs fetched |
| [Lookahead analysis](https://www.freqtrade.io/en/stable/lookahead-analysis/) and [Recursive analysis](https://www.freqtrade.io/en/stable/recursive-analysis/) | Freqtrade documentation | Precomputed full-dataframe backtests can leak; limited live history can change recursive indicator values; docs state caveats | Official docs fetched |

Access limits: the web search endpoint returned `HTTP 402`; SSRN, AMS and
direct NBER PDF endpoints were blocked (`403` or unsupported content); some
older AQR URLs moved/returned `404` and are not cited. The NBER w22208
volatility-management paper (Moreira & Muir, May 2016) was checked as
background context only and is not used to validate anything in this
repository. No third-party code was imported or copied.

## 3. Verified statistical controls

### 3.1 PSR and MinTRL (Bailey & Lopez de Prado, 2012)

The "Sharpe Ratio Efficient Frontier" paper defines the Probabilistic Sharpe
Ratio as the probability that the true Sharpe ratio exceeds a benchmark
`SR*`, accounting for sample length and non-normal returns:

```text
PSR(SR*) = Phi( (SR - SR*) * sqrt(n - 1)
                / sqrt(1 - skew*SR + ((kurtosis - 1)/4) * SR^2) )
```

Skewness is the third central standardized moment and kurtosis is the raw
fourth moment (3 for a Normal distribution). The paper expresses the Minimum
Track Record Length in **observations**, not years:

```text
MinTRL = 1 + [1 - skew*SR + ((kurtosis - 1)/4) * SR^2]
             * (Phi^-1(confidence) / (SR - SR*))^2
```

At 95% confidence the one-sided normal quantile is about 1.6449. The paper
gives an example: an annualized Sharpe of 2 versus a benchmark of 1 requires
about 2.73 years of daily IID Normal returns. Two consequences follow for the
gate: a high Sharpe on a short or skewed sample is not enough, and MinTRL must
be compared with the actual number of observations.

### 3.2 Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014)

The Deflated Sharpe Ratio corrects for selection bias, backtest overfitting and
non-normality. Under the paper's assumptions, the expected maximum Sharpe
across `N` trials is approximated by:

```text
E[max_N] ~= (1 - gamma) * Z^-1(1 - 1/N)
           + gamma * Z^-1(1 - 1/(N*e))
E[max SR] = sqrt(Var({SR_trials})) * E[max_N]
```

where `gamma` is the Euler-Mascheroni constant and `Var({SR_trials})` is the
variance of Sharpe ratios across the trial family. DSR then evaluates PSR with
the threshold replaced by `E[max SR]`; the paper uses a 0.95 confidence
convention.

The gate therefore requires:

- `n_trials` disclosed as an integer >= 1;
- every trial's Sharpe ratio disclosed, with length equal to `n_trials`;
- positive cross-trial Sharpe variance when `n_trials > 1`;
- DSR >= 0.95.

A family with wide variation in trial Sharpes receives a much higher
deflation threshold. Hiding failed or abandoned variants would understate the
selection bias; the gate treats undisclosed trials as a rejection, not a
warning.

### 3.3 PBO and CSCV (Bailey, Borwein, Lopez de Prado & Zhu, 2015)

The backtest-overfitting paper argues that a single hold-out is unreliable for
model selection in finance and proposes Combinatorially Symmetric
Cross-Validation (CSCV). The performance matrix is split into `S` blocks; for
every choice of `S/2` in-sample blocks, the complement is out-of-sample:

- the in-sample best configuration is selected;
- its out-of-sample relative rank is converted to `omega = rank / (N + 1)`
  with rank 1 = worst;
- `lambda = ln(omega / (1 - omega))`; negative `lambda` means the selected
  configuration is below the OOS median;
- PBO is the share of symmetric splits with `lambda < 0`.

For `S = 16` the paper reports 12,780 combinations. It states that, following
the customary Neyman-Pearson approach, a model would be rejected when PBO is
estimated to be **greater than 0.05**.

The gate requires deterministic enumeration of every symmetric split (capped
at 20,000 combinations), at least two configurations, an even number of blocks
with at least four, finite performance entries, one matrix row per disclosed
trial, and PBO <= 0.05.

**Discrepancy in the frozen module:** the frozen
[`research/validation.py`](../../research/validation.py) docstring at lines
249-250 calls `pbo < 0.5` the usual "comfort threshold". The primary source
above says to reject above 0.05. The frozen file is not edited while `trial1`
is pending; the new non-frozen gate uses **0.05** and records the discrepancy
in its policy notes. This is a meaningful tightening, not a cosmetic rename.

### 3.4 MinBTL (Bailey, Borwein, Lopez de Prado & Zhu, 2014)

The "Pseudo-Mathematics" paper defines the Minimum Backtest Length in years
needed to prevent a skill-less strategy from producing a target in-sample
Sharpe ratio after `N` independent trials:

```text
MinBTL ~= (E[max_N] / target_E[max_N])^2
       < 2 * ln(N) / target_E[max_N]^2
```

For target expected max Sharpe 1, the paper states that 5 years of data allow
no more than about **45 independent configurations**; trying more is almost
guaranteed to produce an in-sample Sharpe of 1 without skill. The paper is
explicit that MinBTL is **necessary, not sufficient**: passing it does not
establish skill.

The gate reproduces this check: with target 1.0 and 45 trials, the computed
MinBTL is about 4.998 years (upper bound about 7.61 years), so a 5-year
backtest is just enough only if no more than 45 independent configurations
were tried. Every configuration counts, including failed or abandoned ones.

### 3.5 Multi-signal and data-snooping bias (Novy-Marx, 2015)

The NBER w21329 abstract states that strategies selected by combining multiple
signals suffer severe overfitting because signals are typically signed to
predict positive in-sample returns; "highly significant" backtested
performance is easy to generate from randomly generated signals with no true
power. It further states that combining the best `k` of `n` candidate signals
yields a bias almost as large as selecting the single best of `n^k` candidate
signals.

This is directly relevant to any future attempt to add more voices or
signal-combination rules to the five-voice consensus. A stable-looking
combination is not evidence unless the full family of tried combinations is
counted and the holdout is fresh and pre-registered. The gate uses the
disclosed trial count and CSCV matrix for this purpose; if combinations were
tried interactively, they belong in `n_trials` and must not be omitted.

### 3.6 Costs and turnover (Novy-Marx & Velikov, 2014)

The NBER w20721 abstract states that transaction costs reduce anomaly
profitability and associated statistical significance, increasing concerns
about data snooping. It finds a buy/hold spread to be the single most effective
simple cost-mitigation strategy and reports that most anomalies with one-sided
monthly turnover lower than 50% continue to generate statistically significant
net spreads, while few higher-turnover strategies do.

The gate therefore requires costs to be included, positive round-trip cost,
at least 2x cost stress with a positive stressed mean, positive gross-over-net
drag, and a reported break-even cost multiplier. It also makes benchmark
opportunity cost explicit: net mean and net Sharpe must strictly beat the
benchmark. This does not assume the ETF results transfer to XAUUSD or intraday
trading; they are evidence that cost treatment changes conclusions.

### 3.7 Time-series validation and leakage

scikit-learn's `TimeSeriesSplit` documentation states that standard
cross-validation is inappropriate for time-ordered data because it can train
on future data and test on the past. Its splitter expands the training set and
tests on the following fold, with a `gap` parameter excluding samples at the
end of training. The common-pitfalls chapter explains data leakage, requires
test data never to be used for model choices, and emphasizes reproducible
seeds.

The gate enforces conservative walk-forward **metadata** rules: at least two
folds, expanding training starting at index 0, strictly increasing train end,
purge bars at least the label horizon, gap at least purge plus embargo, test
windows contiguous, and the last test end equal to the number of observations.
This combines the chronological principle with a label-horizon purge/embargo
rule. The gate cannot inspect the candidate's backtest implementation and
therefore cannot prove that no leakage occurred; it can only reject metadata
that is structurally inconsistent with a purged expanding walk-forward.

### 3.8 Random-walk overfitting demonstration

The 2014 "Statistical Overfitting and Backtest Performance" paper reports a
random-walk simulator in which optimized trading rules appear profitable
in-sample but fail out-of-sample. This supports the same policy: a result
obtained after optimization on one price path should be treated as a
selection-biased maximum until validated on an untouched path and corrected
for the number of trials.

## 4. Gate policy mapping

The implementation is documented in
[`validation-gate-2026-12-24.md`](validation-gate-2026-12-24.md) and the
machine-readable policy is
[`docs/validation-gate-policy-2026-12-24.json`](../validation-gate-policy-2026-12-24.json).
All thresholds are fixed in code and cannot be overridden by a candidate
payload.

| Gate | Rule |
|---|---|
| `min_observations` | At least 100 finite net-return observations |
| `protocol` | Pre-registered before holdout opening; fresh holdout; sample not spent; no post-holdout retuning |
| `trial_disclosure` | All trials disclosed; `trial_sharpes` length equals `n_trials`; positive variance if `n_trials > 1`; CSCV rows equal `n_trials` |
| `min_btl` | `backtest_years >= MinBTL(n_trials, target expected max Sharpe 1.0)` |
| `psr` | PSR >= 0.95 against per-observation benchmark 0 |
| `dsr` | DSR >= 0.95 against expected maximum across disclosed trials; positive cross-trial variance required when `n_trials > 1` |
| `min_trl` | Observations >= MinTRL at 95% confidence |
| `bootstrap_ci` | Circular block-bootstrap 95% lower bound for mean net return > 0 (2,000 resamples, seed 42, `block_size` 2..n//4 so at least 4 blocks; i.i.d. and zero-width cases refused) |
| `cost_stress` | Costs included, positive round-trip bps, stress >= 2x, net > 0, gross > net, stressed mean > 0 and not above baseline net |
| `benchmark` | Net mean and per-observation Sharpe strictly beat the benchmark |
| `pbo` | CSCV PBO <= 0.05 with valid finite matrix, at least 2 configs and at least 4 even blocks |
| `walk_forward` | Purged, embargoed, expanding, contiguous walk-forward metadata ending at `n_observations` |

Verdicts are `PASS`, `REJECT`, `INCOMPLETE` and `SEALED`. Every result carries
`paper_only: true`, `live_enabled: false`, `auto_promotion: false`,
`live_effect: "none"` and `action: "none"`. `trial1` is always refused as
`SEALED` without evaluating numbers. A payload missing required fields fails
closed as `INCOMPLETE`, not as a pass.

**Limit of self-attested payloads:** the gate validates the evidence document,
not the truth of the underlying price data. A candidate could still claim a
false pre-registration date or omit a trial. Audit of the actual scripts, data
provenance and git history remains mandatory before any future holdout is
opened. The gate is a hard-to-satisfy checklist, not a substitute for
reproducible research.

## 5. Numbered validation rules for future work

1. **Pre-register before opening the holdout.** Record the exact rule, data
   source, date range, costs, gates, git commit and UTC timestamp. The gate
   requires `preregistration_utc < holdout_opened_utc`, `fresh_holdout: true`,
   `sample_spent: false` and `retuned_after_holdout: false`.
2. **One fresh holdout per hypothesis.** Once opened, the sample is spent.
   Rejected labs (`tsmom-d1`, `xsmom-etf`, `lowvol-sector`, `xsmom-trend`) must
   not be re-tuned. A new idea needs a new pre-registration and a genuinely
   untouched sample.
3. **Disclose the whole trial family.** Count every variant, parameter change,
   feature combination and abandoned attempt. Do not report only the winning
   configuration. CSCV matrix rows must equal `n_trials`.
4. **Report PSR, DSR, MinTRL and MinBTL together.** A Sharpe ratio alone is
   insufficient. Include skew, kurtosis, number of observations, trial count,
   trial-Sharpe variance, backtest years and MinTRL/MinBTL.
5. **Use CSCV PBO <= 0.05, not a 0.5 comfort threshold, with at least 4 even
   blocks.** The frozen module's 0.5 docstring is not the primary-source
   rejection threshold; the new gate uses 0.05 and refuses 2-block matrices.
6. **Treat MinBTL as necessary, not sufficient.** Five years only support
   about 45 independent configurations at target expected max Sharpe 1. More
   search means more data is required.
7. **Charge realistic costs and stress them >= 2x.** Require positive net,
   gross > net, positive stressed mean and report break-even cost multiplier.
   Include spread, commission, swap/financing and slippage assumptions.
8. **Beat the benchmark on mean and Sharpe.** A strategy that trails a passive
   alternative after costs is not an improvement, even if its raw return is
   positive.
9. **Run at least 2,000 circular block-bootstrap resamples with a fixed seed
   and require the 95% lower bound for mean net return > 0.** Use
   `2 <= block_size <= n_observations // 4` so at least four circular blocks
   are resampled; block size 1 (i.i.d.) and block size >= n (zero-width
   interval) are refused. Report the block size and never change seed or
   confidence in the payload.
10. **Validate walk-forward metadata before looking at performance.** Enforce
    expanding windows, purge >= label horizon, embargo gap >= purge + embargo,
    contiguous test windows and full-sample coverage.
11. **Never inspect or evaluate `trial1` outside its registered evaluator
    before 2027-01-27 23:59:00 UTC.** The gate refuses `trial1` and anything
    marked sealed.
12. **No live or funded promotion from a gate PASS.** A PASS means eligible
    for manual paper/forward review only. Live stays disabled, funded size
    stays `0.00`, `config.json` stays untouched and no auto-promotion exists.
13. **Keep audit evidence:** save the candidate payload, gate output, policy
    version, commit hash and command used. A synthetic test PASS is not a
    strategy result and must not be counted as one.
14. **Verify provenance outside the gate:** check git history, data hashes,
    code digest, no-leakage tests and pre-registration commits before trusting
    any payload.

## 6. Evidence state (unchanged)

| Item | State |
|---|---|
| Validated positive edge | **None** |
| Official pre-registered trials passed / failed / pending | **0 / 5 / 1** |
| Separate pre-registered labs passed / rejected | **0 / 4** |
| Pending trial | `trial1`, sealed until **2027-01-27 23:59:00 UTC** |
| New gate candidates evaluated / passed | **0 / 0** (synthetic tests are not strategies) |
| Live state | Paper only; live disabled; funded size `0.00`; live start refused |

The four rejected labs are spent samples. Their rejection is a valid research
result: it prevents false promotion and preserves the integrity of the sealed
official trial.

## 7. Limitations

- The web search endpoint was unavailable, so this is a targeted primary-source
  review rather than an exhaustive literature survey.
- The Bailey et al. papers are author-hosted preprints; publication details
  and any later revisions were not independently re-verified against publisher
  copies.
- The NBER working papers' full PDFs were not fetched; the verified statements
  are from their official NBER landing-page abstracts.
- The gate validates a candidate's declared evidence, not the candidate's
  actual code or data. Provenance, leakage testing and code audit remain
  separate manual requirements.
- Passing the gate would not prove future profitability, and no candidate has
  passed it in this increment.

Paper only. No validated edge. No live switch.
