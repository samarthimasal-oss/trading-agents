import { useQuery } from "@tanstack/react-query";
import { Flag, RefreshCw } from "lucide-react";

import { api } from "../lib/api";
import type { TrialStatusPayload } from "../lib/types";
import { EM_DASH, num } from "../lib/format";
import { Badge, EmptyState, ErrorNote, LoadingBlock, Panel, PanelHeader } from "./Panel";

function decisionTone(decision: string | null | undefined): "ok" | "warn" | "bad" | "gold" | "idle" {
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

function DecisionBadge({ decision }: { decision: string | null | undefined }) {
  const value = decision && decision.length ? decision.toUpperCase() : "UNKNOWN";
  return <Badge tone={decisionTone(decision)}>{value}</Badge>;
}

function StatusTile({
  label,
  value,
  tone,
  hint,
}: {
  label: string;
  value: string;
  tone?: string;
  hint?: string;
}) {
  return (
    <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
      <p className="label">{label}</p>
      <p className={`mt-1 font-mono text-lg tabular-nums ${tone ?? "text-mist-100"}`}>{value}</p>
      {hint ? <p className="mt-0.5 text-[10px] text-mist-600">{hint}</p> : null}
    </div>
  );
}

function RefreshButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="btn btn-ghost" onClick={onClick} disabled={busy}>
      <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden />
      Refresh
    </button>
  );
}

function HeaderAction({
  payload,
  onRefresh,
  busy,
}: {
  payload: TrialStatusPayload;
  onRefresh: () => void;
  busy: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-1.5">
      <DecisionBadge decision={payload.decision} />
      <Badge tone={payload.source_digest_matches ? "ok" : "bad"}>
        {payload.source_digest_matches ? "DIGEST MATCHED" : "DIGEST DRIFT"}
      </Badge>
      <Badge tone={payload.evaluation_open ? "gold" : "idle"}>
        {payload.evaluation_open ? "EVALUATION OPEN" : "EVALUATION LOCKED"}
      </Badge>
      <RefreshButton onClick={onRefresh} busy={busy} />
    </div>
  );
}

export function TrialStatusPanel() {
  const query = useQuery({
    queryKey: ["trial-status"],
    queryFn: api.trialStatus,
    refetchInterval: 60_000,
  });
  const refresh = () => void query.refetch();

  if (query.isLoading) {
    return (
      <Panel>
        <PanelHeader title="Forward trial" eyebrow="Pre-registered · operational coverage only" />
        <LoadingBlock label="Reading the pre-registered trial status" />
      </Panel>
    );
  }

  if (query.isError || !query.data) {
    return (
      <Panel>
        <PanelHeader title="Forward trial" eyebrow="Pre-registered · operational coverage only" danger />
        <div className="p-4">
          <ErrorNote
            title="Could not read the forward trial status"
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
    );
  }

  const payload = query.data;

  if (!payload.available) {
    return (
      <Panel>
        <PanelHeader title="Forward trial" eyebrow="Pre-registered · operational coverage only" danger />
        <div className="p-4">
          <ErrorNote
            title="Forward trial status is not readable"
            detail={payload.reason ?? "The trial registry or coverage cache could not be read."}
          />
          <div className="mt-3">
            <RefreshButton onClick={refresh} busy={query.isFetching} />
          </div>
        </div>
      </Panel>
    );
  }

  const decision = (payload.decision ?? "unknown").toLowerCase();
  const decisionText = decision.toUpperCase();
  const fresh = typeof payload.fresh_bars === "number" ? num(payload.fresh_bars, 0) : EM_DASH;
  const period = Array.isArray(payload.cache_period) && payload.cache_period.length >= 2
    ? payload.cache_period
    : null;
  const noBars = payload.bar_cache_exists === false || !period;

  return (
    <Panel>
      <PanelHeader
        title="Forward trial"
        eyebrow="Pre-registered · XAUUSD M15 · London + 4-ATR · operational coverage only"
        action={<HeaderAction payload={payload} onRefresh={refresh} busy={query.isFetching} />}
      />
      <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-4">
        <StatusTile
          label="Decision"
          value={decisionText}
          tone={decision === "fail" ? "text-signal-down" : decision === "pass" ? "text-signal-up" : "text-gold-300"}
          hint={payload.registered ? "registered in trials.jsonl" : "trial is not registered"}
        />
        <StatusTile
          label="Source digest"
          value={payload.source_digest_matches ? "MATCH" : "DRIFT"}
          tone={payload.source_digest_matches ? "text-signal-up" : "text-signal-down"}
          hint="frozen code_digest"
        />
        <StatusTile
          label="Fresh trial bars"
          value={fresh}
          hint={payload.cache_tag ? `cache tag ${payload.cache_tag}` : "dedicated fresh cache"}
        />
        <StatusTile
          label="Evaluation window"
          value={payload.evaluation_open ? "OPEN" : "LOCKED"}
          tone={payload.evaluation_open ? "text-gold-300" : "text-mist-100"}
          hint={
            payload.evaluation_open
              ? "pre-registered gates can be evaluated"
              : `opens ${payload.earliest_evaluation_utc ?? "—"} UTC`
          }
        />
      </div>

      <div className="grid gap-3 border-t border-ink-700/70 px-4 py-3 text-[11px] sm:grid-cols-2 xl:grid-cols-4">
        <div className="min-w-0">
          <p className="label">Trial id</p>
          <p className="mt-1 break-all font-mono text-[10px] leading-relaxed text-mist-400">
            {payload.trial_id ?? EM_DASH}
          </p>
        </div>
        <div className="min-w-0">
          <p className="label">Cutoff</p>
          <p className="mt-1 font-mono text-[10px] text-mist-400">{payload.cutoff_utc ?? EM_DASH} UTC</p>
        </div>
        <div className="min-w-0">
          <p className="label">Fresh bar coverage</p>
          <p className="mt-1 font-mono text-[10px] text-mist-400">
            {period ? `${period[0]} → ${period[1]} UTC` : payload.cache_status ?? "no trial bars collected yet"}
          </p>
        </div>
        <div className="min-w-0">
          <p className="label">Status checked</p>
          <p className="mt-1 font-mono text-[10px] text-mist-400">{payload.as_of_utc ?? EM_DASH} UTC</p>
        </div>
      </div>

      {noBars ? (
        <EmptyState
          icon={<Flag className="h-6 w-6" aria-hidden />}
          title="No fresh trial bars collected yet"
          detail={
            payload.cache_status ??
            "The collector writes post-cutoff XAUUSD M15 bars into the dedicated trial1 cache. Nothing is estimated."
          }
        />
      ) : (
        <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
          Operational coverage only: trades, expectancy and P&amp;L from trial bars are deliberately
          not computed or shown before the pre-registered evaluation opens. A passing trial never
          enables live trading automatically; promotion still requires explicit operator sign-off.
        </p>
      )}
    </Panel>
  );
}
