import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, RefreshCw } from "lucide-react";

import { api } from "../lib/api";
import type { TradeRecord } from "../lib/types";
import {
  EM_DASH,
  localTime,
  num,
  pct,
  rMultiple,
  signed,
  titleCase,
  toneForNumber,
} from "../lib/format";
import {
  Badge,
  EmptyState,
  ErrorNote,
  LoadingBlock,
  Panel,
  PanelHeader,
} from "../components/Panel";
import { SafetyBanner } from "../components/SafetyBanner";

type Filter = "all" | "open" | "closed";

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "open", label: "Open" },
  { key: "closed", label: "Closed" },
];

function price(value: unknown): string {
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric === 0) return EM_DASH;
  const digits = Math.abs(numeric) < 20 ? 5 : 2;
  return numeric.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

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

function TradeRow({ trade }: { trade: TradeRecord }) {
  const open = trade.status === "open";
  const pnl = trade.net_pnl;
  const reason = trade.exit_reason || trade.ai_reason || trade.reasons || "";
  return (
    <tr className={open ? "bg-gold-500/[0.025]" : undefined}>
      <td>
        <Badge tone={open ? "gold" : "idle"}>{open ? "OPEN" : "CLOSED"}</Badge>
      </td>
      <td className="font-mono text-mist-100">{trade.symbol}</td>
      <td className={trade.side === "buy" ? "text-signal-up" : "text-signal-down"}>
        {String(trade.side || "").toUpperCase() || EM_DASH}
      </td>
      <td className="font-mono tabular-nums">{num(trade.volume, 2)}</td>
      <td className="font-mono tabular-nums">{price(trade.entry_price)}</td>
      <td className="font-mono tabular-nums">{open ? EM_DASH : price(trade.exit_price)}</td>
      <td className={`font-mono tabular-nums ${toneForNumber(trade.r_multiple)}`}>
        {trade.r_multiple === null || trade.r_multiple === undefined ? EM_DASH : rMultiple(trade.r_multiple)}
      </td>
      <td className={`font-mono tabular-nums ${toneForNumber(pnl)}`}>
        {pnl === null || pnl === undefined ? EM_DASH : signed(pnl)}
      </td>
      <td>
        <p className="text-mist-200">{trade.strategy || "legacy"}</p>
        <p className="text-[10px] text-mist-600">{trade.setup_id || "—"}</p>
      </td>
      <td>
        <p className="text-mist-300">
          {trade.session ? titleCase(trade.session) : EM_DASH}
          {trade.regime ? ` · ${titleCase(trade.regime)}` : ""}
        </p>
        <p className="text-[10px] text-mist-600">MFE {num(trade.mfe_r)}R · MAE {num(trade.mae_r)}R</p>
      </td>
      <td className="max-w-[18rem] truncate text-mist-400" title={reason}>
        {reason || EM_DASH}
      </td>
      <td className="whitespace-nowrap text-mist-500">{localTime(trade.entry_ts)}</td>
    </tr>
  );
}

export function JournalPage() {
  const [filter, setFilter] = useState<Filter>("all");
  const query = useQuery({
    queryKey: ["trades", filter],
    queryFn: () => api.trades(200, filter === "all" ? undefined : filter),
    refetchInterval: 20_000,
  });

  const data = query.data;
  const stats = data?.stats;
  const rows = data?.trades ?? [];
  const ready = Boolean(data) && stats?.available !== false;
  const openCount = ready ? (data?.open?.length ?? stats?.open ?? 0) : null;
  const unavailableHint = data ? "runner journal unavailable" : "waiting for journal";

  return (
    <div className="space-y-4 animate-rise">
      <SafetyBanner />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-5">
        <Tile
          label="Closed trades"
          value={ready ? num(stats?.closed, 0) : EM_DASH}
          hint={ready ? "journal rows with a recovered exit" : unavailableHint}
        />
        <Tile
          label="Win rate"
          value={ready && stats?.win_rate !== null && stats?.win_rate !== undefined ? pct(stats.win_rate, 1) : EM_DASH}
          hint={ready ? `${num(stats?.wins, 0)} wins · ${num(stats?.losses, 0)} losses` : unavailableHint}
        />
        <Tile
          label="Expectancy"
          value={ready && stats?.expectancy_r !== null && stats?.expectancy_r !== undefined
            ? rMultiple(stats.expectancy_r)
            : EM_DASH}
          hint="mean R multiple"
          tone={ready ? toneForNumber(stats?.expectancy_r) : undefined}
        />
        <Tile
          label="Net P&L"
          value={ready && stats?.net_pnl !== null && stats?.net_pnl !== undefined ? signed(stats.net_pnl) : EM_DASH}
          hint="broker net, after costs"
          tone={ready ? toneForNumber(stats?.net_pnl) : undefined}
        />
        <Tile
          label="Open now"
          value={num(openCount, 0)}
          hint={ready ? "positions still managed by the runner" : unavailableHint}
        />
      </div>

      <Panel>
        <PanelHeader
          title="Trade journal"
          eyebrow="Entry to exit · attribution · costs · excursions"
          action={
            <div className="flex items-center gap-2">
              <div className="flex border border-ink-700" role="group" aria-label="Trade status filter">
                {FILTERS.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    className={`px-2.5 py-1 text-[10px] uppercase tracking-[0.14em] ${
                      filter === item.key
                        ? "bg-gold-500/15 text-gold-300"
                        : "text-mist-500 hover:text-mist-200"
                    }`}
                    aria-pressed={filter === item.key}
                    onClick={() => setFilter(item.key)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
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
          }
        />

        {query.isLoading ? (
          <LoadingBlock label="Reading the trade journal" />
        ) : query.isError ? (
          <div className="p-4">
            <ErrorNote
              title="The trade journal could not be read."
              detail={query.error instanceof Error ? query.error.message : "The dashboard API is unavailable."}
            />
          </div>
        ) : data && stats?.available === false ? (
          <div className="p-4">
            <ErrorNote
              title="The runner journal is not readable."
              detail={stats.reason ?? "The journal database does not exist yet. Start a DRY-RUN and the runner will create it."}
            />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<BookOpen className="h-6 w-6" />}
            title="No journaled trades yet"
            detail="Rows appear after a confirmed fill. The journal follows the broker position to its recovered exit."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1080px] text-left text-xs">
              <thead>
                <tr className="border-b border-ink-700 text-[10px] uppercase tracking-[0.14em] text-mist-500">
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Symbol</th>
                  <th className="px-3 py-2 font-medium">Side</th>
                  <th className="px-3 py-2 font-medium">Vol</th>
                  <th className="px-3 py-2 font-medium">Entry</th>
                  <th className="px-3 py-2 font-medium">Exit</th>
                  <th className="px-3 py-2 font-medium">R</th>
                  <th className="px-3 py-2 font-medium">Net</th>
                  <th className="px-3 py-2 font-medium">Strategy</th>
                  <th className="px-3 py-2 font-medium">Session · regime</th>
                  <th className="px-3 py-2 font-medium">Exit reason</th>
                  <th className="px-3 py-2 font-medium">Opened</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-800/70">
                {rows.map((trade) => (
                  <TradeRow key={trade.id ?? `${trade.position_id}-${trade.entry_ts}`} trade={trade} />
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="hairline flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-[10px] text-mist-600">
          <span>
            {ready ? `${rows.length} row(s)` : EM_DASH} · journal {stats?.available === false ? "not available" : "read-only"}
          </span>
          <span>
            MFE/MAE are sampled while the position is open; exits are reconciled from broker history.
          </span>
        </div>
      </Panel>
    </div>
  );
}
