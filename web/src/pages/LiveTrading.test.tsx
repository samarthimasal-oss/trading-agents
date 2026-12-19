import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Snapshot } from "../lib/types";
import { emptyRiskSnapshot, jsonResponse, renderWithProviders } from "../test/helpers";
import { LiveTradingPage } from "./LiveTrading";

const live = vi.hoisted(() => ({
  value: {
    status: "closed" as string,
    snapshot: null as unknown,
    lastUpdate: null as number | null,
  },
}));

vi.mock("../hooks/useLiveSocket", () => ({
  useLive: () => live.value,
}));

const SETTINGS = {
  settings: { trading: { symbol: "XAUUSD", symbols: ["XAUUSD", "EURUSD"] } },
  meta: { config_path: "/tmp/config.json", restart_required: true, secrets: "redacted" },
};

const QUOTE = {
  symbol: "XAUUSD",
  bid: 4120.5,
  ask: 4120.9,
  digits: 2,
  point: 0.01,
  spread_points: 40,
  time: 1797625500,
};

const ORDERS = {
  orders: [
    {
      ticket: 9002,
      symbol: "XAUUSD",
      side: "BUY",
      volume_current: 0.1,
      price_open: 4095,
      sl: 4085,
      tp: 4125,
    },
  ],
  count: 1,
};

const DECISIONS = {
  decisions: [
    { ts: 1797624000, symbol: "XAUUSD", action: "BUY", executed: 1, reason: "trend confirmed" },
    { ts: 1797625000, symbol: "XAUUSD", action: "HOLD", executed: 0, reason: "spread too wide" },
  ],
  count: 2,
};

const EVENTS = {
  events: [
    { ts: 1797624500, kind: "ORDER_FILLED", symbol: "XAUUSD", detail: "filled at 4095.00" },
    { ts: 1797625200, kind: "RISK_BLOCK", symbol: "XAUUSD", detail: "daily loss guard" },
  ],
  count: 2,
};

function snapshot(overrides: Partial<Snapshot> = {}): Snapshot {
  return {
    type: "snapshot",
    ts: 1797625500,
    account: {
      login: 5057915388,
      balance: 100000,
      equity: 101234.56,
      currency: "USD",
      free_margin: 99000,
      margin_level: 1200,
    },
    positions: [
      {
        ticket: 9001,
        symbol: "XAUUSD",
        type: 0,
        side: "BUY",
        volume: 0.1,
        price_open: 4100,
        price_current: 4110,
        sl: 4090,
        tp: 4130,
        profit: 100,
      },
    ],
    positions_count: 1,
    orders_count: 1,
    runner: { mode: "DRY-RUN", pid: 26968, started: 1797625000 },
    risk: emptyRiskSnapshot(),
    bridge: { listening: false, host: "127.0.0.1", port: 8765 },
    journal: {},
    health: { bridge: false, runner: "ok", account: true },
    ...overrides,
  };
}

