import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TrialStatusPanel } from "./TrialStatusPanel";
import { jsonResponse, renderWithProviders } from "../test/helpers";

const PENDING = {
  available: true,
  source: "scripts.legacy_london_tp4 status",
  as_of_utc: "2026-12-17 07:55:31.886424",
  trial_id: "2026-12-16-legacy-london-tp4-on-xauusd-m15-restricting-legacy-consens",
  registered: true,
  decision: "pending",
  source_digest_matches: true,
  cutoff_utc: "2026-12-16 23:59:00",
  earliest_evaluation_utc: "2027-01-27 23:59:00",
  evaluation_open: false,
  cache_tag: "trial1",
  bar_cache_exists: true,
  signal_cache_exists: true,
  fresh_bars: 25,
  cache_period: ["2026-12-17 00:00:00", "2026-12-17 06:00:00"],
};

function mockApi(body: unknown, status = 200) {
  const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
    jsonResponse(body, status),
  );
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("TrialStatusPanel", () => {
  it("shows a locked pending trial with coverage and no P&L", async () => {
    const mock = mockApi(PENDING);

    renderWithProviders(<TrialStatusPanel />);

    expect(await screen.findByText("DIGEST MATCHED")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Forward trial" })).toBeInTheDocument();
    expect(screen.getAllByText("PENDING").length).toBeGreaterThan(0);
    expect(screen.getByText("EVALUATION LOCKED")).toBeInTheDocument();
    expect(screen.getByText("registered in trials.jsonl")).toBeInTheDocument();
    expect(screen.getByText("25")).toBeInTheDocument();
    expect(screen.getByText("cache tag trial1")).toBeInTheDocument();
    expect(screen.getByText("opens 2027-01-27 23:59:00 UTC")).toBeInTheDocument();
    expect(screen.getByText(/2026-12-17 00:00:00 → 2026-12-17 06:00:00 UTC/)).toBeInTheDocument();
    expect(screen.getByText(/trades, expectancy and P&L from trial bars are deliberately/i)).toBeInTheDocument();
    expect(screen.queryByText(/profit factor/i)).not.toBeInTheDocument();
    expect(mock).toHaveBeenCalledTimes(1);
    expect(String(mock.mock.calls[0][0])).toContain("/trial/status");
  });

  it("flags digest drift and an open evaluation window", async () => {
    mockApi({
      ...PENDING,
      source_digest_matches: false,
      evaluation_open: true,
      fresh_bars: 180,
    });

    renderWithProviders(<TrialStatusPanel />);

    expect(await screen.findByText("DIGEST DRIFT")).toBeInTheDocument();
    expect(screen.getByText("EVALUATION OPEN")).toBeInTheDocument();
    expect(screen.getByText("OPEN")).toBeInTheDocument();
    expect(screen.getByText("pre-registered gates can be evaluated")).toBeInTheDocument();
    expect(screen.getByText("180")).toBeInTheDocument();
  });

  it("reports no fresh bars honestly when the cache does not exist yet", async () => {
    mockApi({
      ...PENDING,
      bar_cache_exists: false,
      fresh_bars: undefined,
      cache_period: undefined,
    });

    renderWithProviders(<TrialStatusPanel />);

    expect(await screen.findByText("No fresh trial bars collected yet")).toBeInTheDocument();
    expect(screen.getByText("no trial bars collected yet")).toBeInTheDocument();
    expect(screen.queryByText(/trades, expectancy and P&L/i)).not.toBeInTheDocument();
  });

  it("degrades to an explicit unavailable state", async () => {
    mockApi({ available: false, reason: "trial status unavailable: registry missing" });

    renderWithProviders(<TrialStatusPanel />);

    expect(await screen.findByText("Forward trial status is not readable")).toBeInTheDocument();
    expect(screen.getByText(/registry missing/)).toBeInTheDocument();
    expect(screen.queryByText("DIGEST MATCHED")).not.toBeInTheDocument();
  });

  it("surfaces a transport error with a refresh affordance", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ error: { code: "internal_error", message: "trial exploded" } }, 500)),
    );

    renderWithProviders(<TrialStatusPanel />);

    expect(await screen.findByText("Could not read the forward trial status")).toBeInTheDocument();
    expect(screen.getByText("trial exploded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });
});
