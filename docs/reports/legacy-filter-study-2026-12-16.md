# Legacy consensus filter and management study (XAUUSD, 2026-12-16)

**Verdict: no filter or management change is promoted.** The legacy quant
consensus path has no demonstrated per-trade edge in any window tested, and
removing or relaxing filters does not create one. `config.json` is unchanged.
One candidate (London-session entries + a 4-ATR target) is directionally
better on risk-adjusted metrics but not statistically distinguishable from the
baseline; it is isolated in a local paper profile and registered for a fresh
forward test in
[`legacy-london-tp4-forward-trial-2026-12-16.md`](legacy-london-tp4-forward-trial-2026-12-16.md).

## Question

The live funnel showed most rejections came from the 2-position portfolio cap,
the one-position-per-symbol rule, and weak consensus scores. The working
hypothesis was that the legacy path was over-filtered and could "trade more
like a pro" by relaxing gates. This study measured each gate's cost/benefit
before touching the live configuration.

## Data and method

Cached-vote causal replay via `research/backtest.py` (next-bar fills, bid/ask
spread, gap-through-stop fills, SL before TP, round-turn commission, adverse
slippage, the live partial/breakeven/trailing rules). The study baseline is
pinned inside the scripts so later config changes cannot silently alter it:

| Parameter | Baseline value |
|---|---|
| consensus threshold | 0.30 |
| SL / TP | 1.5 / 3.0 ATR |
| dead-market ATR ratio | 0.62 |
| partial close | 50% at 1R, forces breakeven |
| breakeven / trailing | 1.0 ATR / 1.0 ATR, step 0.25 ATR |
| trading hours (UTC) | 00–24 |
| same-symbol cooldown | 300 s |
| costs | 20-point spread floor, $7/lot round turn, 2-point slippage |

Windows (XAUUSD):

| Window | Bars | Period | Notes |
|---|---:|---|---|
| `dev` | 7,980 M15 | 2026-06-22 → 2026-10-26 | tuning window |
| `later` | 2,753 M15 | 2026-10-27 → 2026-12-09 | **already spent** by the 2026-12-09 forward trial; used only as a sensitivity check |
| `h1_year` | 5,820 H1 | 2025-12-03 → 2026-12-09 | longer-horizon robustness check; overlaps `dev` in wall-clock time |

Costs are optimistic: the 2026-12-04 real-tick audit found the recorded
XAUUSD bar spread understated the tick median by ~27 points (10 vs 37) and
every tick scenario was more negative than the recorded-spread replay.

## Results

### 1. Raising the consensus threshold does not help

One control at a time; net expectancy in R with trade count in brackets.

| Variant | dev | later | h1_year |
|---|---|---|---|
| baseline (0.30) | −0.011 (1,291) | −0.003 (454) | +0.021 (929) |
| threshold 0.25 | −0.023 (1,322) | −0.010 (463) | +0.018 (947) |
| threshold 0.40 | −0.020 (1,232) | −0.010 (429) | +0.027 (887) |
| threshold 0.50 | −0.025 (1,169) | −0.008 (413) | +0.035 (839) |

Consensus strength is not monotonic in outcomes: in the baseline `dev`
trades, the 0.30–0.40 bucket averaged −0.093R (n=130), 0.50–0.70 averaged
+0.040R (n=304), and the most confident 0.70–1.00 bucket averaged −0.018R
(n=722, the largest and most negative group). Lowering the threshold to get
more trades made results worse in every window.

### 2. Session window: only London + overlap is consistently positive

| Variant | dev R (n) | later R (n) | h1_year R (n) |
|---|---|---|---|
| baseline | −0.011 (1,291) | −0.003 (454) | +0.021 (929) |
| exclude New York (16–21 UTC) | +0.007 (1,178) | +0.001 (398) | +0.019 (868) |
| London + overlap only (07–16 UTC) | +0.014 (655) | +0.060 (210) | +0.025 (525) |

The New York exclusion was the headline loss in the earlier funnel
attribution, but it barely survives the later window. London + overlap cuts
trade count roughly in half and has a higher per-trade R in all three windows.
It is the only session rule in the sweep with a consistent sign. A cross-symbol
check (`scripts/session_cross_symbol.py`) also improved per-trade R on
EURUSD/GBPUSD/USDJPY, but all four symbols remain negative on the legacies
there; this is a loss-reduction observation, not an edge.

### 3. Pacing and cooldowns are parameter noise

