# Signal information: the entries are not informative

**Date:** 2026-12-10
**Verdict:** **NO INFORMATION — no change to the live strategy**
**Family:** `signal_information`
**Trials:** `dc0c1708` (M15 forward), `b661d199` (H1 forward) — both `fail`

## Question

Do the live quant entries carry directional information at all, independent of
the stop/target/partial/trailing policy?

A system can lose because its exits waste a real signal, or because there was
never a signal. PnL alone cannot separate the two. This test removes the exit
policy:

1. **Touch race** — after an entry, which comes first, +1R or -1R? With no
   information this is a coin flip (50%). This is the best a symmetric bracket
   could do, so it is an upper bound on exit tuning.
2. **Skill / drift** — regress the signed forward move on the trade side. The
   intercept is per-trade skill; the slope is market drift the signal happens
   to hold. A signal that only "works" because the market fell has no skill.
3. **Gross / net** — split the loss into signal and cost.

The primary horizon was pre-registered at **16 bars**, barrier **1R**, maximum
touch window **64 bars**, bootstrap **2,000** resamples, block **10**, seed
**42**, alpha **0.05**. Horizons 4/8/32/64 are descriptive only.

## Windows

| Run | TF | Window | Events |
|---|---|---|---:|
| Train/validation | M15 | 2026-06-23 03:15 → 2026-10-26 19:15 | 5,246 |
| Forward | M15 | 2026-10-26 19:45 → 2026-12-09 05:45 | 2,011 |
| Train/validation | H1 | 2025-12-10 01:00 → 2026-10-26 19:00 | 3,165 |
| Forward | H1 | 2026-10-26 20:00 → 2026-12-09 05:00 | 498 |

The forward windows were already consumed by the 2026-12-09 forward test.
These runs are diagnostic, not a fresh out-of-sample claim.

## Results

| Run | Touch +1R first | 95% CI | Skill @16 | 95% CI | Gross R | Net R | Cost R |
|---|---:|---|---:|---|---:|---:|---:|
| M15 train | **45.12%** | [43.33, 46.83] | -0.012 | [-0.150, +0.134] | -0.160 | -0.225 | 0.065 |
| M15 forward | **48.20%** | [45.63, 50.82] | +0.075 | [-0.136, +0.291] | -0.128 | -0.191 | 0.063 |
| H1 train | 48.39% | [46.11, 50.63] | +0.070 | [-0.102, +0.236] | -0.076 | -0.104 | 0.029 |
| H1 forward | 50.20% | [43.52, 56.48] | +0.173 | [-0.167, +0.492] | -0.078 | -0.107 | 0.029 |

*Touch* is the share of entries that reach +1R before -1R. *Skill* is the
per-trade intercept of the signed forward move at 16 bars, in R.

Every pre-registered gate failed:

- **Touch race:** the M15 lower bounds are clearly below 50%. H1 is
  indistinguishable from a coin flip. No window has a lower bound above 50%.
- **Side skill:** every primary-horizon interval includes zero. The positive
  point estimates at H1 (+0.17R) are too uncertain to act on and do not
  survive the M15 evidence.
- **No agent rescues it:** trend, breakout, momentum and pullback all have
  touch rates at or below 50%, and no agent's skill interval clears zero.

## What this means

1. **The entries are the problem, not the exits.** A signal that loses the +1R
   race cannot be made funded-safe by stops, targets, partials, trailing,
   filters or position sizing.
2. **Costs are secondary.** Gross expectancy is already negative before the
   0.03-0.07R cost. Better execution cannot fix it.
3. **Funded size stays 0.00.** At 0.25% risk the forward M15 net of -0.191R
   per trade would still lose roughly 2.2% per day at the observed trade rate,
   breaching the 2% daily limit. A 5% drawdown is reached in about two weeks.
4. **The next candidate must change the signal.** More tuning of the current
   consensus family is not supported by this evidence.

## Reproduce

```powershell
python -m research.signal_information --timeframe M15 --tag fwd `
  --since "2026-10-26 19:30" --until "2026-12-09 05:45" `
  --out state/signal_information_m15_fwd.json

python -m research.signal_information --timeframe H1 --tag h1 `
  --since "2026-10-26 19:00" --until "2026-12-09 05:00" `
  --out state/signal_information_h1_fwd.json
```

Reports are written under `state/` (not committed). The two forward runs are
registered in `research/trials/trials.jsonl`.

## Files

- `research/signal_information.py` — the test
- `tests/test_signal_information.py` — unit tests
- `state/signal_information_m15_tv.json`, `..._m15_fwd.json`,
  `..._h1_tv.json`, `..._h1_fwd.json` — full reports
