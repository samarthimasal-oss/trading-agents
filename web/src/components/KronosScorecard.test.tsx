import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { KronosScorecardPanel } from "./KronosScorecard";
import { jsonResponse, renderWithProviders } from "../test/helpers";

function mockApi(body: unknown, status = 200) {
  const mock = vi.fn(async () => jsonResponse(body, status));
  vi.stubGlobal("fetch", mock);
  return mock;
}

const STAT = {
  graded: 170,
  hits: 76,
  hit_rate: 0.447,
  avg_realized_pct: 0.1058,
  avg_error_pct: 0.1303,
};

const SCORECARD = {
  available: true,
  source: "state/kronos_score.json",
  has_data: true,
  updated: 1797493041.17,
  graded: 170,
  hits: 76,
  hit_rate: 0.447,
  recent_hit_rate: 0.3,
  recent_graded: 20,
  avg_realized_pct: 0.1058,
  avg_error_pct: 0.1303,
  pending: 60,
  by_tf: {
    D1: { graded: 16, hits: 7, hit_rate: 0.438, avg_realized_pct: 0.517, avg_error_pct: 0.601 },
    H1: { graded: 39, hits: 19, hit_rate: 0.487, avg_realized_pct: 0.0758, avg_error_pct: 0.0911 },
    M15: { graded: 95, hits: 42, hit_rate: 0.442, avg_realized_pct: 0.0415, avg_error_pct: 0.0514 },
  },
  by_horizon: {
    "1": STAT,
    "4": { graded: 173, hits: 84, hit_rate: 0.486, avg_realized_pct: 0.2537, avg_error_pct: 0.2948 },
    "16": { graded: 157, hits: 47, hit_rate: 0.299, avg_realized_pct: 0.3425, avg_error_pct: 0.6421 },
  },
  calibration: {
    n: 170,
    brier: 0.4685,
    ece: 0.4559,
    base_rate: 0.447,
    bins: [
      { bin: 0, low: 0.6, high: 0.8, count: 42, mean_predicted: 0.67, observed: 0.45 },
    ],
  },
  calibration_by_horizon: {
    "1": { n: 170, brier: 0.4685, ece: 0.4559, base_rate: 0.447, bins: [] },
    "16": { n: 157, brier: 0.51, ece: 0.42, base_rate: 0.299, bins: [] },
  },
  agreement_split: {
    unanimous: { graded: 60, hits: 30, hit_rate: 0.5, avg_realized_pct: 0.1, avg_error_pct: 0.12 },
    split: { graded: 110, hits: 46, hit_rate: 0.418, avg_realized_pct: 0.1, avg_error_pct: 0.13 },
  },
  recent: [
    {
      symbol: "XAUUSD", tf: "M15", dir: 1, hit: 1, horizon: 1,
      realized_pct: 0.11479, agreement: 0.67, runs: 3, graded_at: 1797493032.3,
    },
    {
      symbol: "USDJPY", tf: "H1", dir: -1, hit: 0, horizon: 16,
      realized_pct: -0.034, agreement: 1, runs: 3, graded_at: 1797492900.0,
    },
    {
      symbol: "XAUUSD", tf: "M15", dir: 0, hit: null, horizon: 4,
      realized_pct: 0, agreement: 1, runs: 1, graded_at: 1797492800.0,
    },
  ],
};

