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
      skew: 0.1783,
      excess_kurtosis: 13.284,
      autocorrelation: { lag1: -0.0224, lag2: -0.0026, lag3: -0.0239 },
      autocorrelation_ci95: 0.0219,
      ljung_box: { statistic: 14.543, df: 10, p_value: 0.1496 },
      variance_ratio: [
        { q: 2, ratio: 0.9776, z: -2.004, p_value: 0.045 },
        { q: 4, ratio: 0.9495, z: -2.412, p_value: 0.0159 },
        { q: 8, ratio: 0.9345, z: -1.979, p_value: 0.0478 },
        { q: 16, ratio: 0.933, z: -1.36, p_value: 0.1737 },
      ],
      hurst: { value: 0.4945, r_squared: 0.9996, method: "aggregated_variance" },
      ou: { phi: 0.999449, half_life_bars: 1258.1, r_squared: 0.9987, speed: 0.000551 },
      efficiency_ratio: 0.23,
      permutation_entropy: 0.9998,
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
    expect(screen.getByText("Hurst exponent")).toBeInTheDocument();
    expect(screen.getByText("0.495")).toBeInTheDocument();
    expect(screen.getByText("-0.022")).toBeInTheDocument();
    expect(screen.getByText("Variance-ratio ladder")).toBeInTheDocument();
    expect(screen.getByText("Ornstein-Uhlenbeck calibration")).toBeInTheDocument();
    expect(screen.getAllByText("1,258.1").length).toBeGreaterThan(0);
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
  });
});
