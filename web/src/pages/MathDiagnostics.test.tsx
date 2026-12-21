import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MathDiagnosticsPage } from "./MathDiagnostics";
import { jsonResponse, renderWithProviders } from "../test/helpers";

const DATASETS = [
  {
    key: "xauusd_m15_dev",
    label: "XAUUSD M15 - dev tuning window (spent)",
    symbol: "XAUUSD",
    timeframe: "M15",
    window: "dev",
    source: "state/bt_XAUUSD.csv",
    available: true,
    spent_cache: true,
    trial_data: false,
  },
  {
    key: "xauusd_h1_year",
    label: "XAUUSD H1 - one-year H1 window (spent, overlaps dev)",
    symbol: "XAUUSD",
    timeframe: "H1",
    window: "h1_year",
    source: "state/bt_XAUUSD_H1_h1.csv",
    available: true,
    spent_cache: true,
    trial_data: false,
  },
];

function payload(overrides: Record<string, unknown> = {}) {
  return {
    available: true,
    dataset: "xauusd_m15_dev",
    label: "XAUUSD M15 - dev tuning window (spent)",
    symbol: "XAUUSD",
    timeframe: "M15",
    window: "dev",
    source: "state/bt_XAUUSD.csv",
    spent_cache: true,
    trial_data: false,
    note:
      "Descriptive statistics on an allow-listed spent research cache. They are not evidence of a tradable edge.",
    default_dataset: "xauusd_m15_dev",
    datasets: DATASETS,
    as_of_utc: "2026-12-20 12:00:00",
    observations: 7980,
    returns: 7979,
    period: ["2026-06-22 00:15:00", "2026-10-26 19:15:00"],
    last_close: 4011.76,
    structure: {
      code: "random_walk",
      label: "NEAR RANDOM WALK",
      detail:
        "Hurst H=0.495 (0.5 is a random walk); VR(2)=0.978; lag-1 autocorrelation -0.022. Descriptive only.",
    },
    metrics: {
      drift_per_bar_pct: 0.0012,
      volatility_per_bar_pct: 0.1449,
      parkinson_volatility_pct: 0.1488,
      garman_klass_volatility_pct: 0.148863,
      rogers_satchell_volatility_pct: 0.152006,
      skew: 0.1783,
      excess_kurtosis: 13.284,
      jarque_bera: { statistic: 58709.084088, df: 2, p_value: 0 },
      autocorrelation: { lag1: -0.0224, lag2: -0.0026, lag3: -0.0239 },
      autocorrelation_ci95: 0.0219,
      ljung_box: { statistic: 14.543, df: 10, p_value: 0.1496 },
      variance_ratio: [
        {
          q: 2,
          ratio: 0.9776,
          z: -2.004,
          p_value: 0.045,
          z_homoskedastic: -2.004,
          p_value_homoskedastic: 0.045,
          z_robust: -1.317,
          p_value_robust: 0.188,
          se_robust: 0.017,
        },
        { q: 4, ratio: 0.9495, z: -2.412, p_value: 0.0159, z_robust: -1.654, p_value_robust: 0.0982 },
        { q: 8, ratio: 0.9345, z: -1.979, p_value: 0.0478 },
        { q: 16, ratio: 0.933, z: -1.36, p_value: 0.1737 },
      ],
      hurst: { value: 0.4945, r_squared: 0.9996, method: "aggregated_variance" },
      hurst_dfa: {
        value: 0.4834,
        r_squared: 0.9986,
        method: "dfa_order1",
        scales: [8, 16, 32, 64, 128, 256],
      },
      ou: { phi: 0.999449, half_life_bars: 1258.1, r_squared: 0.9987, speed: 0.000551 },
      efficiency_ratio: 0.23,
      permutation_entropy: 0.9998,
      bootstrap: {
        method: "circular_block",
        resamples: 200,
        block_length: 40,
        seed: 20261220,
        ci95: {
          autocorrelation_lag1: [-0.054, 0.01],
          variance_ratio_q2: [0.946, 1.01],
          variance_ratio_q4: [0.8935, 1.0153],
        },
      },
      split_half: {
        first: {
          returns: 3989,
          hurst: 0.4949,
          variance_ratio_q2: 0.9842,
          autocorrelation_lag1: -0.0158,
        },
        second: {
          returns: 3990,
          hurst: 0.4625,
          variance_ratio_q2: 0.9687,
          autocorrelation_lag1: -0.0315,
        },
        same_side_of_null: {
          hurst: true,
          variance_ratio_q2: true,
          autocorrelation_lag1: true,
        },
      },
      volatility_dynamics: {
        arch_lm: [
          {
            lags: 5,
            observations: 7974,
            r_squared: 0.013186,
            statistic: 105.14749,
            p_value: 0,
          },
          {
            lags: 10,
            observations: 7969,
            r_squared: 0.01427,
            statistic: 113.721182,
            p_value: 0,
          },
        ],
        squared_autocorrelation: { lag1: 0.086214, lag2: 0.049073 },
        squared_ljung_box: { statistic: 147.033353, df: 10, p_value: 0 },
        leverage: {
          return_next_squared_correlation: 0.019741,
          down_vs_up_next_abs_ratio: 0.960506,
          down_observations: 4004,
          up_observations: 3966,
        },
      },
      tail_risk: {
        var_95_pct: 0.211681,
        expected_shortfall_95_pct: 0.320462,
        var_99_pct: 0.377932,
        expected_shortfall_99_pct: 0.544233,
        worst_bar_pct: -1.74127,
        best_bar_pct: 1.643473,
        downside_semideviation_pct: 0.101313,
      },
      volatility_scaling: {
        ewma_decay: 0.94,
        warmup_observations: 30,
        observations: 7949,
        latest_ewma_volatility_pct: 0.098558,
        skew: -0.018605,
        excess_kurtosis: 30.775286,
        jarque_bera: { statistic: 313693.905718, df: 2, p_value: 0 },
        autocorrelation_lag1: -0.019449,
        variance_ratio_q2: 0.980662,
        variance_ratio_q2_p_robust: 0.128366,
        squared_autocorrelation_lag1: 0.008714,
        squared_ljung_box_p: 0.989869,
        arch_lm: [
          {
            lags: 5,
            observations: 7944,
            r_squared: 0.000111,
            statistic: 0.878057,
            p_value: 0.97179,
          },
          {
            lags: 10,
            observations: 7939,
            r_squared: 0.000314,
            statistic: 2.491845,
            p_value: 0.990994,
          },
        ],
      },
      extreme_tail_risk: {
        tail_fraction: 0.1,
        evt_probability: 0.01,
        observations: 7979,
        loss_observations: 4004,
        loss_exceedances: 400,
        loss_threshold_pct: 0.211659,
        loss_hill_tail_index: 2.897986,
        evt_var_99_pct: 0.369167,
        evt_expected_shortfall_99_pct: 0.563672,
        gain_observations: 3967,
        gain_exceedances: 396,
        gain_threshold_pct: 0.213414,
        gain_hill_tail_index: 2.616188,
      },
    },
    ...overrides,
  };
}