describe("KronosScorecardPanel", () => {
  it("renders horizon accuracy, calibration and recent graded calls", async () => {
    mockApi(SCORECARD);

    renderWithProviders(<KronosScorecardPanel />);

    expect(await screen.findByText("76 hits / 170 graded")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Kronos forecast scorecard" }),
    ).toBeInTheDocument();
    expect(screen.getByText("state/kronos_score.json")).toBeInTheDocument();
    expect(screen.getByText("20 recent calls")).toBeInTheDocument();
    expect(screen.getByText("avg |move| 0.106%")).toBeInTheDocument();
    expect(screen.getByText("ECE 0.4559 · n 170")).toBeInTheDocument();
    expect(screen.getByText("60")).toBeInTheDocument();
    expect(screen.getByText("forecasts awaiting horizon closes")).toBeInTheDocument();

    const horizon = screen.getByRole("table", { name: "Accuracy by horizon" });
    expect(within(horizon).getByText("+1 bar")).toBeInTheDocument();
    expect(within(horizon).getByText("+4 bars")).toBeInTheDocument();
    expect(within(horizon).getByText("+16 bars")).toBeInTheDocument();
    expect(within(horizon).getByText("29.9%")).toBeInTheDocument();
    expect(within(horizon).getByText("0.642%")).toBeInTheDocument();

    const timeframe = screen.getByRole("table", { name: "Accuracy by timeframe" });
    expect(within(timeframe).getByText("M15")).toBeInTheDocument();
    expect(within(timeframe).getByText("D1")).toBeInTheDocument();
    expect(within(timeframe).getByText("44.2%")).toBeInTheDocument();

    expect(screen.getByText("30 hits / 60 graded")).toBeInTheDocument();
    expect(screen.getByText("46 hits / 110 graded")).toBeInTheDocument();

    const calibration = screen.getByRole("table", { name: "Calibration by horizon" });
    expect(within(calibration).getByText("0.4685")).toBeInTheDocument();
    expect(within(calibration).getByText("+16 bars")).toBeInTheDocument();

    const bins = screen.getByRole("table", { name: "Next-bar reliability bins" });
    expect(within(bins).getByText("60–80%")).toBeInTheDocument();
    expect(within(bins).getByText("42")).toBeInTheDocument();
    expect(within(bins).getByText("67.0%")).toBeInTheDocument();
    expect(within(bins).getByText("45.0%")).toBeInTheDocument();

    const recent = screen.getByRole("table", { name: "Recent graded calls" });
    expect(within(recent).getByText("HIT")).toBeInTheDocument();
    expect(within(recent).getByText("MISS")).toBeInTheDocument();
    expect(within(recent).getByText("NO CALL")).toBeInTheDocument();
    expect(within(recent).getByText("UP")).toBeInTheDocument();
    expect(within(recent).getByText("FLAT")).toBeInTheDocument();
    expect(within(recent).getByText("DOWN")).toBeInTheDocument();
    expect(within(recent).getByText("+0.115%")).toBeInTheDocument();
    expect(within(recent).getByText("-0.034%")).toBeInTheDocument();
    expect(screen.getByText(/never changes Kronos/i)).toBeInTheDocument();
  });

  it("shows an honest empty state when no forecasts are graded", async () => {
    mockApi({
      available: true,
      source: "state/kronos_score.json",
      has_data: false,
      graded: 0,
      hits: 0,
      hit_rate: null,
      pending: 0,
      updated: null,
      by_horizon: {},
      by_tf: {},
      recent: [],
    });

    renderWithProviders(<KronosScorecardPanel />);

    expect(await screen.findByText("No forecast grades yet")).toBeInTheDocument();
    expect(screen.getByText(/Nothing is estimated in the meantime/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows queued forecasts without fabricating hit rates", async () => {
    mockApi({
      available: true,
      source: "state/kronos_score.json",
      has_data: true,
      updated: 1797493000,
      graded: 0,
      hits: 0,
      hit_rate: null,
      recent_hit_rate: null,
      recent_graded: 0,
      avg_realized_pct: null,
      avg_error_pct: null,
      pending: 8,
      by_horizon: {},
      by_tf: {},
      calibration: { n: 0, brier: null, ece: null, base_rate: null, bins: [] },
      calibration_by_horizon: {},
      agreement_split: null,
      recent: [],
    });

    renderWithProviders(<KronosScorecardPanel />);

    expect(await screen.findByText("No horizon grades yet")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Kronos forecast scorecard" }),
    ).toBeInTheDocument();
    expect(screen.getByText("8")).toBeInTheDocument();
    expect(screen.getByText("No timeframe grades yet")).toBeInTheDocument();
    expect(screen.getByText("No graded calls yet")).toBeInTheDocument();
    expect(screen.getByText(/No multi-run ensemble forecasts/)).toBeInTheDocument();
    expect(screen.queryByText("0.0%")).not.toBeInTheDocument();
  });

  it("reports an unreadable scorecard instead of zeros", async () => {
    mockApi({
      available: false,
      source: "state/kronos_score.json",
      reason: "Kronos scorecard unavailable: disk read failed",
    });

    renderWithProviders(<KronosScorecardPanel />);

    expect(await screen.findByText("Kronos scorecard is not readable")).toBeInTheDocument();
    expect(screen.getByText(/disk read failed/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("surfaces a transport error with a retry affordance", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({ error: { code: "internal_error", message: "scorecard exploded" } }, 500),
      ),
    );

    renderWithProviders(<KronosScorecardPanel />);

    expect(await screen.findByText("Could not read the Kronos scorecard")).toBeInTheDocument();
    expect(screen.getByText("scorecard exploded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });
});
