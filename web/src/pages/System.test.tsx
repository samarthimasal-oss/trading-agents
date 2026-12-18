import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SystemPage } from "./System";
import { jsonResponse, renderWithProviders } from "../test/helpers";

const HEALTH = {
  status: "degraded",
  ts: 1797625500,
  uptime_seconds: 133.2,
  checks: {
    database: { ok: true },
    mt5: { ok: true, detail: "connected to login 5057915388" },
    bridge: { listening: false, host: "127.0.0.1", port: 8765, detail: "timed out" },
    runner: {
      ok: true,
      mode: "dry-run",
      pid: 26968,
      config: "config.paper-candidate.json",
    },
    token: { ok: true, required: false },
    config: { ok: true, path: "C:\\repo\\config.json" },
  },
};

const INFO = {
  python: "3.12.7",
  platform: "Windows-11-10.0.26100-SP0",
  auth_required: false,
  root: "C:\\repo",
  config_path: "C:\\repo\\config.json",
  database: "C:\\repo\\state\\dashboard.sqlite",
  token_file: "C:\\repo\\state\\dashboard_token.txt",
  bridge: { host: "127.0.0.1", port: 8765 },
  ws_interval: 2,
  static_dir: "C:\\repo\\web\\dist",
  time: 1797625500,
};

function logPayload(lines: number) {
  return {
    files: [
      {
        path: "C:\\repo\\state\\run.log",
        name: "run.log",
        available: true,
        lines: lines === 250 ? ["line-a", "line-b", "line-c"] : ["13:00 INFO runner started", "13:01 INFO dry-run plan"],
        size_bytes: 2048,
        modified: 1797625000,
      },
      {
        path: "C:\\repo\\state\\dashboard.err.log",
        name: "dashboard.err.log",
        available: true,
        lines: ["INFO: Uvicorn running on http://127.0.0.1:8766"],
        size_bytes: 512,
        modified: 1797625000,
      },
      {
        path: "C:\\repo\\state\\watchdog.log",
        name: "watchdog.log",
        available: false,
        lines: [],
      },
    ],
    requested_lines: lines,
  };
}

function mockApi() {
  const calls: string[] = [];
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    if (url.endsWith("/health")) return jsonResponse(HEALTH);
    if (url.endsWith("/system/info")) return jsonResponse(INFO);
    if (url.includes("/system/logs")) {
      const parsed = new URL(url, "http://localhost");
      const lines = Number(parsed.searchParams.get("lines") ?? "100");
      return jsonResponse(logPayload(lines));
    }
    return jsonResponse({ error: { code: "not_found", message: `no mock for ${url}` } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return calls;
}

describe("SystemPage", () => {
  it("renders health checks, runtime paths and the selected log tail", async () => {
    const calls = mockApi();

    renderWithProviders(<SystemPage />);

    expect((await screen.findAllByText("DEGRADED")).length).toBeGreaterThan(0);
    expect(screen.getByText("5/6")).toBeInTheDocument();
    expect(screen.getByText("MT5")).toBeInTheDocument();
    expect(screen.getByText("connected to login 5057915388")).toBeInTheDocument();
    expect(screen.getAllByText("Bridge").length).toBeGreaterThan(0);
    expect(screen.getByText("timed out · 127.0.0.1:8765")).toBeInTheDocument();
    expect(screen.getByText("dry-run · pid 26968 · config.paper-candidate.json")).toBeInTheDocument();

    expect(await screen.findByText("3.12.7")).toBeInTheDocument();
    expect(screen.getByText("local requests (no token)")).toBeInTheDocument();
    expect(screen.getByText("C:\\repo\\state\\dashboard.sqlite")).toBeInTheDocument();

    const logView = await screen.findByLabelText("Log lines from run.log");
    expect(logView).toHaveTextContent("13:00 INFO runner started");
    expect(logView).toHaveTextContent("13:01 INFO dry-run plan");
    expect(screen.getByText(/2\.0 KB/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /dashboard\.err\.log/ }));
    expect(await screen.findByLabelText("Log lines from dashboard.err.log")).toHaveTextContent(
      "INFO: Uvicorn running on http://127.0.0.1:8766",
    );

    await userEvent.click(screen.getByRole("button", { name: /watchdog\.log/ }));
    expect(await screen.findByText("Log file is not available yet")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Log lines"), "250");
    await waitFor(() => {
      expect(calls.some((url) => url.includes("/system/logs?lines=250"))).toBe(true);
    });
    const runTab = await screen.findByRole("button", { name: /run\.log/ });
    await userEvent.click(runTab);
    await waitFor(() => {
      expect(screen.getByLabelText("Log lines from run.log")).toHaveTextContent("line-a");
    });
  });

  it("shows empty and error states without inventing data", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/health")) return jsonResponse(HEALTH);
        if (url.endsWith("/system/info")) return jsonResponse(INFO);
        return jsonResponse({ files: [], requested_lines: 100 });
      }),
    );

    const { unmount } = renderWithProviders(<SystemPage />);
    expect(await screen.findByText("No log files configured")).toBeInTheDocument();
    unmount();

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({ error: { code: "internal_error", message: "api offline" } }, 500),
      ),
    );

    renderWithProviders(<SystemPage />);
    expect(await screen.findByText("Health check unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Runtime info unavailable")).toBeInTheDocument();
    expect(await screen.findByText("Log files unavailable")).toBeInTheDocument();
    expect(screen.getAllByText("api offline").length).toBeGreaterThan(0);
  });
});