function mockApi(options: { noSnapshot?: boolean; failing?: boolean; journalUnavailable?: boolean } = {}) {
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (options.failing) {
      if (url.includes("/market/quote")) return jsonResponse({ error: { code: "unavailable", message: "quote offline" } }, 503);
      if (url.endsWith("/orders")) return jsonResponse({ error: { code: "internal_error", message: "orders offline" } }, 500);
      if (url.includes("/decisions") || url.includes("/events")) {
        return jsonResponse({ error: { code: "internal_error", message: "journal offline" } }, 500);
      }
    }
    if (options.journalUnavailable && (url.includes("/decisions") || url.includes("/events"))) {
      return jsonResponse({
        decisions: [],
        events: [],
        count: 0,
        available: false,
        reason: "the runner journal is not readable: file is not a database",
      });
    }
    if (url.endsWith("/settings")) return jsonResponse(SETTINGS);
    if (url.endsWith("/orders")) return jsonResponse(ORDERS);
    if (url.includes("/decisions")) return jsonResponse(DECISIONS);
    if (url.includes("/events")) return jsonResponse(EVENTS);
    if (url.includes("/market/quote")) return jsonResponse(QUOTE);
    return jsonResponse({ error: { code: "not_found", message: `no mock for ${url}` } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  live.value = options.noSnapshot
    ? { status: "connecting", snapshot: null, lastUpdate: null }
    : { status: "open", snapshot: snapshot(), lastUpdate: Date.now() };
  return calls;
}

describe("LiveTradingPage", () => {
  beforeEach(() => {
    live.value = { status: "closed", snapshot: null, lastUpdate: null };
  });

  it("waits for a live snapshot instead of assuming flat or zero P/L", async () => {
    mockApi({ noSnapshot: true });

    renderWithProviders(<LiveTradingPage />);

    expect(await screen.findByText("Waiting for live snapshot")).toBeInTheDocument();
    expect(screen.getAllByText("waiting for live snapshot")).toHaveLength(3);
    expect(screen.queryByText("Flat")).not.toBeInTheDocument();
    expect(screen.queryByText(/^\d+ bot position/)).not.toBeInTheDocument();
    expect(await screen.findByText("1 / —")).toBeInTheDocument();

    expect(await screen.findByText("4,120.50")).toBeInTheDocument();
    expect(screen.getByText("4,120.90")).toBeInTheDocument();
    expect(screen.getByText("spread 40.0 pts")).toBeInTheDocument();
    expect(await screen.findByText("9002")).toBeInTheDocument();
    expect(await screen.findByText("trend confirmed")).toBeInTheDocument();
  });

  it("renders the live account, positions, orders and filterable execution feed", async () => {
    mockApi();

    renderWithProviders(<LiveTradingPage />);

    expect(await screen.findByText("$101,234.56")).toBeInTheDocument();
    expect(screen.getByText("Balance $100,000.00")).toBeInTheDocument();
    expect(screen.getAllByText("+100.00")).toHaveLength(3);
    expect(screen.getByText("1 bot position")).toBeInTheDocument();
    expect(screen.getByText("DRY-RUN")).toBeInTheDocument();
    expect(screen.getByText("DRY-RUN / PAPER only")).toBeInTheDocument();

    expect(await screen.findByText("9001")).toBeInTheDocument();
    expect(screen.getByText("9002")).toBeInTheDocument();
    expect(screen.getByText("$99,000.00")).toBeInTheDocument();
    expect(screen.getByText("1,200.00%")).toBeInTheDocument();
    expect(screen.getByText("1 / 1")).toBeInTheDocument();

    expect(await screen.findByText("trend confirmed")).toBeInTheDocument();
    expect(screen.getByText("spread too wide")).toBeInTheDocument();
    expect(screen.getByText("filled at 4095.00")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "events" }));
    expect(screen.queryByText("trend confirmed")).not.toBeInTheDocument();
    expect(screen.getByText("filled at 4095.00")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "decisions" }));
    expect(screen.getByText("trend confirmed")).toBeInTheDocument();
    expect(screen.queryByText("filled at 4095.00")).not.toBeInTheDocument();
  });

  it("treats unavailable snapshot positions and account as unknown, not flat", async () => {
    mockApi();
    live.value = {
      status: "open",
      snapshot: snapshot({
        account: { available: false, reason: "MT5 offline" },
        positions: [],
        positions_count: null,
      }),
      lastUpdate: Date.now(),
    };

    renderWithProviders(<LiveTradingPage />);

    expect(await screen.findByText("Positions unavailable")).toBeInTheDocument();
    expect(screen.getByText("positions unavailable")).toBeInTheDocument();
    expect(screen.getByText("account unavailable")).toBeInTheDocument();
    expect(await screen.findByText("1 / —")).toBeInTheDocument();
    expect(screen.queryByText("Flat")).not.toBeInTheDocument();
    expect(screen.queryByText("+0.00")).not.toBeInTheDocument();
    expect(screen.queryByText(/^\d+ bot position/)).not.toBeInTheDocument();
    expect(screen.getByText("9002")).toBeInTheDocument();
  });

  it("reports an unavailable journal feed instead of no activity", async () => {
    mockApi({ journalUnavailable: true });

    renderWithProviders(<LiveTradingPage />);

    expect(await screen.findByText("Journal unavailable")).toBeInTheDocument();
    expect(
      screen.getByText("the runner journal is not readable: file is not a database"),
    ).toBeInTheDocument();
    expect(screen.queryByText("No journal activity")).not.toBeInTheDocument();
  });

  it("reports unavailable sources honestly and refreshes on demand", async () => {
    const calls = mockApi({ failing: true });

    renderWithProviders(<LiveTradingPage />);

    expect(await screen.findByText("quote unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Orders unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Journal unavailable")).toBeInTheDocument();

    const before = calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Refreshing execution data")).toBeInTheDocument();
    await waitFor(() => {
      expect(calls.length).toBeGreaterThan(before);
    });
  });
});
