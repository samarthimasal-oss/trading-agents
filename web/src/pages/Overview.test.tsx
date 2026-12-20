import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { OverviewPage } from "./Overview";
import { emptyRiskSnapshot, jsonResponse, renderWithProviders } from "../test/helpers";

function overviewPayload(overrides: Record<string, unknown> = {}) {
  return {
    type: "snapshot",
    ts: 1794586000,
    account: { login: 5057915388, balance: 100149.78, equity: 100149.78, currency: "USD" },
    positions: [],
    positions_count: 0,
    orders_count: 0,
    runner: { mode: "stopped", pid: null, started: null, stale: false },
    risk: emptyRiskSnapshot(),
    bridge: { listening: false, host: "127.0.0.1", port: 8765, detail: "connection refused" },
    journal: {
      available: true,
      decisions: 0,
      executed: 0,
      filled_orders: 0,
      equity_points: 0,
      fill_requests: 0,
      filled_fills: 0,
      avg_slippage_points: null,
      p90_slippage_points: null,
      avg_latency_ms: null,
    },
    health: { bridge: false, runner: null, account: true },
    committee: {
      available: false,
      reason: "state/live.json has not been written by the runner",
      stale: true,
      age_seconds: null,
      symbols: {},
    },
    decisions: [],
    events: [],
    equity: [],
    strategies: { strategies: [], research_only: true, validated: false },
    generated_at: 1794586000,
    ...overrides,
  };
}

function fetchMock(payload: unknown) {
  const mock = vi.fn(async () => jsonResponse(payload));
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("OverviewPage", () => {
  it("shows honest empty states instead of invented metrics", async () => {
    fetchMock(overviewPayload());

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("No equity history yet")).toBeInTheDocument();
    expect(screen.getByText("Flat")).toBeInTheDocument();
    expect(screen.getByText("NO DATA")).toBeInTheDocument();
    expect(screen.getByText(/five pre-registered trials failed after costs/i)).toBeInTheDocument();
    expect(screen.getAllByText(/\$100,149\.78/).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Execution quality" })).toBeInTheDocument();
    expect(screen.getByText("No broker-bound order requests recorded")).toBeInTheDocument();
  });

  it("renders fill quality telemetry from the overview snapshot", async () => {
    fetchMock(
      overviewPayload({
        journal: {
          available: true,
          decisions: 12,
          executed: 4,
          filled_orders: 4,
          equity_points: 10,
          fill_requests: 5,
          filled_fills: 4,
          avg_slippage_points: 2.25,
          p90_slippage_points: 7.5,
          avg_latency_ms: 211.4,
        },
      }),
    );

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("4 / 5 FILLED")).toBeInTheDocument();
    expect(screen.getByText("80.0%")).toBeInTheDocument();
    expect(screen.getByText("2.25 pts")).toBeInTheDocument();
    expect(screen.getByText("7.50 pts")).toBeInTheDocument();
    expect(screen.getByText("211.4 ms")).toBeInTheDocument();
  });

  it("does not present unavailable positions or account as flat", async () => {
    fetchMock(
      overviewPayload({
        account: { available: false, reason: "MT5 offline" },
        positions: [],
        positions_count: null,
      }),
    );

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("Positions unavailable")).toBeInTheDocument();
    expect(screen.getByText("positions unavailable")).toBeInTheDocument();
    expect(screen.getByText("account unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Flat")).not.toBeInTheDocument();
    expect(screen.queryByText(/open position/)).not.toBeInTheDocument();
  });

  it("shows unknown journal metrics and an error instead of empty activity when the journal is unavailable", async () => {
    fetchMock(
      overviewPayload({
        journal: {
          available: false,
          reason: "journal database does not exist yet",
          decisions: 0,
          executed: 0,
          filled_orders: 0,
          equity_points: 0,
          fill_requests: 0,
          filled_fills: 0,
          avg_slippage_points: null,
          p90_slippage_points: null,
          avg_latency_ms: null,
        },
      }),
    );

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("Fill journal is not available")).toBeInTheDocument();
    expect(screen.getByText("Activity journal is not available")).toBeInTheDocument();
    expect(screen.getByText("Equity history unavailable")).toBeInTheDocument();
    expect(screen.getAllByText("journal database does not exist yet").length).toBeGreaterThan(0);
    expect(screen.queryByText("No journal activity")).not.toBeInTheDocument();
    expect(screen.queryByText("No equity history yet")).not.toBeInTheDocument();
    expect(screen.queryByText("No broker-bound order requests recorded")).not.toBeInTheDocument();
    const journalRow = screen.getByText("Journal").parentElement as HTMLElement;
    expect(journalRow.textContent).toContain("—");
    expect(journalRow.textContent).not.toContain("0 decisions");
  });

  it("surfaces individual journal stream failures instead of empty activity or equity", async () => {
    fetchMock(
      overviewPayload({
        journal: {
          available: true,
          decisions: 5,
          executed: 1,
          filled_orders: 1,
          equity_points: 3,
          fill_requests: 1,
          filled_fills: 1,
          avg_slippage_points: 1.0,
          p90_slippage_points: 2.0,
          avg_latency_ms: 120.0,
        },
        decisions_available: false,
        decisions_reason: "decisions unavailable: disk I/O error",
        events_available: false,
        events_reason: "events unavailable: disk I/O error",
        equity_available: false,
        equity_reason: "equity unavailable: disk I/O error",
      }),
    );

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("Activity journal is not available")).toBeInTheDocument();
    expect(screen.getByText("decisions unavailable: disk I/O error")).toBeInTheDocument();
    expect(screen.getByText("Equity history unavailable")).toBeInTheDocument();
    expect(screen.getByText("equity unavailable: disk I/O error")).toBeInTheDocument();
    expect(screen.queryByText("No journal activity")).not.toBeInTheDocument();
    expect(screen.queryByText("No equity history yet")).not.toBeInTheDocument();
    const equityHeader = screen.getByText("Equity curve").closest("div")?.parentElement as HTMLElement;
    expect(equityHeader.textContent).toContain("—");
    expect(equityHeader.textContent).not.toContain("0 points");
  });

  it("labels a stale committee board and never calls it fresh", async () => {
    fetchMock(
      overviewPayload({
        committee: {
          available: true,
          stale: true,
          age_seconds: 5400,
          mode: "LIVE",
          symbols: {
            XAUUSD: { price: 3860.1, action: "flat", why: "no consensus" },
          },
          warning: "live board is stale; start the runner for a fresh review",
        },
      }),
    );

    renderWithProviders(<OverviewPage />);

    expect(await screen.findByText("STALE")).toBeInTheDocument();
    expect(screen.getByText(/1 symbol\(s\) reviewed/)).toBeInTheDocument();
    expect(screen.getByText(/live board is stale/i)).toBeInTheDocument();
    expect(screen.queryByText("FRESH")).not.toBeInTheDocument();
  });
});
