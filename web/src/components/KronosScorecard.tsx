import { useQuery } from "@tanstack/react-query";
import { Activity, RefreshCw } from "lucide-react";

import { api } from "../lib/api";
import type {
  KronosCalibration,
  KronosCalibrationBin,
  KronosRecentCall,
  KronosScorecardPayload,
  KronosStatBlock,
} from "../lib/types";
import { EM_DASH, localTime, num, pct, signed } from "../lib/format";
import { Badge, EmptyState, ErrorNote, LoadingBlock, Panel, PanelHeader } from "./Panel";

function rate(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  return pct(Number(value) * 100, 1);
}

function movePct(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  return `${num(value, digits)}%`;
}

function signedPct(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  return `${signed(value, digits)}%`;
}

function horizonLabel(key: string): string {
  const bars = Number(key);
  if (!Number.isFinite(bars)) return key;
  return `+${bars} bar${bars === 1 ? "" : "s"}`;
}

function sortedEntries<T>(
  record: Record<string, T> | undefined,
  numeric: boolean,
): [string, T][] {
  const entries = Object.entries(record ?? {});
  return numeric
    ? entries.sort((a, b) => Number(a[0]) - Number(b[0]))
    : entries.sort((a, b) => a[0].localeCompare(b[0]));
}

function directionLabel(direction: number | null): string {
  if (direction === 1) return "UP";
  if (direction === -1) return "DOWN";
  if (direction === 0) return "FLAT";
  return EM_DASH;
}

function directionTone(direction: number | null): string {
  if (direction === 1) return "text-signal-up";
  if (direction === -1) return "text-signal-down";
  return "text-mist-400";
}

function OutcomeBadge({ hit }: { hit: number | null }) {
  if (hit === 1) return <Badge tone="ok">HIT</Badge>;
  if (hit === 0) return <Badge tone="bad">MISS</Badge>;
  return <Badge tone="idle">NO CALL</Badge>;
}

function StatTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
      <p className="label">{label}</p>
      <p className="mt-1 font-mono text-lg tabular-nums text-mist-100">{value}</p>
      {hint ? <p className="mt-0.5 text-[10px] text-mist-600">{hint}</p> : null}
    </div>
  );
}

