import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ExecutionQualityPanel } from "./ExecutionQuality";
import { jsonResponse, renderWithProviders } from "../test/helpers";

const JOURNAL = {
  available: true,
  fill_requests: 3,
  filled_fills: 2,
  avg_slippage_points: 1.25,
  p90_slippage_points: 4.0,
  avg_latency_ms: 184.2,
};

const FILLS = {
  fills: [
    {
      ts: 1797011247.7, symbol: "XAUUSD", side: "sell", volume: 0.21,
      requested_price: 3786.55, filled_price: 3786.65, spread_points: 15,
      slippage_points: -10.0, latency_ms: 217.7, retcode: 10009,
      status: "filled", detail: "SELL 0.21 XAUUSD @ ~3786.55",
    },
    {
      ts: 1797010000.0, symbol: "EURUSD", side: "buy", volume: 2.35,
      requested_price: 1.07795, filled_price: 1.07800, spread_points: 4,
      slippage_points: 0.5, latency_ms: 150.0, retcode: 10009,
      status: "filled",
    },
    {
      ts: 1797009000.0, symbol: "USDJPY", side: "sell", volume: 1.26,
      requested_price: 161.36, filled_price: 0.0, spread_points: 5,
      slippage_points: 0.0, latency_ms: 98.4, retcode: 10018,
      status: "rejected",
    },
  ],
  count: 3,
};

function mockApi(fills: unknown, status = 200) {
  const mock = vi.fn(async () => jsonResponse(fills, status));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("ExecutionQualityPanel", () => {
  it("renders fill telemetry and the recent requests table", async () => {
    mockApi(FILLS);

    renderWithProviders(<ExecutionQualityPanel journal={JOURNAL} />);

    expect(screen.getByRole("heading", { name: "Execution quality" })).toBeInTheDocument();
    expect(screen.getByText("2 / 3 FILLED")).toBeInTheDocument();
    expect(screen.getByText("66.7%")).toBeInTheDocument();
    expect(screen.getByText("2 filled / 3 requests")).toBeInTheDocument();
    expect(screen.getByText("1.25 pts")).toBeInTheDocument();
    expect(screen.getByText("4.00 pts")).toBeInTheDocument();
    expect(screen.getByText("184.2 ms")).toBeInTheDocument();

    const table = await screen.findByRole("table", { name: "Recent fill requests" });
    expect(within(table).getByText("XAUUSD")).toBeInTheDocument();
    expect(within(table).getAllByText("SELL")).toHaveLength(2);
    expect(within(table).getByText("BUY")).toBeInTheDocument();
    expect(within(table).getByText("3,786.55 → 3,786.65")).toBeInTheDocument();
    expect(within(table).getByText("1.07795 → 1.078")).toBeInTheDocument();
    expect(within(table).getByText("161.36 → —")).toBeInTheDocument();
    expect(within(table).getByText("-10.0 pts")).toBeInTheDocument();
    expect(within(table).getByText("+0.5 pts")).toBeInTheDocument();
    expect(within(table).getByText("217.7 ms")).toBeInTheDocument();
    expect(within(table).getAllByText("FILLED")).toHaveLength(2);
    expect(within(table).getByText("REJECTED")).toBeInTheDocument();
    expect(screen.getByText(/Slippage is adverse-positive/i)).toBeInTheDocument();
  });

  it("shows an honest empty state and does not query fills when nothing was requested", () => {
    const mock = mockApi(FILLS);

    renderWithProviders(
      <ExecutionQualityPanel
        journal={{
          available: true,
          fill_requests: 0,
          filled_fills: 0,
          avg_slippage_points: null,
          p90_slippage_points: null,
          avg_latency_ms: null,
        }}
      />,
    );

    expect(screen.getByText("No broker-bound order requests recorded")).toBeInTheDocument();
    expect(screen.getByText(/Nothing is inferred from backtest assumptions/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(mock).not.toHaveBeenCalled();
  });

  it("explains an unavailable journal instead of rendering zeros", () => {
    const mock = mockApi(FILLS);

    renderWithProviders(
      <ExecutionQualityPanel
        journal={{ available: false, reason: "journal unavailable: disk unreadable" }}
      />,
    );

    expect(screen.getByText("Fill journal is not available")).toBeInTheDocument();
    expect(screen.getByText("journal unavailable: disk unreadable")).toBeInTheDocument();
    expect(screen.queryByText("0.0%")).not.toBeInTheDocument();
    expect(mock).not.toHaveBeenCalled();
  });

  it("keeps the aggregate tiles when recent fill rows fail to load", async () => {
    mockApi(
      { error: { code: "internal_error", message: "fills exploded" } },
      500,
    );

    renderWithProviders(<ExecutionQualityPanel journal={JOURNAL} />);

    expect(await screen.findByText("Recent fill rows could not be read")).toBeInTheDocument();
    expect(screen.getByText("fills exploded")).toBeInTheDocument();
    expect(screen.getByText("1.25 pts")).toBeInTheDocument();
  });

  it("reports an unreadable fill journal instead of an empty list", async () => {
    mockApi({
      fills: [],
      count: 0,
      available: false,
      reason: "the runner journal is not readable: file is not a database",
    });

    renderWithProviders(<ExecutionQualityPanel journal={JOURNAL} />);

    expect(await screen.findByText("Fill journal is not readable")).toBeInTheDocument();
    expect(
      screen.getByText("the runner journal is not readable: file is not a database"),
    ).toBeInTheDocument();
    expect(screen.queryByText("The fill journal returned no individual rows.")).not.toBeInTheDocument();
    expect(screen.getByText("1.25 pts")).toBeInTheDocument();
  });
});
