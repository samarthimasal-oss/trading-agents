import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Routes, Route } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "./AppShell";
import { renderWithProviders } from "../test/helpers";

const mocks = vi.hoisted(() => ({
  auth: { logout: vi.fn(), authRequired: false },
  live: {
    status: "closed" as string,
    snapshot: null as null | {
      account?: { login?: number; equity?: number; currency?: string; available?: boolean };
      runner?: { mode?: string };
    },
  },
}));

vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({ logout: mocks.auth.logout, authRequired: mocks.auth.authRequired }),
}));

vi.mock("../hooks/useLiveSocket", () => ({
  useLive: () => ({ status: mocks.live.status, snapshot: mocks.live.snapshot, lastUpdate: null }),
}));

function renderShell(initial = "/system") {
  return renderWithProviders(
    <Routes>
      <Route element={<AppShell />}>
        <Route path="system" element={<p>system outlet</p>} />
        <Route path="risk" element={<p>risk outlet</p>} />
      </Route>
    </Routes>,
    [initial],
  );
}

const NAV_LABELS = [
  "Overview",
  "Edge & Adaptation",
  "Math Diagnostics",
  "Live Trading",
  "AI Committee",
  "Strategy Desk",
  "Market Intelligence",
  "Backtesting",
  "Learning Centre",
  "Signal Funnel",
  "Trade Journal",
  "AI Veto",
  "Risk Centre",
  "Settings",
  "System & Logs",
];

describe("AppShell", () => {
  beforeEach(() => {
    mocks.auth.logout.mockClear();
    mocks.auth.authRequired = false;
    mocks.live.status = "closed";
    mocks.live.snapshot = null;
    window.scrollTo = vi.fn();
  });

  it("links every console page and marks the active System & Logs route", () => {
    renderShell("/system");

    const nav = screen.getByRole("navigation", { name: "Primary" });
    for (const label of NAV_LABELS) {
      expect(within(nav).getByRole("link", { name: label })).toBeInTheDocument();
    }
    expect(within(nav).getByRole("link", { name: "System & Logs" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("heading", { name: "System & Logs" })).toBeInTheDocument();
    expect(screen.getByText("Diagnostics")).toBeInTheDocument();
    expect(screen.getByText("system outlet")).toBeInTheDocument();

    expect(screen.getAllByText("DRY-RUN").length).toBeGreaterThan(0);
    expect(screen.getByText("not connected")).toBeInTheDocument();
    expect(screen.getByText("WebSocket Offline")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("reports a LIVE runner snapshot, live account and authenticated sign-out", async () => {
    const user = userEvent.setup();
    mocks.auth.authRequired = true;
    mocks.live.status = "open";
    mocks.live.snapshot = {
      account: { login: 5057915388, equity: 101578.5, currency: "USD", available: true },
      runner: { mode: "LIVE" },
    };

    renderShell("/risk");

    expect(screen.getByRole("heading", { name: "Risk Centre" })).toBeInTheDocument();
    expect(screen.getByText("risk outlet")).toBeInTheDocument();
    expect(screen.getAllByText("LIVE").length).toBeGreaterThan(0);
    expect(screen.getByText("Live mode reported by the runner. Verify before acting.")).toBeInTheDocument();
    expect(screen.getByText("5057915388")).toBeInTheDocument();
    expect(screen.getAllByText("$101,578.50").length).toBeGreaterThan(0);
    expect(screen.getByText("WebSocket Live")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(mocks.auth.logout).toHaveBeenCalledTimes(1);
  });
});
