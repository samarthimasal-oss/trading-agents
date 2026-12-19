import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { jsonResponse, renderWithProviders } from "../test/helpers";
import { AiVetoPage } from "./AiVeto";

const BASE = {
  enabled: false,
  loaded: false,
  model_path: "C:/repo/models/ai_veto.joblib",
  metadata_path: "C:/repo/models/ai_veto.json",
  version: "",
  threshold: 0.55,
  fail_closed: true,
  min_oos_auc: 0.55,
  oos: {},
  error: "",
  evaluations: 0,
  vetoes: 0,
  allows: 0,
  last_reason: "",
  role: "reject-only",
  config_error: "",
  stale_after_seconds: 300,
  live: {
    available: false,
    mode: null,
    ts: null,
    age_seconds: null,
    stale: true,
    ai: null,
    v2: null,
  },
};

function aiFetchMock(payload: unknown) {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    if (url.includes("/ai")) return jsonResponse(payload);
    return jsonResponse({ error: { code: "not_found", message: "route not mocked" } }, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("AiVetoPage", () => {
  it("shows a clearly disabled veto with no runner snapshot", async () => {
    aiFetchMock({ ai: BASE });
    renderWithProviders(<AiVetoPage />);

    expect(await screen.findByText("Model gate")).toBeInTheDocument();
    expect(screen.getAllByText("DISABLED").length).toBeGreaterThan(0);
    expect(screen.getByText("Reject-Only")).toBeInTheDocument();
    expect(screen.getByText("No runner snapshot yet")).toBeInTheDocument();
    expect(screen.getByText("reject-only · metadata-gated")).toBeInTheDocument();
  });

  it("shows the metadata gate and the runner's live counters", async () => {
    aiFetchMock({
      ai: {
        ...BASE,
        enabled: true,
        loaded: true,
        version: "xauusd-veto-2026-12-12",
        threshold: 0.58,
        oos: { auc: 0.62, trades: 400 },
        trained_at: "2026-12-01T00:00:00Z",
        feature_names: ["atr_ratio", "adx"],
        live: {
          available: true,
          mode: "dry-run",
          ts: 1000,
          age_seconds: 12,
          stale: false,
          ai: {
            evaluations: 7,
            vetoes: 2,
            allows: 5,
            last_reason: "probability below threshold",
          },
          v2: { enabled: true, approved: [] },
        },
      },
    });
    renderWithProviders(<AiVetoPage />);

    expect((await screen.findAllByText("ARMED")).length).toBeGreaterThan(0);
    expect(screen.getByText("xauusd-veto-2026-12-12")).toBeInTheDocument();
    expect(screen.getByText("0.620")).toBeInTheDocument();
    expect(screen.getByText("400")).toBeInTheDocument();
    expect(screen.getByText("probability below threshold")).toBeInTheDocument();
    expect(screen.getByText("atr_ratio · adx")).toBeInTheDocument();
    expect(screen.getByText("DRY-RUN")).toBeInTheDocument();
    expect(screen.getByText(/approved engines\s+none/)).toBeInTheDocument();
    expect(screen.getByText(/12s old/)).toBeInTheDocument();
  });

  it("explains an unreadable runner snapshot instead of claiming the runner is absent", async () => {
    aiFetchMock({
      ai: {
        ...BASE,
        live: {
          ...BASE.live,
          available: false,
          reason: "live board unreadable: invalid JSON",
        },
      },
    });
    renderWithProviders(<AiVetoPage />);

    expect(await screen.findByText("Runner snapshot unreadable")).toBeInTheDocument();
    expect(screen.getByText("live board unreadable: invalid JSON")).toBeInTheDocument();
    expect(screen.queryByText("No runner snapshot yet")).not.toBeInTheDocument();
  });
});