describe("MathDiagnosticsPage", () => {
  it("shows spent-cache mathematical diagnostics without claiming an edge", async () => {
    const mock = vi.fn(async (_input: RequestInfo | URL) => jsonResponse(payload()));
    vi.stubGlobal("fetch", mock);

    renderWithProviders(<MathDiagnosticsPage />);

    expect(await screen.findByRole("heading", { name: "Sample structure" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Mathematical diagnostics" })).toBeInTheDocument();
    expect(screen.getAllByText("NEAR RANDOM WALK").length).toBeGreaterThan(0);
    expect(screen.getByText("state/bt_XAUUSD.csv")).toBeInTheDocument();
    expect(screen.getByText("Hurst (aggregated variance)")).toBeInTheDocument();
    expect(screen.getAllByText("0.495").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("-0.022")).toBeInTheDocument();
    expect(screen.getByText("Variance-ratio ladder")).toBeInTheDocument();
    expect(screen.getByText("Ornstein-Uhlenbeck calibration")).toBeInTheDocument();
    expect(screen.getAllByText("1,258.1").length).toBeGreaterThan(0);
    expect(screen.getByText("Hurst DFA cross-check")).toBeInTheDocument();
    expect(screen.getByText("0.483")).toBeInTheDocument();
    expect(screen.getByText("p (robust)")).toBeInTheDocument();
    expect(screen.getByText("0.1880")).toBeInTheDocument();
    expect(screen.getByText("Robustness checks")).toBeInTheDocument();
    expect(screen.getByText("Circular block bootstrap")).toBeInTheDocument();
    expect(screen.getByText("Split-half stability")).toBeInTheDocument();
    expect(screen.getAllByText("Includes null")).toHaveLength(3);
    expect(screen.getByText("Hurst vs 0.5: same side")).toBeInTheDocument();
    expect(screen.getByText("VR(2) vs 1: same side")).toBeInTheDocument();
    expect(screen.getByText("AC(1) vs 0: same side")).toBeInTheDocument();
    expect(screen.getByText("Volatility dynamics and tails")).toBeInTheDocument();
    expect(screen.getByText("Tail risk and normality")).toBeInTheDocument();
    expect(screen.getByText("EWMA volatility scaling")).toBeInTheDocument();
    expect(screen.getByText("Extreme-value tails")).toBeInTheDocument();
    expect(screen.getByText("EWMA decay (lambda)")).toBeInTheDocument();
    expect(screen.getByText("Standardized observations")).toBeInTheDocument();
    expect(screen.getByText("7,949")).toBeInTheDocument();
    expect(screen.getByText("Latest EWMA vol / bar")).toBeInTheDocument();
    expect(screen.getByText("0.099%")).toBeInTheDocument();
    expect(screen.getByText("ARCH-LM Q(5) scaled")).toBeInTheDocument();
    expect(screen.getByText("0.88")).toBeInTheDocument();
    expect(screen.getByText("Squared-return AC(1) scaled")).toBeInTheDocument();
    expect(screen.getByText("+0.0087")).toBeInTheDocument();
    expect(screen.getByText("Standardized excess kurtosis")).toBeInTheDocument();
    expect(screen.getByText("30.78")).toBeInTheDocument();
    expect(screen.getByText("Loss Hill tail index")).toBeInTheDocument();
    expect(screen.getByText("2.898")).toBeInTheDocument();
    expect(screen.getByText("Gain Hill tail index")).toBeInTheDocument();
    expect(screen.getByText("EVT VaR 99% (Pareto)")).toBeInTheDocument();
    expect(screen.getByText("0.369%")).toBeInTheDocument();
    expect(screen.getByText("EVT ES 99% (Pareto)")).toBeInTheDocument();
    expect(screen.getByText("0.564%")).toBeInTheDocument();
    expect(screen.getByText("400 / 4,004")).toBeInTheDocument();
    expect(screen.getByText("Garman-Klass range vol")).toBeInTheDocument();
    expect(screen.getByText("Rogers-Satchell range vol")).toBeInTheDocument();
    expect(screen.getByText("ARCH-LM Q(5)")).toBeInTheDocument();
    expect(screen.getByText("105.15")).toBeInTheDocument();
    expect(screen.getByText("Squared-return AC(1)")).toBeInTheDocument();
    expect(screen.getAllByText("+0.0862").length).toBeGreaterThan(0);
    expect(screen.getByText("Jarque-Bera p")).toBeInTheDocument();
    expect(screen.getByText("Historical VaR 95% (1 bar)")).toBeInTheDocument();
    expect(screen.getByText("Expected shortfall 95%")).toBeInTheDocument();
    expect(screen.getAllByText("0.212%")).toHaveLength(2);
    expect(screen.getByText("-1.741%")).toBeInTheDocument();
    expect(screen.getByText("Downside deviation (below 0)")).toBeInTheDocument();
    expect(screen.getAllByText("<0.0001").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("How to read this")).toBeInTheDocument();
    expect(screen.getByText(/not evidence of a tradable edge/i)).toBeInTheDocument();
    expect(screen.getByText(/live\/funded trading remains disabled/i)).toBeInTheDocument();
    expect(mock.mock.calls.some((call) => String(call[0]).includes("/math/diagnostics?dataset=xauusd_m15_dev"))).toBe(true);
  });

  it("requests the selected allow-listed spent dataset", async () => {
    const user = userEvent.setup();
    const mock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("xauusd_h1_year")) {
        return jsonResponse(
          payload({
            dataset: "xauusd_h1_year",
            source: "state/bt_XAUUSD_H1_h1.csv",
            observations: 5820,
          }),
        );
      }
      return jsonResponse(payload());
    });
    vi.stubGlobal("fetch", mock);

    renderWithProviders(<MathDiagnosticsPage />);
    await screen.findByRole("heading", { name: "Sample structure" });

    await user.selectOptions(screen.getByLabelText("Math dataset"), "xauusd_h1_year");

    expect(await screen.findByText("state/bt_XAUUSD_H1_h1.csv")).toBeInTheDocument();
    expect(mock.mock.calls.some((call) => String(call[0]).includes("dataset=xauusd_h1_year"))).toBe(true);
  });

  it("reports an unreadable spent cache without inventing metrics", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          payload({
            available: false,
            reason: "state/bt_XAUUSD.csv does not exist",
            observations: undefined,
            metrics: undefined,
            structure: undefined,
          }),
        ),
      ),
    );

    renderWithProviders(<MathDiagnosticsPage />);

    expect(await screen.findByText("This spent cache is not readable")).toBeInTheDocument();
    expect(screen.getByText("state/bt_XAUUSD.csv does not exist")).toBeInTheDocument();
    expect(screen.queryByText("Sample structure")).not.toBeInTheDocument();
    expect(screen.queryByText("Variance-ratio ladder")).not.toBeInTheDocument();
    expect(screen.queryByText("Robustness checks")).not.toBeInTheDocument();
    expect(screen.queryByText("Volatility dynamics and tails")).not.toBeInTheDocument();
    expect(screen.queryByText("Tail risk and normality")).not.toBeInTheDocument();
    expect(screen.queryByText("EWMA volatility scaling")).not.toBeInTheDocument();
    expect(screen.queryByText("Extreme-value tails")).not.toBeInTheDocument();
  });
});
