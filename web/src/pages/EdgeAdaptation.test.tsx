import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { EdgeAdaptationPage } from "./EdgeAdaptation";
import { jsonResponse, renderWithProviders } from "../test/helpers";

const TRIAL_STATUS = {
  available: true,
  source: "scripts.legacy_london_tp4 status",
  as_of_utc: "2026-12-20 10:00:00",
  trial_id: "trial-pending",
  registered: true,
  decision: "pending",
  source_digest_matches: true,
  cutoff_utc: "2026-12-16 23:59:00",
  earliest_evaluation_utc: "2027-01-27 23:59:00",
  evaluation_open: false,
  cache_tag: "trial1",
  bar_cache_exists: true,
  signal_cache_exists: true,
  fresh_bars: 171,
  cache_period: ["2026-12-17 00:00:00", "2026-12-18 20:30:00"],
};

function edgePayload(overrides: Record<string, unknown> = {}) {
  return {
    available: true,
    as_of_utc: "2026-12-20 10:00:00",
    verdict: {
      code: "no_validated_edge",
      label: "NO VALIDATED EDGE",
      state: "none",
      live: false,
      detail:
        "All evaluated pre-registered trials have failed after costs (5 failed). 1 pending trial remains locked and is not evidence until its evaluation opens.",
    },
    evidence: {
      available: true,
      source: "research/trials/trials.jsonl",
      unique_trials: 3,
      failed: 2,
      pending: 1,
      passed: 0,
      other: 0,
      trials: [
        {
          trial_id: "trial-pending",
          family: "legacy_london_tp4",
          timeframe: "M15",
          symbols: ["XAUUSD"],
          decision: "pending",
          revision: 1,
          period: ["2026-12-16 23:59:00", "2027-01-27 23:59:00"],
          created_at: "2026-12-16T10:50:00Z",
        },
        {
          trial_id: "trial-multi",
          family: "xauusd_htf_smc",
          timeframe: "M15",
          symbols: ["XAUUSD"],
          decision: "fail",
          revision: 2,
          period: ["2026-10-01 00:00:00", "2026-11-01 00:00:00"],
          created_at: "2026-12-14T12:44:30Z",
        },
      ],
    },
    engines: {
      available: true,
      source: "research/strategy_status.json",
      updated: "2026-12-12",
      total: 2,
      live_promoted: 0,
      research_only: 2,
      engines: [
        { name: "trend", decision: "research", live: false },
        { name: "smc", decision: "research", live: false },
      ],
    },
    adaptation: {
      available: true,
      source: "config.json",
      note: "Weights and guards adapt entries and sizing to current volatility, spread, session and account state. Weights are static; there is no online learning or automatic promotion.",
      signal: {
        model: "weighted consensus + Kronos",
        consensus_threshold: 0.3,
        weights: { trend: 1.1, kronos: 1.1 },
        ema_fast: 12,
        ema_slow: 34,
        atr_period: 14,
        kronos_enabled: true,
        kronos_timeframes: ["H1", "H4", "D1"],
        kronos_runs: 3,
        kronos_min_agreement: 0.6,
        news_filter_enabled: true,
        news_window_before_min: 10,
        news_window_after_min: 10,
        news_min_impact: "High",
      },
      risk: {
        risk_per_trade_pct: 0.5,
        max_leverage: 2.5,
        max_positions: 2,
        max_same_symbol: 1,
        daily_loss_limit_pct: 3,
        max_drawdown_pct: 15,
        max_spread_points: 40,
        xauusd_max_spread_points: 80,
        trading_hours_utc: [7, 16],
      },
      management: {
        stop_atr: 1.5,
        target_atr: 3,
        breakeven_atr: 1,
        trailing_atr: 1,
        trailing_step_atr: 0.25,
        partial_close_enabled: true,
        partial_close_at_r: 1,
        partial_close_pct: 50,
        time_stop_minutes: 0,
        dead_market_atr_ratio: 0.62,
        same_symbol_cooldown_seconds: 300,
      },
      guards: {
        ai_veto_enabled: false,
        ai_veto_role: "reject-only",
        v2_pipeline_enabled: false,
        ea_allow_live: false,
        require_llm_approval: false,
        funded_trial_id: null,
      },
    },
    trial: TRIAL_STATUS,
    ...overrides,
  };
}

