import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import { emptyRiskSnapshot, jsonResponse, renderWithProviders } from "../test/helpers";
import { RiskCentrePage } from "./RiskCentre";

function riskFetchMock(snapshot: Record<string, unknown> = emptyRiskSnapshot()) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    if (url.endsWith("/risk/emergency-close")) {
      const body = JSON.parse(String(init?.body ?? "{}"));
      return jsonResponse({
        dry_run: Boolean(body.dry_run),
        positions: 1,
        closed: body.dry_run ? 0 : 1,
        symbols: ["XAUUSD"],
        message: body.dry_run ? "DRY-RUN: no position was closed" : "closed 1 position(s)",
      });
    }
    if (url.endsWith("/risk/governor-stop")) {
      return jsonResponse({
        ok: true,
        flag: "state/emergency_stop.flg",
        note: "processed on the runner's next cycle",
        governor: emptyRiskSnapshot().governor,
      });
    }
    if (url.endsWith("/risk/governor-resume")) {
      return jsonResponse({
        ok: true,
        flag: "state/emergency_resume.flg",
        note: "processed on the runner's next cycle",
        governor: emptyRiskSnapshot().governor,
      });
    }
    if (url.endsWith("/risk")) return jsonResponse(snapshot);
    if (url.endsWith("/runner")) {
      return jsonResponse({ runner: { mode: "stopped", pid: null, started: null, stale: false } });
    }
    return jsonResponse({ error: { code: "not_found", message: "route not mocked" } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("RiskCentrePage", () => {
  it("requires the typed phrase before sending a real close-all", async () => {
    const mock = riskFetchMock();
    const user = userEvent.setup();

    renderWithProviders(
      <ToastProvider>
        <RiskCentrePage />
      </ToastProvider>,
    );

    expect(await screen.findByText("Emergency close-all")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close all positions" }));

    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Send close orders" });
    expect(confirm).toBeDisabled();

    await user.type(within(dialog).getByRole("textbox"), "CLOSE ALL");
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    await waitFor(() => {
      const call = mock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/risk/emergency-close") && init?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ dry_run: false, confirm: "CLOSE ALL" });
    });

    expect(await screen.findByText("Emergency close sent")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("requests a governor halt through the one-shot flag API", async () => {
    const mock = riskFetchMock();
    const user = userEvent.setup();

    renderWithProviders(
      <ToastProvider>
        <RiskCentrePage />
      </ToastProvider>,
    );

    await user.click(await screen.findByRole("button", { name: "Halt new entries" }));
    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Request halt" });
    expect(confirm).toBeDisabled();

    await user.type(within(dialog).getByRole("textbox"), "HALT");
    await user.click(confirm);

    await waitFor(() => {
      const call = mock.mock.calls.find(
        ([url, init]) => String(url).endsWith("/risk/governor-stop") && init?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        reason: "operator halt requested from dashboard",
      });
    });
    expect(await screen.findByText("Governor halt requested")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("does not report zero budget used when daily P/L is unknown", async () => {
    riskFetchMock({ ...emptyRiskSnapshot(), daily_pnl: null });

    renderWithProviders(
      <ToastProvider>
        <RiskCentrePage />
      </ToastProvider>,
    );

    expect(await screen.findByText("Loss budget used")).toBeInTheDocument();
    const daily = screen.getByText("Daily P/L").parentElement as HTMLElement;
    expect(within(daily).getByText("—")).toBeInTheDocument();
    expect(within(daily).getByText(/loss budget \$3,004\.49/)).toBeInTheDocument();
    const used = screen.getByText("Loss budget used").parentElement as HTMLElement;
    expect(within(used).getByText("—")).toBeInTheDocument();
    expect(within(used).queryByText("0%")).not.toBeInTheDocument();
  });

  it("shows an unknown loss budget when equity is unavailable", async () => {
    riskFetchMock({ ...emptyRiskSnapshot(), daily_loss_limit_usd: null, daily_pnl: -42.5 });

    renderWithProviders(
      <ToastProvider>
        <RiskCentrePage />
      </ToastProvider>,
    );

    expect(await screen.findByText("Loss budget used")).toBeInTheDocument();
    const daily = screen.getByText("Daily P/L").parentElement as HTMLElement;
    expect(within(daily).getByText("-42.50")).toBeInTheDocument();
    expect(within(daily).getByText(/loss budget —/)).toBeInTheDocument();
    const used = screen.getByText("Loss budget used").parentElement as HTMLElement;
    expect(within(used).getByText("—")).toBeInTheDocument();
  });

  it("reports an unreadable governor state instead of showing clear", async () => {
    const snapshot = emptyRiskSnapshot();
    riskFetchMock({
      ...snapshot,
      governor: {
        ...snapshot.governor,
        available: false,
        error: "governor state unreadable: invalid JSON",
      },
    });

    renderWithProviders(
      <ToastProvider>
        <RiskCentrePage />
      </ToastProvider>,
    );

    expect(await screen.findByText("Loss budget used")).toBeInTheDocument();
    expect(screen.getAllByText("UNAVAILABLE").length).toBeGreaterThan(0);
    expect(screen.getByText("governor state unreadable: invalid JSON")).toBeInTheDocument();
    expect(screen.queryByText("clear")).not.toBeInTheDocument();
  });
});
