import { useQuery } from "@tanstack/react-query";
import { RefreshCw, ShieldQuestion } from "lucide-react";

import { api } from "../lib/api";
import type { AIVetoStatus } from "../lib/types";
import { EM_DASH, age, num, titleCase } from "../lib/format";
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

function Tile({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: string;
}) {
  return (
    <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
      <p className="label">{label}</p>
      <p className={`mt-1 font-mono text-lg tabular-nums ${tone ?? "text-mist-100"}`}>{value}</p>
      {hint ? <p className="mt-0.5 text-[10px] text-mist-600">{hint}</p> : null}
    </div>
  );
}

function gate(ai: AIVetoStatus | undefined): { label: string; tone: "ok" | "warn" | "bad" | "idle" } {
  if (!ai?.enabled) return { label: "DISABLED", tone: "idle" };
  if (ai.loaded) return { label: "ARMED", tone: "ok" };
  return { label: "ERROR", tone: "bad" };
}

function Counter({
  label,
  value,
  source,
}: {
  label: string;
  value: number | undefined;
  source: string;
}) {
  return (
    <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
      <p className="label">{label}</p>
      <p className="mt-1 font-mono text-xl tabular-nums text-mist-100">{num(value, 0)}</p>
      <p className="mt-0.5 text-[10px] text-mist-600">{source}</p>
    </div>
  );
}

