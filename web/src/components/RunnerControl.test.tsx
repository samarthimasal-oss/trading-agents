import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { RunnerControl } from "./RunnerControl";
import { jsonResponse, renderWithProviders } from "../test/helpers";

interface RunnerFixture {
  available?: boolean;
  mode: string;
  pid: number | null;
  started: number | null;
  stale?: boolean;
  stopped_pid?: number;
  state_file?: string;
  reason?: string;
}

function mockRunner(
  initial: RunnerFixture,
  options: {
    startResult?: { status: number; body: unknown };
    stopResult?: { status: number; body: unknown };
  } = {},
) {
  let current = initial;
  const calls: Array<{ url: string; method: string; body?: string }> = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method, body: init?.body === undefined ? undefined : String(init.body) });
    if (url.endsWith("/runner/start") && method === "POST") {
      if (options.startResult) {
        return jsonResponse(options.startResult.body, options.startResult.status);
      }
      current = { mode: "dry-run", pid: 4242, started: 1797625500 };
      return jsonResponse({ runner: current, mode: "dry-run" });
    }
    if (url.endsWith("/runner/stop") && method === "POST") {
      if (options.stopResult) {
        return jsonResponse(options.stopResult.body, options.stopResult.status);
      }
      const stoppedPid = current.pid;
      current = { mode: "stopped", pid: null, started: null, stopped_pid: stoppedPid ?? undefined };
      return jsonResponse({ runner: current });
    }
    if (url.endsWith("/runner")) {
      return jsonResponse({ runner: current });
    }
    return jsonResponse({ error: { code: "not_found", message: `no mock for ${url}` } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return calls;
}

describe("RunnerControl", () => {
  it("starts only the dry-run runner and stops it with confirmed PID feedback", async () => {
    const user = userEvent.setup();
    const calls = mockRunner({ mode: "stopped", pid: null, started: null });

    renderWithProviders(<RunnerControl />);

    expect(await screen.findByText("No runner process is registered.")).toBeInTheDocument();
    expect(screen.getByText("stopped")).toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Start dry-run" });
    const stop = screen.getByRole("button", { name: "Stop" });
    expect(start).toBeEnabled();
    expect(stop).toBeDisabled();

    await user.click(start);

    expect(await screen.findByText("DRY-RUN runner started")).toBeInTheDocument();
    expect(screen.getByText("PID 4242 · no real orders")).toBeInTheDocument();
    const startCall = calls.find((call) => call.url.endsWith("/runner/start"));
    expect(startCall?.method).toBe("POST");
    expect(JSON.parse(startCall?.body ?? "{}")).toEqual({ mode: "dry-run" });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Start dry-run" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
    });

    await user.click(screen.getByRole("button", { name: "Stop" }));

    expect(await screen.findByText("Runner stopped")).toBeInTheDocument();
    expect(screen.getByText("PID 4242 terminated")).toBeInTheDocument();
    const stopCall = calls.find((call) => call.url.endsWith("/runner/stop"));
    expect(stopCall?.method).toBe("POST");
    expect(JSON.parse(stopCall?.body ?? "{}")).toEqual({});
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Start dry-run" })).toBeEnabled();
    });
  });

  it("shows a reported LIVE mode and still never offers a live start", async () => {
    mockRunner({ mode: "LIVE", pid: 7777, started: 1797625000 });

    renderWithProviders(<RunnerControl runner={{ mode: "LIVE", pid: 7777, started: 1797625000 }} />);

    expect(await screen.findByText("A runner owns the pid file.")).toBeInTheDocument();
    expect(screen.getByText("LIVE")).toBeInTheDocument();
    expect(screen.getByText("7777")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start dry-run" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /start live/i })).not.toBeInTheDocument();
  });

  it("reports start and stop failures without claiming the runner changed", async () => {
    const user = userEvent.setup();
    mockRunner(
      { mode: "stopped", pid: null, started: null },
      {
        startResult: {
          status: 409,
          body: { error: { code: "runner_already_running", message: "a runner is already active" } },
        },
      },
    );

    const { unmount } = renderWithProviders(<RunnerControl />);

    await user.click(await screen.findByRole("button", { name: "Start dry-run" }));
    expect(await screen.findByText("Runner did not start")).toBeInTheDocument();
    expect(screen.getByText("a runner is already active")).toBeInTheDocument();
    expect(screen.queryByText("DRY-RUN runner started")).not.toBeInTheDocument();
    unmount();

    mockRunner(
      { mode: "dry-run", pid: 4242, started: 1797625500 },
      {
        stopResult: {
          status: 403,
          body: { error: { code: "live_disabled", message: "live mode is disabled" } },
        },
      },
    );
    renderWithProviders(<RunnerControl />);
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByText("Stop failed")).toBeInTheDocument();
    expect(screen.getByText("live mode is disabled")).toBeInTheDocument();
    expect(screen.queryByText("Runner stopped")).not.toBeInTheDocument();
  });

  it("reports an unreadable pid file instead of claiming it was cleaned up", async () => {
    mockRunner({
      available: false,
      mode: "unknown",
      pid: null,
      started: null,
      stale: true,
      state_file: "state/dashboard.json",
      reason: "runner pid file unreadable: invalid JSON",
    });

    renderWithProviders(<RunnerControl />);

    expect(await screen.findByText("Runner state unavailable")).toBeInTheDocument();
    expect(screen.getByText("runner pid file unreadable: invalid JSON")).toBeInTheDocument();
    expect(screen.getByText("unavailable")).toBeInTheDocument();
    expect(
      screen.getByText("Runner state is unknown because the pid file is unreadable."),
    ).toBeInTheDocument();
    expect(screen.queryByText("No runner process is registered.")).not.toBeInTheDocument();
    expect(screen.queryByText("A stale pid file was found and cleaned up.")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start dry-run" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stop" })).toBeDisabled();
  });
});
