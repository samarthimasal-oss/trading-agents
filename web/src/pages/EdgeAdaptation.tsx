import { useQuery } from "@tanstack/react-query";
import { BookOpenCheck, RefreshCw, ShieldCheck } from "lucide-react";

import { api } from "../lib/api";
import type {
  EdgeAdaptation,
  EdgeEvidence,
  EdgeStatusPayload,
  EdgeTrialSummary,
} from "../lib/types";
import { EM_DASH, num, titleCase } from "../lib/format";
import {
  Badge,
  EmptyState,
  ErrorNote,
  KeyValue,
  LoadingBlock,
  Panel,
  PanelHeader,
} from "../components/Panel";
import { SafetyBanner } from "../components/SafetyBanner";
import { TrialStatusPanel } from "../components/TrialStatusPanel";

type Tone = "ok" | "warn" | "bad" | "idle" | "gold";

function verdictTone(code: string | undefined): Tone {
  switch (code) {
    case "live_promoted":
    case "unknown":
      return "bad";
    case "validated_not_live":
      return "gold";
    case "no_validated_edge":
      return "warn";
    default:
      return "idle";
  }
}

function decisionTone(decision: string | null | undefined): Tone {
  switch ((decision ?? "").toLowerCase()) {
    case "pass":
      return "ok";
    case "fail":
      return "bad";
    case "pending":
      return "gold";
    default:
      return "idle";
  }
}

function RefreshButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="btn btn-ghost" onClick={onClick} disabled={busy}>
      <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden />
      Refresh
    </button>
  );
}

function numberOrDash(value: number | null | undefined, digits = 2): string {
  return typeof value === "number" && Number.isFinite(value) ? num(value, digits) : EM_DASH;
}

function textOrDash(value: string | null | undefined): string {
  return value && value.trim().length ? value : EM_DASH;
}

function boolLabel(value: boolean | null | undefined): string {
  if (value === true) return "ON";
  if (value === false) return "OFF";
  return EM_DASH;
}

