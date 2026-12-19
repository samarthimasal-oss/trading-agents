import { useQuery } from "@tanstack/react-query";
import { Gauge } from "lucide-react";

import { api } from "../lib/api";
import type { FillRecord, JournalStats } from "../lib/types";
import { EM_DASH, localTime, num, pct, signed } from "../lib/format";
import { Badge, EmptyState, ErrorNote, LoadingBlock, Panel, PanelHeader } from "./Panel";

function price(value: number | null | undefined): string {
  if (value === null || value === undefined) return EM_DASH;
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric === 0) return EM_DASH;
  return numeric.toLocaleString("en-US", { maximumFractionDigits: 5 });
}

function latency(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  return `${num(value, 1)} ms`;
}

function slipPoints(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  return `${signed(value, 1)} pts`;
}

function slipTone(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "text-mist-300";
  const numeric = Number(value);
  if (numeric > 0.05) return "text-signal-warn";
  if (numeric < -0.05) return "text-signal-up";
  return "text-mist-300";
}

function statusTone(status: string | null | undefined): "ok" | "warn" | "bad" | "idle" {
  switch ((status ?? "").toLowerCase()) {
    case "filled":
      return "ok";
    case "placed":
      return "warn";
    case "rejected":
    case "error":
      return "bad";
    default:
      return "idle";
  }
}

function MetricTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
      <p className="label">{label}</p>
      <p className="mt-1 font-mono text-lg tabular-nums text-mist-100">{value}</p>
      {hint ? <p className="mt-0.5 text-[10px] text-mist-600">{hint}</p> : null}
    </div>
  );
}

function FillsTable({ rows }: { rows: FillRecord[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-left" aria-label="Recent fill requests">
        <thead>
          <tr className="border-b border-ink-700 text-[9px] uppercase tracking-[0.14em] text-mist-600">
            <th scope="col" className="px-3 py-2 font-medium">Time</th>
            <th scope="col" className="px-3 py-2 font-medium">Symbol</th>
            <th scope="col" className="px-3 py-2 font-medium">Side</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Volume</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Requested → filled</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Slip</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Latency</th>
            <th scope="col" className="px-3 py-2 font-medium">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={`${row.ts}-${row.symbol}-${row.side}-${row.order_id ?? index}-${index}`}
              className="border-b border-ink-700/50"
              title={row.detail ?? undefined}
            >
              <td className="whitespace-nowrap px-3 py-2 font-mono text-[10px] text-mist-400">
                {localTime(row.ts)}
              </td>
              <td className="px-3 py-2 font-mono text-[11px] text-mist-200">{row.symbol || EM_DASH}</td>
              <td className="px-3 py-2 font-mono text-[11px] uppercase text-mist-300">
                {(row.side || EM_DASH).toUpperCase()}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(row.volume, 2)}
              </td>
              <td className="whitespace-nowrap px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {price(row.requested_price)} → {price(row.filled_price)}
              </td>
              <td className={`px-3 py-2 text-right font-mono text-[11px] tabular-nums ${slipTone(row.slippage_points)}`}>
                {slipPoints(row.slippage_points)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {latency(row.latency_ms)}
              </td>
              <td className="px-3 py-2">
                <Badge tone={statusTone(row.status)}>
                  {(row.status || "unknown").toUpperCase()}
                </Badge>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RecentFills() {
  const query = useQuery({
    queryKey: ["journal-fills", 10],
    queryFn: () => api.fills(10),
    refetchInterval: 30_000,
  });

  if (query.isLoading) {
    return <LoadingBlock label="Reading recent fill requests" />;
  }
  if (query.isError) {
    return (
      <div className="p-4">
        <ErrorNote
          title="Recent fill rows could not be read"
          detail={query.error instanceof Error ? query.error.message : String(query.error)}
        />
      </div>
    );
  }
  if (query.data?.available === false) {
    return (
      <div className="p-4">
        <ErrorNote
          title="Fill journal is not readable"
          detail={query.data.reason ?? "The fill journal could not be read."}
        />
      </div>
    );
  }
  const rows = Array.isArray(query.data?.fills) ? query.data.fills : [];
  if (rows.length === 0) {
    return (
      <p className="px-4 py-4 text-[11px] text-mist-600">
        The fill journal returned no individual rows.
      </p>
    );
  }
  return <FillsTable rows={rows} />;
}

export function ExecutionQualityPanel({ journal }: { journal?: JournalStats | null }) {
  const unavailable = !journal || journal.available === false;
  const requests = Number(journal?.fill_requests ?? 0);
  const filled = Number(journal?.filled_fills ?? 0);
  const hasRequests = !unavailable && Number.isFinite(requests) && requests > 0;

  if (unavailable) {
    return (
      <Panel>
        <PanelHeader title="Execution quality" eyebrow="Fill journal · order_send telemetry" danger />
        <div className="p-4">
          <ErrorNote
            title="Fill journal is not available"
            detail={journal?.reason ?? "The runner journal does not exist yet."}
          />
        </div>
      </Panel>
    );
  }

  if (!hasRequests) {
    return (
      <Panel>
        <PanelHeader title="Execution quality" eyebrow="Fill journal · order_send telemetry" />
        <EmptyState
          icon={<Gauge className="h-6 w-6" aria-hidden />}
          title="No broker-bound order requests recorded"
          detail="Each order the runner sends records requested vs filled price, spread, slippage, send latency and retcode. Nothing is inferred from backtest assumptions."
        />
      </Panel>
    );
  }

  const fillRate = Number.isFinite(filled) ? pct((100 * filled) / requests, 1) : EM_DASH;
  const avgSlip = journal?.avg_slippage_points;
  const p90Slip = journal?.p90_slippage_points;
  const avgLatency = journal?.avg_latency_ms;

  return (
    <Panel>
      <PanelHeader
        title="Execution quality"
        eyebrow="Fill journal · order_send telemetry"
        action={
          <Badge tone={filled === requests ? "ok" : "warn"}>
            {filled} / {requests} FILLED
          </Badge>
        }
      />
      <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-4">
        <MetricTile
          label="Fill rate"
          value={fillRate}
          hint={`${filled} filled / ${requests} request${requests === 1 ? "" : "s"}`}
        />
        <MetricTile
          label="Avg slippage"
          value={avgSlip === null || avgSlip === undefined ? EM_DASH : `${num(avgSlip, 2)} pts`}
          hint="absolute, filled requests"
        />
        <MetricTile
          label="P90 slippage"
          value={p90Slip === null || p90Slip === undefined ? EM_DASH : `${num(p90Slip, 2)} pts`}
          hint="last 1000 filled requests"
        />
        <MetricTile
          label="Avg send latency"
          value={avgLatency === null || avgLatency === undefined ? EM_DASH : `${num(avgLatency, 1)} ms`}
          hint="order_send round-trip"
        />
      </div>
      <div className="border-t border-ink-700/70">
        <div className="flex items-center justify-between px-4 py-2">
          <p className="label">Recent requests</p>
          <span className="text-[10px] text-mist-600">read-only · fills table</span>
        </div>
        <RecentFills />
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        Slippage is adverse-positive in symbol points: positive means a worse fill, negative means
        price improvement. Averages and P90 use absolute magnitude across filled requests and are
        not a trading signal.
      </p>
    </Panel>
  );
}