| Cooldown | dev R | later R | h1_year R |
|---|---|---|---|
| 1 h | −0.014 | −0.013 | +0.021 |
| 2 h | −0.027 | +0.009 | +0.025 |
| 3 h | +0.002 | −0.063 | +0.018 |
| 4 h | **+0.066** | −0.004 | +0.022 |
| 6 h | −0.029 | **+0.089** | +0.018 |
| 8 h | −0.025 | −0.063 | +0.033 |
| 12 h | −0.067 | +0.089 | −0.020 |

The 4-hour cooldown looked excellent on `dev` and stayed stable when the
replay start bar was shifted by 0–40 bars (+0.063 to +0.068R), but it
disappeared on the later window while 6 h became the best value there. That
is a selection artifact, not a rule, so no cooldown change is proposed.
Daily trade caps (`max_trades_per_day` 2/3/4/6) did not improve any window
that mattered, and loss-only cooldowns were tested but not adopted.

### 4. Exit management: no single change is robust

`tp4` (4-ATR target) was mildly positive on `later` and `h1_year` and
neutral on `dev`; `tp6`, `sl2_tp4`, partial-close changes, time stops and
trailing changes all flipped sign or worsened at least one window. Removing
the forced `opposite` close was neutral on `dev`/`later` and better on
`h1_year` but did not survive combination with the session rule. Details are
in `state/filter_study.json` (local artifact) and reproducible with
`scripts/filter_study.py`.

### 5. Candidate: London + overlap with a 4-ATR target

`trading_hours_utc = [7, 16]` (London 07–12 + overlap 12–16 UTC) and
`atr_tp_mult = 4.0`, everything else unchanged. This was the only tested
combination that improved risk-adjusted return in all three windows.

| Window | Variant | Trades | Win % | Net PnL | PF | Expectancy R | Max DD |
|---|---|---:|---:|---:|---:|---:|---:|
| dev | baseline | 1,291 | 36.7 | −$16,107 | 0.96 | −0.011 | $34,664 |
| dev | candidate | 628 | 36.9 | +$7,387 | 1.04 | +0.025 | $20,724 |
| later | baseline | 454 | 37.0 | +$3,475 | 1.02 | −0.003 | $12,364 |
| later | candidate | 199 | 38.7 | +$13,597 | 1.19 | +0.069 | $8,327 |
| h1_year | baseline | 929 | 36.8 | +$25,242 | 1.02 | +0.021 | $90,589 |
| h1_year | candidate | 506 | 38.5 | +$28,922 | 1.07 | +0.040 | $32,159 |

Bootstrap difference in mean R (5,000 resamples):

| Window | ΔR | t | 95% CI |
|---|---:|---:|---|
| dev | +0.036 | 0.78 | [−0.054, +0.127] |
| later | +0.071 | 0.84 | [−0.092, +0.241] |
| h1_year | +0.019 | 0.36 | [−0.081, +0.127] |

Every interval crosses zero. Drawdowns are materially lower, and the later
window is positive in each of its three calendar months, but this candidate
was selected from a multi-comparison grid, the later window is spent, and the
spreads used are optimistic. It is **not** evidence of an edge and cannot be
promoted.

## Decision

- `config.json` is unchanged.
- Research-only replay options (`session_allow`, `max_trades_per_day`,
  `loss_cooldown_seconds`, `opposite_close`) were added with tests; defaults
  preserve live behaviour.
- The study scripts and reports are committed for reproduction. A local,
  untracked `config.paper-candidate.json` (diff: `atr_tp_mult` 3.0 → 4.0,
  `trading_hours_utc` [0, 24] → [7, 16]) can be run through the dry-run
  runner with the new validated `--config` option, without touching the
  live baseline config.
- The candidate is registered for a fresh forward-bar evaluation starting
  2026-12-17; see the trial document. No engine is promoted, funded/live
  remains blocked, and the AI veto stays reject-only.

## Reproduce

```powershell
python scripts/filter_study.py           # 3-window one-control-at-a-time sweep
python scripts/cooldown_robustness.py    # phase and monthly stability
python scripts/session_cross_symbol.py   # four-symbol session check
python scripts/candidate_check.py        # candidate vs baseline + bootstrap CIs
python -m pytest tests/test_research_backtest.py -q
```

## Limitations

- One symbol (XAUUSD) on cached bar data; the multi-symbol replay is
  directional only because the legacy path is deeply negative on FX.
- The backtest allows one position at a time, so the live 2-position cap and
  the 4-symbol portfolio interaction are not modelled here.
- Recorded spreads are lower than the real-tick median; all numbers are
  therefore optimistic, and the tick audit remains the stricter cost check.
- `later` was already consumed by the earlier forward test, and `h1_year`
  overlaps `dev`; none of the windows is untouched out-of-sample data.