function EvidencePanel({
  evidence,
  onRefresh,
  busy,
}: {
  evidence: EdgeEvidence | undefined;
  onRefresh: () => void;
  busy: boolean;
}) {
  if (!evidence?.available) {
    return (
      <Panel>
        <PanelHeader title="Pre-registered trial evidence" eyebrow="Read-only trial registry" danger />
        <div className="p-4">
          <ErrorNote
            title="Trial evidence is not readable"
            detail={evidence?.reason ?? "The trial registry did not return a readable record."}
          />
          <div className="mt-3">
            <RefreshButton onClick={onRefresh} busy={busy} />
          </div>
        </div>
      </Panel>
    );
  }

  const trials: EdgeTrialSummary[] = evidence.trials ?? [];

  return (
    <Panel>
      <PanelHeader
        title="Pre-registered trial evidence"
        eyebrow="Read-only trial registry · latest revision per trial"
        action={<RefreshButton onClick={onRefresh} busy={busy} />}
      />
      <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-4">
        <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
          <p className="label">Unique trials</p>
          <p className="mt-1 font-mono text-lg tabular-nums">{num(evidence.unique_trials, 0)}</p>
        </div>
        <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
          <p className="label">Failed</p>
          <p className="mt-1 font-mono text-lg tabular-nums text-signal-down">{num(evidence.failed, 0)}</p>
        </div>
        <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
          <p className="label">Pending</p>
          <p className="mt-1 font-mono text-lg tabular-nums text-gold-300">{num(evidence.pending, 0)}</p>
        </div>
        <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
          <p className="label">Passed</p>
          <p className="mt-1 font-mono text-lg tabular-nums text-signal-up">{num(evidence.passed, 0)}</p>
        </div>
      </div>
      {trials.length === 0 ? (
        <EmptyState
          icon={<BookOpenCheck className="h-6 w-6" aria-hidden />}
          title="No trials recorded"
          detail="Nothing has been registered in the trial registry yet."
        />
      ) : (
        <div className="overflow-x-auto border-t border-ink-700/70">
          <table className="w-full min-w-[720px] text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700/70 text-[10px] uppercase tracking-[0.14em] text-mist-600">
                <th className="px-4 py-2 font-medium">Decision</th>
                <th className="px-4 py-2 font-medium">Family</th>
                <th className="px-4 py-2 font-medium">Trial</th>
                <th className="px-4 py-2 font-medium">Symbols</th>
                <th className="px-4 py-2 font-medium">TF</th>
                <th className="px-4 py-2 font-medium">Rev</th>
                <th className="px-4 py-2 font-medium">Created</th>
              </tr>
            </thead>
            <tbody>
              {trials.map((trial) => (
                <tr key={trial.trial_id} className="border-b border-ink-800/60 last:border-b-0">
                  <td className="px-4 py-2.5 align-top">
                    <Badge tone={decisionTone(trial.decision)}>
                      {(trial.decision || "unknown").toUpperCase()}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 align-top text-mist-200">
                    {titleCase(trial.family)}
                  </td>
                  <td className="max-w-[280px] break-all px-4 py-2.5 align-top font-mono text-[10px] text-mist-400">
                    {trial.trial_id}
                  </td>
                  <td className="px-4 py-2.5 align-top text-mist-300">
                    {(trial.symbols ?? []).join(", ") || EM_DASH}
                  </td>
                  <td className="px-4 py-2.5 align-top font-mono text-mist-300">
                    {textOrDash(trial.timeframe)}
                  </td>
                  <td className="px-4 py-2.5 align-top font-mono text-mist-300">
                    {trial.revision ?? EM_DASH}
                  </td>
                  <td className="px-4 py-2.5 align-top font-mono text-[10px] text-mist-500">
                    {textOrDash(trial.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        Only allow-listed identity and decision fields are shown. Reused or spent windows are not
        evidence of an edge; a pending trial is not evidence until its pre-registered evaluation opens
        and passes every gate.
      </p>
    </Panel>
  );
}

function EnginesPanel({ engines }: { engines: EdgeStatusPayload["engines"] }) {
  if (!engines?.available) {
    return (
      <Panel>
        <PanelHeader title="Engine promotion state" eyebrow="Research versus live" danger />
        <div className="p-4">
          <ErrorNote
            title="Engine status is not readable"
            detail={engines?.reason ?? "The strategy status file did not return a readable record."}
          />
        </div>
      </Panel>
    );
  }

  return (
    <Panel>
      <PanelHeader
        title="Engine promotion state"
        eyebrow={`Research vs live${engines.updated ? ` · updated ${engines.updated}` : ""}`}
      />
      <div className="grid grid-cols-3 gap-3 p-3">
        <KeyValue label="Engines" value={num(engines.total, 0)} />
        <KeyValue
          label="Research-only"
          value={num(engines.research_only, 0)}
          tone="text-gold-300"
        />
        <KeyValue
          label="Live-promoted"
          value={num(engines.live_promoted, 0)}
          tone={engines.live_promoted ? "text-signal-down" : "text-signal-up"}
        />
      </div>
      <div className="flex flex-wrap gap-1.5 border-t border-ink-700/70 px-4 py-3">
        {(engines.engines ?? []).map((engine) => (
          <span
            key={engine.name}
            className="inline-flex items-center gap-1.5 border border-ink-700 bg-ink-950/40 px-2 py-1 font-mono text-[10px] text-mist-400"
          >
            {engine.name}
            <Badge tone={engine.live ? "bad" : "idle"}>{engine.decision.toUpperCase()}</Badge>
            <Badge tone={engine.live ? "bad" : "ok"}>{engine.live ? "LIVE" : "RESEARCH"}</Badge>
          </span>
        ))}
      </div>
    </Panel>
  );
}

function AdaptationRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-ink-800/60 py-1.5 last:border-b-0">
      <span className="text-[11px] text-mist-500">{label}</span>
      <span className="text-right font-mono text-[11px] text-mist-200">{value}</span>
    </div>
  );
}

function AdaptationPanel({
  adaptation,
  onRefresh,
  busy,
}: {
  adaptation: EdgeAdaptation | undefined;
  onRefresh: () => void;
  busy: boolean;
}) {
  if (!adaptation?.available) {
    return (
      <Panel>
        <PanelHeader title="Current adaptation settings" eyebrow="Allow-listed config summary" danger />
        <div className="p-4">
          <ErrorNote
            title="Adaptation settings are not readable"
            detail={
              adaptation?.reason ?? "config.json did not return a readable allow-listed summary."
            }
          />
          <div className="mt-3">
            <RefreshButton onClick={onRefresh} busy={busy} />
          </div>
        </div>
      </Panel>
    );
  }

  const signal = adaptation.signal ?? {};
  const risk = adaptation.risk ?? {};
  const management = adaptation.management ?? {};
  const guards = adaptation.guards ?? {};
  const weights = signal.weights ?? {};
  const hours = risk.trading_hours_utc;

  return (
    <Panel>
      <PanelHeader
        title="Current adaptation settings"
        eyebrow="Allow-listed config summary · no secrets"
        action={<RefreshButton onClick={onRefresh} busy={busy} />}
      />
      <div className="flex items-start gap-2 border-b border-ink-700/70 bg-ink-950/40 px-4 py-3 text-[11px] leading-relaxed text-mist-400">
        <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
        <p>{adaptation.note ?? "No adaptation note is available."}</p>
      </div>
      <div className="grid gap-4 p-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="min-w-0">
          <p className="eyebrow mb-2">Signal</p>
          <AdaptationRow label="Model" value={textOrDash(signal.model)} />
          <AdaptationRow label="Consensus threshold" value={numberOrDash(signal.consensus_threshold)} />
          <AdaptationRow label="EMA fast / slow" value={`${numberOrDash(signal.ema_fast, 0)} / ${numberOrDash(signal.ema_slow, 0)}`} />
          <AdaptationRow label="ATR period" value={numberOrDash(signal.atr_period, 0)} />
          <AdaptationRow label="Kronos" value={boolLabel(signal.kronos_enabled)} />
          <AdaptationRow
            label="Kronos timeframes"
            value={(signal.kronos_timeframes ?? []).join(", ") || EM_DASH}
          />
          <AdaptationRow label="Kronos runs / min agree" value={`${numberOrDash(signal.kronos_runs, 0)} / ${numberOrDash(signal.kronos_min_agreement)}`} />
          <AdaptationRow label="News filter" value={boolLabel(signal.news_filter_enabled)} />
          <AdaptationRow
            label="News window (min before / after)"
            value={`${numberOrDash(signal.news_window_before_min, 0)} / ${numberOrDash(signal.news_window_after_min, 0)}`}
          />
          <AdaptationRow label="News min impact" value={textOrDash(signal.news_min_impact)} />
          <div className="mt-2 border-t border-ink-800/60 pt-2">
            <p className="label mb-1">Weights</p>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(weights).map(([name, value]) => (
                <span
                  key={name}
                  className="border border-ink-700 bg-ink-950/40 px-1.5 py-0.5 font-mono text-[10px] text-mist-300"
                >
                  {name} {numberOrDash(value, 2)}
                </span>
              ))}
            </div>
          </div>
        </div>

        <div className="min-w-0">
          <p className="eyebrow mb-2">Risk</p>
          <AdaptationRow label="Risk per trade" value={risk.risk_per_trade_pct === null || risk.risk_per_trade_pct === undefined ? EM_DASH : `${num(risk.risk_per_trade_pct, 2)}%`} />
          <AdaptationRow label="Max notional leverage" value={numberOrDash(risk.max_leverage, 1)} />
          <AdaptationRow label="Max positions" value={numberOrDash(risk.max_positions, 0)} />
          <AdaptationRow label="Max per symbol" value={numberOrDash(risk.max_same_symbol, 0)} />
          <AdaptationRow label="Daily loss limit" value={risk.daily_loss_limit_pct === null || risk.daily_loss_limit_pct === undefined ? EM_DASH : `${num(risk.daily_loss_limit_pct, 1)}%`} />
          <AdaptationRow label="Max drawdown" value={risk.max_drawdown_pct === null || risk.max_drawdown_pct === undefined ? EM_DASH : `${num(risk.max_drawdown_pct, 1)}%`} />
          <AdaptationRow label="Max spread (pts)" value={numberOrDash(risk.max_spread_points, 0)} />
          <AdaptationRow label="XAUUSD max spread (pts)" value={numberOrDash(risk.xauusd_max_spread_points, 0)} />
          <AdaptationRow
            label="Trading hours UTC"
            value={Array.isArray(hours) && hours.length === 2 ? `${hours[0]}:00 – ${hours[1]}:00` : EM_DASH}
          />
        </div>

        <div className="min-w-0">
          <p className="eyebrow mb-2">Management</p>
          <AdaptationRow label="Stop (ATR)" value={numberOrDash(management.stop_atr, 2)} />
          <AdaptationRow label="Target (ATR)" value={numberOrDash(management.target_atr, 2)} />
          <AdaptationRow label="Breakeven (ATR)" value={numberOrDash(management.breakeven_atr, 2)} />
          <AdaptationRow label="Trailing (ATR)" value={numberOrDash(management.trailing_atr, 2)} />
          <AdaptationRow label="Trailing step (ATR)" value={numberOrDash(management.trailing_step_atr, 2)} />
          <AdaptationRow label="Partial close" value={boolLabel(management.partial_close_enabled)} />
          <AdaptationRow label="Partial at R / percent" value={`${numberOrDash(management.partial_close_at_r, 2)}R / ${numberOrDash(management.partial_close_pct, 0)}%`} />
          <AdaptationRow label="Time stop (min)" value={numberOrDash(management.time_stop_minutes, 0)} />
          <AdaptationRow label="Dead-market ATR ratio" value={numberOrDash(management.dead_market_atr_ratio, 2)} />
          <AdaptationRow label="Same-symbol cooldown (s)" value={numberOrDash(management.same_symbol_cooldown_seconds, 0)} />
        </div>

        <div className="min-w-0">
          <p className="eyebrow mb-2">Guards</p>
          <AdaptationRow label="AI veto" value={boolLabel(guards.ai_veto_enabled)} />
          <AdaptationRow label="AI veto role" value={textOrDash(guards.ai_veto_role)} />
          <AdaptationRow label="V2 pipeline live" value={boolLabel(guards.v2_pipeline_enabled)} />
          <AdaptationRow label="EA allow live" value={boolLabel(guards.ea_allow_live)} />
          <AdaptationRow label="Require LLM approval" value={boolLabel(guards.require_llm_approval)} />
          <AdaptationRow label="Funded trial id" value={textOrDash(guards.funded_trial_id)} />
          <p className="mt-3 text-[10px] leading-relaxed text-mist-600">
            Guards adapt exposure to account and market state. The AI veto can only reject an entry;
            no guard or setting can promote a strategy or enable live trading.
          </p>
        </div>
      </div>
    </Panel>
  );
}

export function EdgeAdaptationPage() {
  const query = useQuery({
    queryKey: ["edge-status"],
    queryFn: api.edgeStatus,
    refetchInterval: 60_000,
  });
  const refresh = () => void query.refetch();

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        <SafetyBanner />
        <Panel>
          <PanelHeader title="Edge & Adaptation" eyebrow="Evidence" />
          <LoadingBlock label="Reading the trial evidence and adaptation settings" />
        </Panel>
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        <SafetyBanner />
        <Panel>
          <PanelHeader title="Edge & Adaptation" eyebrow="Evidence" danger />
          <div className="p-4">
            <ErrorNote
              title="Could not read edge status"
              detail={
                query.error instanceof Error
                  ? query.error.message
                  : "The dashboard API did not answer."
              }
            />
            <div className="mt-3">
              <RefreshButton onClick={refresh} busy={query.isFetching} />
            </div>
          </div>
        </Panel>
      </div>
    );
  }

  const payload = query.data;

  if (!payload.available) {
    return (
      <div className="space-y-4">
        <SafetyBanner />
        <Panel>
          <PanelHeader title="Edge & Adaptation" eyebrow="Evidence" danger />
          <div className="p-4">
            <ErrorNote
              title="Edge status is not readable"
              detail={payload.reason ?? "The edge status service did not return a readable record."}
            />
            <div className="mt-3">
              <RefreshButton onClick={refresh} busy={query.isFetching} />
            </div>
          </div>
        </Panel>
      </div>
    );
  }

  const verdict = payload.verdict;
  const asOf = payload.as_of_utc ?? EM_DASH;

  return (
    <div className="space-y-4">
      <SafetyBanner />
      <Panel>
        <PanelHeader
          title="Edge verdict"
          eyebrow={`Evidence first · as of ${asOf} UTC`}
          action={
            <div className="flex flex-wrap items-center justify-end gap-1.5">
              <Badge tone={verdictTone(verdict?.code)}>
                {(verdict?.label ?? "EVIDENCE UNAVAILABLE").toUpperCase()}
              </Badge>
              <RefreshButton onClick={refresh} busy={query.isFetching} />
            </div>
          }
        />
        <div className="p-4">
          <p className="text-sm leading-relaxed text-mist-200">
            {verdict?.detail ?? "No verdict is available."}
          </p>
          <p className="mt-2 text-[11px] leading-relaxed text-mist-500">
            A pre-registered forward trial on untouched bars after costs is the only evidence that
            can pass. Even a passing trial never turns on live trading automatically.
          </p>
        </div>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <EvidencePanel
          evidence={payload.evidence}
          onRefresh={refresh}
          busy={query.isFetching}
        />
        <div className="space-y-4">
          <EnginesPanel engines={payload.engines} />
          <TrialStatusPanel />
        </div>
      </div>

      <AdaptationPanel
        adaptation={payload.adaptation}
        onRefresh={refresh}
        busy={query.isFetching}
      />
    </div>
  );
}
