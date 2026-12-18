import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SettingsPage } from "./Settings";
import { jsonResponse, renderWithProviders } from "../test/helpers";

function settingsPayload(overrides: Record<string, unknown> = {}) {
  return {
    settings: {
      trading: {
        symbol: "XAUUSD",
        symbols: ["XAUUSD", "EURUSD"],
        timeframe: "M15",
        close_on_opposite: true,
      },
      risk: { max_positions: 2, risk_percent_per_trade: 0.5 },
      mt5: {
        login: 0,
        server: "",
        terminal_path: "C:\\Program Files\\MetaTrader 5\\terminal64.exe",
        password_present: true,
      },
      kronos: { enabled: true, ensemble_runs: 3 },
      news: { enabled: true, window_before_min: 10, window_after_min: 10 },
      telegram: { enabled: false, bot_token_present: false, chat_id: 0 },
      ea: { enabled: false, host: "127.0.0.1", port: 8765, allow_live: false, token_present: true },
      strategies: {},
      ...overrides,
    },
    meta: {
      config_path: "C:\\repo\\config.json",
      restart_required: true,
      secrets: "redacted",
    },
  };
}

const SYSTEM_INFO = {
  python: "3.12.7",
  platform: "Windows-11",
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

function mockApi({
  runner = { mode: "stopped", pid: null, started: null, stale: false },
  saved,
  patchError,
}: {
  runner?: Record<string, unknown>;
  saved?: (body: Record<string, unknown>) => Record<string, unknown>;
  patchError?: { status: number; body: unknown };
} = {}) {
  let current = settingsPayload();
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url.endsWith("/settings") && init?.method === "PATCH") {
      if (patchError) return jsonResponse(patchError.body, patchError.status);
      const patch = JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
      current = (saved ? saved(patch) : current) as typeof current;
      return jsonResponse(current);
    }
    if (url.endsWith("/settings")) return jsonResponse(current);
    if (url.endsWith("/runner")) return jsonResponse({ runner });
    if (url.endsWith("/system/info")) return jsonResponse(SYSTEM_INFO);
    return jsonResponse({ error: { code: "not_found", message: `no mock for ${url}` } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return calls;
}

describe("SettingsPage", () => {
  it("patches only changed allow-listed fields and never renders secrets", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      saved: (patch) => {
        const base = settingsPayload();
        const trading = { ...base.settings.trading };
        const kronos = { ...base.settings.kronos };
        if ("trading.symbols" in patch) trading.symbols = patch["trading.symbols"] as string[];
        if ("trading.timeframe" in patch) trading.timeframe = patch["trading.timeframe"] as string;
        if ("kronos.enabled" in patch) kronos.enabled = Boolean(patch["kronos.enabled"]);
        if ("kronos.ensemble_runs" in patch) kronos.ensemble_runs = Number(patch["kronos.ensemble_runs"]);
        return settingsPayload({ trading, kronos });
      },
    });

    renderWithProviders(<SettingsPage />);

    const save = await screen.findByRole("button", { name: "Save changes" });
    expect(save).toBeDisabled();
    expect(screen.getByText("in sync")).toBeInTheDocument();
    expect(screen.getByText("stored")).toBeInTheDocument();
    expect(screen.getByText("PAPER")).toBeInTheDocument();

    const symbols = screen.getByRole("textbox", { name: /Symbols/ });
    await user.clear(symbols);
    await user.type(symbols, "XAUUSD, eurusd, gbpusd");
    await user.selectOptions(screen.getByRole("combobox", { name: /Signal timeframe/ }), "H1");
    await user.click(screen.getByRole("checkbox", { name: /Kronos enabled/ }));
    const runs = screen.getByRole("spinbutton", { name: /Kronos ensemble runs/ });
    await user.clear(runs);
    await user.type(runs, "5");

    expect(screen.getByText("4 changed")).toBeInTheDocument();
    expect(save).toBeEnabled();
    await user.click(save);

    await waitFor(() => {
      const call = calls.find(
        (entry) => entry.url.endsWith("/settings") && entry.init?.method === "PATCH",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.init?.body))).toEqual({
        "trading.symbols": ["XAUUSD", "EURUSD", "GBPUSD"],
        "trading.timeframe": "H1",
        "kronos.enabled": false,
        "kronos.ensemble_runs": 5,
      });
    });

    expect(await screen.findByText("Configuration saved")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    });
    expect(screen.getByText("in sync")).toBeInTheDocument();

    expect(screen.getByText("Runtime")).toBeInTheDocument();
    expect(await screen.findByText("3.12.7")).toBeInTheDocument();
    expect(screen.getByText("C:\\repo\\state\\dashboard.sqlite")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/password\s*[:=]/i);
  });

  it("locks editing and explains why while the runner is active", async () => {
    mockApi({
      runner: { mode: "DRY-RUN", pid: 26968, started: 1797625000, stale: false },
    });

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText("RUNNER ACTIVE")).toBeInTheDocument();
    expect(screen.getByText("Runner PID 26968 is active. Stop it to edit settings.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /Symbols/ })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: /Signal timeframe/ })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: /Kronos enabled/ })).toBeDisabled();
    expect(screen.getByRole("spinbutton", { name: /Kronos ensemble runs/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("surfaces a rejected save without claiming success", async () => {
    const user = userEvent.setup();
    mockApi({
      patchError: {
        status: 422,
        body: {
          error: {
            code: "validation_error",
            message: "configuration failed validation",
            detail: ["risk.max_positions: must be between 1 and 20"],
          },
        },
      },
    });

    renderWithProviders(<SettingsPage />);

    const timeframe = await screen.findByRole("combobox", { name: /Signal timeframe/ });
    await user.selectOptions(timeframe, "M5");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Configuration rejected")).toBeInTheDocument();
    expect(screen.queryByText("Configuration saved")).not.toBeInTheDocument();
    expect(screen.getByText("1 changed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
  });

  it("shows an explicit config error instead of an empty form", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).endsWith("/settings")) {
          return jsonResponse(
            { error: { code: "config_unavailable", message: "config.json could not be read" } },
            503,
          );
        }
        return jsonResponse({ runner: { mode: "stopped", pid: null, started: null } });
      }),
    );

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText("Could not read config.json")).toBeInTheDocument();
    expect(screen.getByText("config.json could not be read")).toBeInTheDocument();
  });
});