export function AiVetoPage() {
  const query = useQuery({
    queryKey: ["ai"],
    queryFn: api.ai,
    refetchInterval: 20_000,
  });

  const ai = query.data?.ai;
  const live = ai?.live;
  const liveAi = live?.ai;
  const state = gate(ai);
  const enabled = Boolean(ai?.enabled);
  const runnerCounters = Boolean(live?.available && liveAi);
  const counterSource = runnerCounters ? "from the runner snapshot" : "runner snapshot unavailable";
  const liveMissing = !live?.available && (!live?.reason || live.reason.includes("has not been written"));

  return (
    <div className="space-y-4 animate-rise">
      <SafetyBanner />

      {query.isLoading ? (
        <Panel>
          <PanelHeader title="AI veto" eyebrow="Reject-only gate" />
          <LoadingBlock label="Reading the AI veto status" />
        </Panel>
      ) : query.isError || !ai ? (
        <Panel>
          <PanelHeader title="AI veto" eyebrow="Reject-only gate" danger />
          <div className="p-4">
            <ErrorNote
              title="The AI veto status could not be read."
              detail={query.error instanceof Error ? query.error.message : "The dashboard API is unavailable."}
            />
            <button type="button" className="btn btn-ghost mt-3" onClick={() => void query.refetch()}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden />
              Retry
            </button>
          </div>
        </Panel>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-5">
            <Tile
              label="Veto gate"
              value={state.label}
              hint="reject-only · metadata-gated"
              tone={state.tone === "ok" ? "text-signal-up" : state.tone === "bad" ? "text-signal-down" : "text-mist-400"}
            />
            <Tile
              label="Evaluations"
              value={num(runnerCounters ? liveAi?.evaluations : ai.evaluations, 0)}
              hint={counterSource}
            />
            <Tile
              label="Vetoes"
              value={num(runnerCounters ? liveAi?.vetoes : ai.vetoes, 0)}
              hint="setups refused"
              tone="text-signal-down"
            />
            <Tile
              label="Allows"
              value={num(runnerCounters ? liveAi?.allows : ai.allows, 0)}
              hint="setups not refused"
              tone="text-signal-up"
            />
            <Tile
              label="Fail closed"
              value={ai.fail_closed ? "YES" : "NO"}
              hint={ai.fail_closed ? "missing artifact blocks entries" : "missing artifact permits entries"}
              tone={ai.fail_closed ? "text-signal-up" : "text-signal-warn"}
            />
          </div>

          {ai.config_error || ai.error ? (
            <ErrorNote
              title={ai.config_error ? "The AI configuration could not be read." : "The AI model is enabled but unavailable."}
              detail={ai.config_error || ai.error}
            />
          ) : null}

          <Panel>
            <PanelHeader
              title="Model gate"
              eyebrow="Configuration · out-of-sample evidence · artifact"
              action={<Badge tone={state.tone}>{state.label}</Badge>}
            />

            <div className="grid grid-cols-2 gap-x-4 gap-y-4 p-4 md:grid-cols-4">
              <KeyValue label="Enabled" value={enabled ? "yes" : "no"} />
              <KeyValue label="Loaded" value={ai.loaded ? "yes" : "no"} />
              <KeyValue label="Role" value={titleCase(ai.role) || "reject-only"} />
              <KeyValue label="Version" value={ai.version || EM_DASH} />
              <KeyValue label="Threshold" value={num(ai.threshold, 2)} />
              <KeyValue label="Min OOS AUC" value={num(ai.min_oos_auc, 2)} />
              <KeyValue label="OOS AUC" value={ai.oos?.auc === undefined ? EM_DASH : num(ai.oos.auc, 3)} />
              <KeyValue label="OOS trades" value={num(ai.oos?.trades, 0)} />
              <KeyValue label="Trained" value={ai.trained_at || EM_DASH} />
              <KeyValue label="Features" value={num(ai.feature_names?.length ?? 0, 0)} />
            </div>

            {ai.feature_names?.length ? (
              <div className="hairline px-4 py-3">
                <p className="label">Feature contract</p>
                <p className="mt-1 break-words font-mono text-[11px] text-mist-400">
                  {ai.feature_names.join(" · ")}
                </p>
              </div>
            ) : null}

            <div className="hairline grid gap-2 px-4 py-3 text-[10px] text-mist-600 md:grid-cols-2">
              <p className="truncate" title={ai.model_path}>
                model: <span className="font-mono text-mist-400">{ai.model_path}</span>
              </p>
              <p className="truncate" title={ai.metadata_path}>
                metadata: <span className="font-mono text-mist-400">{ai.metadata_path}</span>
              </p>
            </div>

            <div className="hairline px-4 py-2.5 text-[10px] text-mist-600">
              The model may only reject an already-selected setup. It cannot choose a direction, entry, stop,
              target or size, and it cannot send orders. A missing model is a normal disabled state; an enabled
              model that cannot be trusted fails closed.
            </div>
          </Panel>

          <Panel>
            <PanelHeader
              title="Live influence"
              eyebrow="Runner snapshot · counters · last verdict"
              action={
                live?.available ? (
                  <Badge tone={live.stale ? "warn" : "ok"}>
                    {live.stale ? "STALE" : "LIVE"} · {age(live.age_seconds)} old
                  </Badge>
                ) : (
                  <Badge tone="idle">NO SNAPSHOT</Badge>
                )
              }
            />

            {!live?.available ? (
              liveMissing ? (
                <EmptyState
                  icon={<ShieldQuestion className="h-6 w-6" />}
                  title="No runner snapshot yet"
                  detail={
                    live?.reason
                      ? `${live.reason}. Start the runner in dry-run to see the veto counters and the last verdict. The model status above is still read from config and metadata.`
                      : "Start the runner in dry-run to see the veto counters and the last verdict. The model status above is still read from config and metadata."
                  }
                />
              ) : (
                <div className="p-4">
                  <ErrorNote
                    title="Runner snapshot unreadable"
                    detail={live?.reason ?? "state/live.json could not be read."}
                  />
                </div>
              )
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3 p-4 md:grid-cols-4">
                  <Counter label="Evaluations" value={liveAi?.evaluations} source="runner" />
                  <Counter label="Vetoes" value={liveAi?.vetoes} source="runner" />
                  <Counter label="Allows" value={liveAi?.allows} source="runner" />
                  <KeyValue
                    label="Runner mode"
                    value={live.mode ? String(live.mode).toUpperCase() : EM_DASH}
                    tone={live.mode === "LIVE" ? "text-signal-down" : "text-mist-100"}
                  />
                </div>

                <div className="hairline grid gap-3 px-4 py-3 text-xs md:grid-cols-2">
                  <div>
                    <p className="label">Last reason</p>
                    <p className="mt-1 break-words text-mist-300">
                      {liveAi?.last_reason || ai.last_reason || "No veto decision recorded in this snapshot."}
                    </p>
                  </div>
                  <div>
                    <p className="label">V2 pipeline</p>
                    <p className="mt-1 text-mist-300">
                      {live.v2?.enabled ? "enabled" : "disabled"} · approved engines{" "}
                      {live.v2?.approved?.length ? live.v2.approved.join(", ") : "none"}
                    </p>
                  </div>
                </div>
              </>
            )}

            <div className="hairline flex items-center justify-between gap-2 px-4 py-2.5 text-[10px] text-mist-600">
              <span>
                Snapshot age {age(live?.age_seconds)} · stale after {num(ai.stale_after_seconds, 0)}s
              </span>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => void query.refetch()}
                disabled={query.isFetching}
              >
                <RefreshCw className={`h-3.5 w-3.5 ${query.isFetching ? "animate-spin" : ""}`} aria-hidden />
                Refresh
              </button>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
