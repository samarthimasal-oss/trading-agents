import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { TradeRecord } from "../lib/types";
import { jsonResponse, renderWithProviders } from "../test/helpers";
import { JournalPage } from "./Journal";

const OPEN_TRADE = {
  id: 2,
  position_id: 9002,
  symbol: "XAUUSD",
  side: "buy",
  volume: 0.25,
  entry_price: 3710.5,
  entry_ts: 1794500000,
  sl: 3700,
  tp: 3730,
  strategy: "smc",
  setup_id: "setup-open",
  regime: "smc",
  session: "london",
  status: "open",
  net_pnl: null,
  r_multiple: null,
  mfe_r: 0.8,
  mae_r: -0.2,
};

const CLOSED_TRADE = {
  id: 1,
  position_id: 9001,
  symbol: "XAUUSD",
  side: "sell",
  volume: 0.5,
  entry_price: 3720.25,
  exit_price: 3710.25,
  entry_ts: 1794400000,
  exit_ts: 1794410000,
  sl: 3730.25,
  tp: 3700.25,
  strategy: "smc",
  setup_id: "setup-closed",
  regime: "smc",
  session: "newyork",
  status: "closed",
  exit_reason: "target",
  net_pnl: 420,
  r_multiple: 1.8,
  mfe_r: 2.1,
  mae_r: -0.3,
};

function payload(trades: TradeRecord[] = [CLOSED_TRADE, OPEN_TRADE]) {
  const open = trades.filter((trade) => trade.status === "open");
  const closed = trades.filter((trade) => trade.status === "closed");
  return {
    stats: {
      available: true,
      total: trades.length,
      open: open.length,
      closed: closed.length,
      wins: closed.length,
      losses: 0,
      win_rate: closed.length ? 100 : 0,
      expectancy_r: closed.length ? 1.8 : 0,
      net_pnl: closed.reduce((sum, trade) => sum + Number(trade.net_pnl ?? 0), 0),
    },
    open,
    trades,
  };
}

function journalFetchMock() {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    if (url.includes("/trades")) {
      const closedOnly = url.includes("status=closed");
      return jsonResponse(payload(closedOnly ? [CLOSED_TRADE] : [CLOSED_TRADE, OPEN_TRADE]));
    }
    return jsonResponse({ error: { code: "not_found", message: "route not mocked" } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("JournalPage", () => {
  it("shows attribution, R and net P&L from the journal", async () => {
    journalFetchMock();
    renderWithProviders(<JournalPage />);

    expect(await screen.findByText("Trade journal")).toBeInTheDocument();
    expect((await screen.findAllByText("+1.80R")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("+420.00").length).toBeGreaterThan(0);
    expect(screen.getByText("100.0%")).toBeInTheDocument();
    expect(screen.getAllByText("XAUUSD")).toHaveLength(2);
    expect(screen.getByText("target")).toBeInTheDocument();
    expect(screen.getByText("OPEN")).toBeInTheDocument();
  });

  it("filters the table through the status query", async () => {
    const mock = journalFetchMock();
    const user = userEvent.setup();
    renderWithProviders(<JournalPage />);

    await screen.findByText("target");
    await user.click(screen.getByRole("button", { name: "Closed" }));

    await waitFor(() => {
      expect(mock.mock.calls.some(([url]) => String(url).includes("status=closed"))).toBe(true);
    });
    expect(screen.queryByText("OPEN")).not.toBeInTheDocument();
    expect(screen.getByText("target")).toBeInTheDocument();
  });

  it("reports an unreadable journal instead of zeros or an empty journal", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({
      stats: {
        available: false,
        reason: "the runner journal is not readable: file is not a database",
        total: 0,
        open: 0,
        closed: 0,
        wins: 0,
        losses: 0,
        win_rate: null,
        expectancy_r: null,
        net_pnl: null,
      },
      open: [],
      trades: [],
    })));

    renderWithProviders(<JournalPage />);

    expect(await screen.findByText("The runner journal is not readable.")).toBeInTheDocument();
    expect(
      screen.getByText("the runner journal is not readable: file is not a database"),
    ).toBeInTheDocument();
    expect(screen.queryByText("No journaled trades yet")).not.toBeInTheDocument();
    const tile = screen.getByText("Closed trades").parentElement as HTMLElement;
    expect(tile.textContent).toContain("—");
    expect(screen.getByText(/— · journal not available/)).toBeInTheDocument();
  });

  it("shows unknown rates for an empty but readable journal", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({
      stats: {
        available: true,
        total: 0,
        open: 0,
        closed: 0,
        wins: 0,
        losses: 0,
        win_rate: null,
        expectancy_r: null,
        net_pnl: null,
      },
      open: [],
      trades: [],
    })));

    renderWithProviders(<JournalPage />);

    expect(await screen.findByText("No journaled trades yet")).toBeInTheDocument();
    for (const label of ["Win rate", "Expectancy", "Net P&L"]) {
      const tile = screen.getByText(label).parentElement as HTMLElement;
      expect(tile.textContent).toContain("—");
    }
    for (const label of ["Closed trades", "Open now"]) {
      const tile = screen.getByText(label).parentElement as HTMLElement;
      expect(tile.textContent).toContain("0");
      expect(tile.textContent).not.toContain("—");
    }
    expect(screen.getByText(/0 row\(s\) · journal read-only/)).toBeInTheDocument();
  });
});
