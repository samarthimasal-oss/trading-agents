# Native EA soak test — 2026-12-15

Long-window Strategy Tester run of the native `TradingAgentsEA` after the
December code changes. The purpose is execution and state coverage, **not** an
edge claim. The EA ran standalone in tester mode (no Python, no sockets, no
orders).

## Result

**Soak: pass.** 125 trades over 60.2 days, no runtime errors, no structural
trade defects, and every report total reconciles. **Edge: no claim.** The
+1.97R result has a t-statistic of 0.21, so it is indistinguishable from zero.
Funded/live stays blocked at 0.00 lots.

| Metric | Value |
|---|---:|
| Window | 2026-10-01 → 2026-12-01 |
| Model | Every tick (generated from M1 history) |
| Ticks / bars | 15,809,485 / 3,793 |
| Trades | 125 (54 wins, 71 losses) |
| Win rate | 43.20% |
| Net R | **+1.9728R** |
| Gross profit / loss | +44.9447R / -42.9719R |
| Profit factor | 1.0459 |
| Expectancy | +0.0158R |
| Sharpe per trade / t-stat | 0.0188 / 0.2105 |
| Max drawdown | 7.8374R / 3.8859% |
| Final equity | 100,866.22 USD (+866.22, +0.87%) |
| Swap / commission | -35.21 / 0.00 |
| Spread cost estimate | 688.12 |
| Average spread | 17.39 points |
| Average holding time | 11.66 bars |
| Trades per year | 758.34 |

### Breakdown

| Dimension | Trades | Net R | Profit factor | Win rate |
|---|---:|---:|---:|---:|
| trend | 60 | -1.5085 | 0.94 | 43.33% |
| momentum | 22 | +4.0797 | 1.82 | 45.45% |
| smc | 41 | -1.0044 | 0.92 | 41.46% |
| mean_reversion | 1 | +1.4059 | — | 100.00% |
| breakout | 1 | -1.0000 | 0.00 | 0.00% |
| london | 47 | -1.5221 | 0.92 | 36.17% |
| overlap | 51 | +4.4229 | 1.26 | 47.06% |
| newyork | 27 | -0.9281 | 0.88 | 48.15% |
| 2026-10 | 70 | +1.5153 | 1.07 | 44.29% |
| 2026-11 | 55 | +0.4575 | 1.02 | 41.82% |

The result is driven by momentum in the overlap session. Trend, SMC and the
London/New York sessions remain negative, which matches the earlier phase-3
runs. One `mean_reversion` and one `breakout` trade are too few to interpret.

## Integrity checks

| Check | Result |
|---|---|
| EA compile | 0 errors, 0 warnings |
| Summary count vs trade rows | 125 = 125 |
| Unique tickets | 125 / 125, no duplicates |
| Ordering | `opened_at` strictly chronological |
| Structural levels | Every long has stop < entry < target; every short the reverse |
| Volumes | 0.03–1.00 lots, none zero or negative |
| Net money reconciliation | Sum of trade `net` = 866.22 = final − initial |
| R reconciliation | Sum of trade `realized_r` = 1.9727 vs summary 1.9728 |
| Runtime log | No error, failed, zero-divide, array-out-of-range or invalid-stop lines |
| EA lifecycle | Clean init and `TA deinit: reason=1 trades=125 netR=1.97` |
| Trade management | Partial at 1R, breakeven move, structure exits and time stops all observed |

Exit reasons: `structure` 47, `target` 19, `manual` 18, `momentum` 16,
`stop` 15, `time` 10. One trade closed on its entry bar and the worst trade
lost 1.45R (gap/slippage through the stop), both normal for this tester model.

## Limitations

- The tester generated ticks from the available M1 history. This is not a
  real-tick archive and fills are idealized; it is a code-path soak, not a
  precise execution simulation.
- Commission was zero on the demo account. Swap is included.
- One symbol, one broker and one two-month window.
- The native tester signals mirror the Python strategies but do not call the
  live runner, governor or AI veto. This run says nothing about those paths.
- **No broker-side live execution audit.** No demo order has been placed, so
  there are no real fills, slippage or commission data to audit. That item
  remains open and still needs an explicit operator decision.
- Results are not directly comparable to the August–October archive because
  the window and tester model differ.

## Artifacts

`docs/reports/phase3_ea_2026-10-01_2026-12-01_every_tick/`:

- `tester_summary.json` — full metrics and breakdowns;
- `tester_summary.csv` — same summary in CSV;
- `tester_trades.csv` — 125 closed trades with levels, R, MFE/MAE and exits.

Tester log: terminal data folder `Tester\logs\20261215.log` (local, not
committed). Tester HTML report: `TradingAgentsEA_soak_report.htm` in the
terminal data folder.

## Reproduce

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_ea.ps1 -Compile

# state\tester_soak.ini (UTF-16LE)
# [Tester]
# Expert=TradingAgents\TradingAgentsEA.ex5
# ExpertParameters=TradingAgentsEA.set
# Symbol=XAUUSD
# Period=M15
# Optimization=0
# Model=0
# FromDate=2026.10.01
# ToDate=2026.12.01
# Deposit=100000
# Currency=USD
# Leverage=100
# ExecutionMode=0
# Visual=0
# Report=TradingAgentsEA_soak_report
# ReplaceReport=1
# ShutdownTerminal=1

& "C:\Program Files\MetaTrader 5\terminal64.exe" /config:"$PWD\state\tester_soak.ini"
```

The terminal must not be running when the CLI test starts. The EA writes its
reports to `%APPDATA%\MetaQuotes\Terminal\Common\Files\TradingAgents\`.