function StatsTable({
  rows,
  labelHeader,
  labelFor,
  ariaLabel,
}: {
  rows: [string, KronosStatBlock][];
  labelHeader: string;
  labelFor: (key: string) => string;
  ariaLabel: string;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left" aria-label={ariaLabel}>
        <thead>
          <tr className="border-b border-ink-700 text-[9px] uppercase tracking-[0.14em] text-mist-600">
            <th scope="col" className="px-3 py-2 font-medium">{labelHeader}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Graded</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Hits</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Hit rate</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Avg |move|</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Avg error</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, stats]) => (
            <tr key={key} className="border-b border-ink-700/50">
              <td className="px-3 py-2 font-mono text-[11px] text-mist-200">{labelFor(key)}</td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(stats.graded, 0)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(stats.hits, 0)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-100">
                {rate(stats.hit_rate)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {movePct(stats.avg_realized_pct)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {movePct(stats.avg_error_pct)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AgreementSplit({
  split,
}: {
  split: { unanimous: KronosStatBlock; split: KronosStatBlock } | null;
}) {
  if (!split) {
    return (
      <p className="text-[11px] text-mist-600">
        No multi-run ensemble forecasts have been graded yet.
      </p>
    );
  }
  return (
    <div className="grid grid-cols-2 gap-2">
      <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2">
        <p className="label">Unanimous ensemble</p>
        <p className="mt-1 font-mono text-base tabular-nums text-mist-100">
          {rate(split.unanimous.hit_rate)}
        </p>
        <p className="mt-0.5 text-[10px] text-mist-600">
          {num(split.unanimous.hits, 0)} hits / {num(split.unanimous.graded, 0)} graded
        </p>
      </div>
      <div className="border border-ink-700/70 bg-ink-950/40 px-3 py-2">
        <p className="label">Split ensemble</p>
        <p className="mt-1 font-mono text-base tabular-nums text-mist-100">
          {rate(split.split.hit_rate)}
        </p>
        <p className="mt-0.5 text-[10px] text-mist-600">
          {num(split.split.hits, 0)} hits / {num(split.split.graded, 0)} graded
        </p>
      </div>
    </div>
  );
}

function CalibrationTable({ rows }: { rows: [string, KronosCalibration][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[380px] text-left" aria-label="Calibration by horizon">
        <thead>
          <tr className="border-b border-ink-700 text-[9px] uppercase tracking-[0.14em] text-mist-600">
            <th scope="col" className="px-3 py-2 font-medium">Horizon</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Calls</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Brier</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">ECE</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Base rate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([key, calibration]) => (
            <tr key={key} className="border-b border-ink-700/50">
              <td className="px-3 py-2 font-mono text-[11px] text-mist-200">{horizonLabel(key)}</td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(calibration.n, 0)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(calibration.brier, 4)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(calibration.ece, 4)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-100">
                {rate(calibration.base_rate)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BinsTable({ bins }: { bins: KronosCalibrationBin[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[340px] text-left" aria-label="Next-bar reliability bins">
        <thead>
          <tr className="border-b border-ink-700 text-[9px] uppercase tracking-[0.14em] text-mist-600">
            <th scope="col" className="px-3 py-2 font-medium">Agreement bin</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Calls</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Mean predicted</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Observed hit rate</th>
          </tr>
        </thead>
        <tbody>
          {bins.map((bin) => (
            <tr key={bin.bin} className="border-b border-ink-700/50">
              <td className="px-3 py-2 font-mono text-[11px] text-mist-200">
                {bin.low === null || bin.high === null
                  ? EM_DASH
                  : `${num(Number(bin.low) * 100, 0)}–${num(Number(bin.high) * 100, 0)}%`}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {num(bin.count, 0)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {rate(bin.mean_predicted)}
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-100">
                {rate(bin.observed)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RecentTable({ rows }: { rows: KronosRecentCall[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-left" aria-label="Recent graded calls">
        <thead>
          <tr className="border-b border-ink-700 text-[9px] uppercase tracking-[0.14em] text-mist-600">
            <th scope="col" className="px-3 py-2 font-medium">Graded</th>
            <th scope="col" className="px-3 py-2 font-medium">Symbol</th>
            <th scope="col" className="px-3 py-2 font-medium">TF</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Horizon</th>
            <th scope="col" className="px-3 py-2 font-medium">Call</th>
            <th scope="col" className="px-3 py-2 font-medium">Outcome</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Realized</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={`${row.symbol ?? "?"}-${row.tf ?? "?"}-${row.horizon}-${row.graded_at ?? index}-${index}`}
              className="border-b border-ink-700/50"
            >
              <td className="whitespace-nowrap px-3 py-2 font-mono text-[10px] text-mist-400">
                {localTime(row.graded_at)}
              </td>
              <td className="px-3 py-2 font-mono text-[11px] text-mist-200">{row.symbol ?? EM_DASH}</td>
              <td className="px-3 py-2 font-mono text-[11px] text-mist-300">{row.tf ?? EM_DASH}</td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {horizonLabel(String(row.horizon))}
              </td>
              <td className={`px-3 py-2 font-mono text-[11px] ${directionTone(row.dir)}`}>
                {directionLabel(row.dir)}
              </td>
              <td className="px-3 py-2">
                <OutcomeBadge hit={row.hit} />
              </td>
              <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-mist-300">
                {signedPct(row.realized_pct)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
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
  payload: KronosScorecardPayload;
  onRefresh: () => void;
  busy: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-1.5">
      <Badge tone="idle">{payload.source ?? "state/kronos_score.json"}</Badge>
      {payload.updated ? <Badge tone="idle">updated {localTime(payload.updated)}</Badge> : null}
      <RefreshButton onClick={onRefresh} busy={busy} />
    </div>
  );
}

export function KronosScorecardPanel() {
  const query = useQuery({
    queryKey: ["kronos-scorecard"],
    queryFn: api.kronosScorecard,
    refetchInterval: 60_000,
  });
  const refresh = () => void query.refetch();

  if (query.isLoading) {
    return (
      <Panel>
        <PanelHeader title="Kronos forecast scorecard" eyebrow="Graded on every closed bar" />
        <LoadingBlock label="Reading graded Kronos forecasts" />
      </Panel>
    );
  }

  if (query.isError || !query.data) {
    return (
      <Panel>
        <PanelHeader title="Kronos forecast scorecard" eyebrow="Graded on every closed bar" danger />
        <div className="p-4">
          <ErrorNote
            title="Could not read the Kronos scorecard"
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
        <PanelHeader title="Kronos forecast scorecard" eyebrow="Graded on every closed bar" danger />
        <div className="p-4">
          <ErrorNote
            title="Kronos scorecard is not readable"
            detail={payload.reason ?? "state/kronos_score.json could not be read."}
          />
          <div className="mt-3">
            <RefreshButton onClick={refresh} busy={query.isFetching} />
          </div>
        </div>
      </Panel>
    );
  }

  if (!payload.has_data) {
    return (
      <Panel>
        <PanelHeader
          title="Kronos forecast scorecard"
          eyebrow="Graded on every closed bar"
          action={<HeaderAction payload={payload} onRefresh={refresh} busy={query.isFetching} />}
        />
        <EmptyState
          title="No forecast grades yet"
          detail="The runner queues a forecast whenever a bar closes and grades it at 1, 4 and 16 bars. Nothing is estimated in the meantime."
          icon={<Activity className="h-6 w-6" aria-hidden />}
        />
      </Panel>
    );
  }

  const byHorizon = sortedEntries(payload.by_horizon, true);
  const byTf = sortedEntries(payload.by_tf, false);
  const calibration = payload.calibration;
  const calibrationRows = sortedEntries(payload.calibration_by_horizon, true);
  const recent = payload.recent ?? [];
  const split = payload.agreement_split ?? null;

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          title="Kronos forecast scorecard"
          eyebrow="Directional accuracy · graded at 1, 4 and 16 closed bars"
          action={<HeaderAction payload={payload} onRefresh={refresh} busy={query.isFetching} />}
        />
        <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-3 xl:grid-cols-5">
          <StatTile
            label="Next-bar hit rate"
            value={rate(payload.hit_rate)}
            hint={`${num(payload.hits, 0)} hits / ${num(payload.graded, 0)} graded`}
          />
          <StatTile
            label="Recent form (last 20)"
            value={rate(payload.recent_hit_rate)}
            hint={`${num(payload.recent_graded, 0)} recent calls`}
          />
          <StatTile
            label="Avg forecast error"
            value={movePct(payload.avg_error_pct)}
            hint={`avg |move| ${movePct(payload.avg_realized_pct)}`}
          />
          <StatTile
            label="Brier score"
            value={num(calibration?.brier, 4)}
            hint={
              calibration && calibration.n > 0
                ? `ECE ${num(calibration.ece, 4)} · n ${num(calibration.n, 0)}`
                : "needs multi-run ensemble calls"
            }
          />
          <StatTile
            label="Pending queue"
            value={num(payload.pending, 0)}
            hint="forecasts awaiting horizon closes"
          />
        </div>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel>
          <PanelHeader title="Accuracy by horizon" eyebrow="bars after the forecast base close" />
          {byHorizon.length === 0 ? (
            <EmptyState
              title="No horizon grades yet"
              detail="Forecasts are graded at 1, 4 and 16 bars as each horizon closes."
              icon={<Activity className="h-6 w-6" aria-hidden />}
            />
          ) : (
            <StatsTable
              rows={byHorizon}
              labelHeader="Horizon"
              labelFor={horizonLabel}
              ariaLabel="Accuracy by horizon"
            />
          )}
        </Panel>
        <Panel>
          <PanelHeader
            title="Accuracy by timeframe"
            eyebrow="next-bar calls only, so timeframes stay comparable"
          />
          {byTf.length === 0 ? (
            <EmptyState
              title="No timeframe grades yet"
              detail="Grades appear as soon as the runner closes a bar with a queued forecast."
              icon={<Activity className="h-6 w-6" aria-hidden />}
            />
          ) : (
            <StatsTable
              rows={byTf}
              labelHeader="Timeframe"
              labelFor={(key) => key.toUpperCase()}
              ariaLabel="Accuracy by timeframe"
            />
          )}
        </Panel>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel>
          <PanelHeader title="Calibration" eyebrow="ensemble agreement vs realized hit rate" />
          <div className="space-y-4 p-3">
            <div>
              <p className="label mb-1.5">Unanimous vs split ensemble (next bar)</p>
              <AgreementSplit split={split} />
            </div>
            <div>
              <p className="label mb-1.5">Calibration by horizon</p>
              {calibrationRows.length === 0 ? (
                <p className="text-[11px] text-mist-600">No calibration rows yet.</p>
              ) : (
                <CalibrationTable rows={calibrationRows} />
              )}
            </div>
            <div>
              <p className="label mb-1.5">Next-bar reliability bins</p>
              {calibration && calibration.bins.length > 0 ? (
                <BinsTable bins={calibration.bins} />
              ) : (
                <p className="text-[11px] text-mist-600">
                  Reliability bins appear once multi-run ensemble calls are graded.
                </p>
              )}
            </div>
          </div>
        </Panel>

        <Panel>
          <PanelHeader
            title="Recent graded calls"
            eyebrow={`${recent.length} most recent across all horizons`}
          />
          {recent.length === 0 ? (
            <EmptyState
              title="No graded calls yet"
              detail="Graded forecasts appear here as horizons close."
              icon={<Activity className="h-6 w-6" aria-hidden />}
            />
          ) : (
            <RecentTable rows={recent} />
          )}
        </Panel>
      </div>

      <Panel>
        <PanelHeader title="How to read the scorecard" eyebrow="Read-only accuracy telemetry" />
        <div className="space-y-1.5 px-4 py-3 text-[11px] leading-relaxed text-mist-500">
          <p>
            Every closed bar queues the Kronos forecast and grades it once the 1, 4 and 16-bar
            horizons close. A <span className="text-mist-300">hit</span> means the forecast
            direction matched the sign of the realized move; neutral calls are recorded but not
            counted as hits or misses.
          </p>
          <p>
            Calibration compares ensemble agreement on multi-run forecasts with the realized hit
            rate; single-run calls always report 100% agreement and are excluded. Small samples and
            mixed symbols or timeframes are not proof of an edge.
          </p>
          <p className="text-mist-600">
            This panel is read-only: it never changes Kronos&apos; vote weight, strategy
            configuration, or live-trading permissions.
          </p>
        </div>
      </Panel>
    </div>
  );
}