function mockRoutes(edge: unknown, trial: unknown = TRIAL_STATUS) {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/trial/status")) return jsonResponse(trial);
    return jsonResponse(edge);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("EdgeAdaptationPage", () => {
  it("shows the verdict, latest-revision evidence, research-only engines and adaptation settings", async () => {
    const mock = mockRoutes(edgePayload());

    renderWithProviders(<EdgeAdaptationPage />);

    expect(await screen.findByRole("heading", { name: "Edge verdict" })).toBeInTheDocument();
    expect(screen.getAllByText("NO VALIDATED EDGE").length).toBeGreaterThan(0);
    expect(screen.getByText(/5 failed\).*1 pending trial remains locked/i)).toBeInTheDocument();
    expect(screen.getByText("Pre-registered trial evidence")).toBeInTheDocument();
    expect(screen.getAllByText("Legacy London Tp4").length).toBeGreaterThan(0);
    expect(screen.getAllByText("PENDING").length).toBeGreaterThan(0);
    expect(screen.getAllByText("FAIL").length).toBeGreaterThan(0);
    expect(screen.getByText("Engine promotion state")).toBeInTheDocument();
    expect(screen.getByText("Research-only")).toBeInTheDocument();
    expect(screen.getByText("Live-promoted")).toBeInTheDocument();
    expect(screen.getAllByText("RESEARCH").length).toBeGreaterThan(0);
    expect(screen.getByText("Forward trial")).toBeInTheDocument();
    expect(await screen.findByText("DIGEST MATCHED")).toBeInTheDocument();
    expect(screen.getByText("EVALUATION LOCKED")).toBeInTheDocument();
    expect(screen.getByText("Current adaptation settings")).toBeInTheDocument();
    expect(screen.getByText("reject-only")).toBeInTheDocument();
    expect(screen.getByText("XAUUSD max spread (pts)")).toBeInTheDocument();
    expect(screen.getByText("7:00 – 16:00")).toBeInTheDocument();
    expect(mock.mock.calls.some((call) => String(call[0]).includes("/edge/status"))).toBe(true);
  });

  it("keeps the page readable and reports each unreadable section honestly", async () => {
    mockRoutes(
      edgePayload({
        verdict: {
          code: "unknown",
          label: "EVIDENCE UNAVAILABLE",
          state: "unknown",
          live: null,
          detail: "trial registry line 2 is not valid JSON.",
        },
        evidence: {
          available: false,
          source: "research/trials/trials.jsonl",
          reason: "trial registry line 2 is not valid JSON",
        },
        engines: {
          available: false,
          source: "research/strategy_status.json",
          reason: "the strategy status file is not an object",
        },
        adaptation: {
          available: false,
          source: "config.json",
          reason: "config.json could not be read",
        },
      }),
    );

    renderWithProviders(<EdgeAdaptationPage />);

    expect(await screen.findByText("Trial evidence is not readable")).toBeInTheDocument();
    expect(screen.getAllByText(/line 2 is not valid JSON/).length).toBeGreaterThan(0);
    expect(screen.getByText("Engine status is not readable")).toBeInTheDocument();
    expect(screen.getByText("the strategy status file is not an object")).toBeInTheDocument();
    expect(screen.getByText("Adaptation settings are not readable")).toBeInTheDocument();
    expect(screen.getByText("config.json could not be read")).toBeInTheDocument();
    expect(screen.queryByText("NO VALIDATED EDGE")).not.toBeInTheDocument();
  });

  it("reports an unavailable service without inventing a verdict", async () => {
    mockRoutes({ available: false, reason: "edge status unavailable: disk I/O error" });

    renderWithProviders(<EdgeAdaptationPage />);

    expect(await screen.findByText("Edge status is not readable")).toBeInTheDocument();
    expect(screen.getByText(/disk I\/O error/)).toBeInTheDocument();
    expect(screen.queryByText("NO VALIDATED EDGE")).not.toBeInTheDocument();
  });

  it("surfaces a transport error with a refresh affordance", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ error: { code: "internal_error", message: "edge exploded" } }, 500)),
    );

    renderWithProviders(<EdgeAdaptationPage />);

    expect(await screen.findByText("Could not read edge status")).toBeInTheDocument();
    expect(screen.getByText("edge exploded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });
});
