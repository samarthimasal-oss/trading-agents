import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, RefreshCw, Server } from "lucide-react";

import { api } from "../lib/api";
import type { Health, HealthCheck, SystemLogFile } from "../lib/types";
import { EM_DASH, age, localTime, num, titleCase } from "../lib/format";
import { Badge, EmptyState, ErrorNote, LoadingBlock, Panel, PanelHeader } from "../components/Panel";

const LINE_CHOICES = [50, 100, 250, 500];

function bytes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return EM_DASH;
  const numeric = Number(value);
  if (numeric < 1024) return `${numeric} B`;
  if (numeric < 1024 * 1024) return `${(numeric / 1024).toFixed(1)} KB`;
  return `${(numeric / 1024 / 1024).toFixed(1)} MB`;
}

function baseName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

function checkOk(check: HealthCheck): boolean | null {
  if (typeof check.ok === "boolean") return check.ok;
  if (typeof check.listening === "boolean") return check.listening;
  return null;
}

function checkLabel(name: string): string {
  if (name.toLowerCase() === "mt5") return "MT5";
  return titleCase(name);
}

function checkDetail(name: string, check: HealthCheck): string {
  const parts: string[] = [];
  if (check.detail) parts.push(check.detail);
  if (name === "bridge" && check.host) parts.push(`${check.host}:${check.port ?? EM_DASH}`);
  if (name === "runner") {
    if (check.mode) parts.push(check.mode);
    if (check.pid) parts.push(`pid ${check.pid}`);
    if (check.config) parts.push(check.config);
  }
  if (name === "token" && typeof check.required === "boolean") {
    parts.push(check.required ? "bearer required" : "not required");
  }
  if (check.path) parts.push(check.path);
  return parts.join(" · ") || EM_DASH;
}

function SummaryTile({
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

function healthCounts(health: Health): { ok: number; total: number } {
  const checks = Object.values(health.checks);
  return {
    ok: checks.filter((check) => checkOk(check) === true).length,
    total: checks.length,
  };
}

function HealthPanel() {
  const query = useQuery({
    queryKey: ["system-health"],
    queryFn: api.health,
    refetchInterval: 10_000,
  });
  const refresh = () => void query.refetch();
  const health = query.data;

  const headerAction = (
    <div className="flex items-center gap-2">
      {health ? (
        <Badge tone={health.status === "ok" ? "ok" : "warn"}>{health.status.toUpperCase()}</Badge>
      ) : null}
      <RefreshButton onClick={refresh} busy={query.isFetching} />
    </div>
  );

  return (
    <Panel>
      <PanelHeader title="Health" eyebrow="Read-only checks · refreshes every 10s" action={headerAction} />
      {query.isLoading ? (
        <LoadingBlock label="Reading health checks" />
      ) : query.isError || !health ? (
        <div className="p-4">
          <ErrorNote
            title="Health check unavailable"
            detail={query.error instanceof Error ? query.error.message : "The dashboard API did not answer."}
          />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 border-b border-ink-700/70 p-4 sm:grid-cols-4">
            <SummaryTile
              label="Status"
              value={health.status.toUpperCase()}
              tone={health.status === "ok" ? "text-signal-up" : "text-signal-warn"}
              hint={health.status === "ok" ? "all checks passing" : "one or more checks degraded"}
            />
            <SummaryTile label="Uptime" value={age(health.uptime_seconds)} hint="dashboard process" />
            <SummaryTile label="Checked" value={localTime(health.ts)} hint="local time" />
            <SummaryTile
              label="Checks"
              value={`${healthCounts(health).ok}/${healthCounts(health).total}`}
              hint="ok / total"
            />
          </div>
          <div className="grid gap-2 p-4 sm:grid-cols-2 xl:grid-cols-3">
            {Object.entries(health.checks).map(([name, check]) => {
              const ok = checkOk(check);
              return (
                <div key={name} className="border border-ink-700/70 bg-ink-950/40 px-3 py-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="font-display text-[11px] uppercase tracking-[0.12em] text-mist-300">
                      {checkLabel(name)}
                    </p>
                    <Badge tone={ok === true ? "ok" : ok === false ? "bad" : "idle"}>
                      {ok === true ? "OK" : ok === false ? "DOWN" : "UNKNOWN"}
                    </Badge>
                  </div>
                  <p className="mt-1.5 break-words font-mono text-[10px] leading-relaxed text-mist-500">
                    {checkDetail(name, check)}
                  </p>
                </div>
              );
            })}
          </div>
        </>
      )}
    </Panel>
  );
}

function RuntimeRow({ label, value, wide = false }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={wide ? "min-w-0 sm:col-span-2" : "min-w-0"}>
      <dt className="label">{label}</dt>
      <dd className="mt-1 break-all font-mono text-[11px] text-mist-300">{value || EM_DASH}</dd>
    </div>
  );
}

function RuntimePanel() {
  const query = useQuery({ queryKey: ["system-info"], queryFn: api.systemInfo });
  const info = query.data;

  return (
    <Panel>
      <PanelHeader
        title="Runtime"
        eyebrow="This process"
        action={<Server className="h-4 w-4 text-mist-600" aria-hidden />}
      />
      {query.isLoading ? (
        <LoadingBlock label="Reading runtime info" />
      ) : query.isError || !info ? (
        <div className="p-4">
          <ErrorNote
            title="Runtime info unavailable"
            detail={query.error instanceof Error ? query.error.message : "The dashboard API did not answer."}
          />
        </div>
      ) : (
        <dl className="grid gap-3 p-4 sm:grid-cols-2">
          <RuntimeRow label="Python" value={info.python} />
          <RuntimeRow label="Platform" value={info.platform} />
          <RuntimeRow
            label="Auth"
            value={info.auth_required ? "bearer token required" : "local requests (no token)"}
          />
          <RuntimeRow label="WebSocket interval" value={`${num(info.ws_interval, 1)}s`} />
          <RuntimeRow label="Bridge" value={`${info.bridge.host}:${info.bridge.port}`} />
          <RuntimeRow label="Static build" value={info.static_dir ?? "not built"} />
          <RuntimeRow label="Project root" value={info.root} wide />
          <RuntimeRow label="Config" value={info.config_path} wide />
          <RuntimeRow label="Dashboard DB" value={info.database} wide />
          <RuntimeRow label="Token file" value={info.token_file} wide />
          <RuntimeRow label="Server time" value={localTime(info.time)} />
        </dl>
      )}
    </Panel>
  );
}

function LogsPanel() {
  const [selectedPath, setSelectedPath] = useState<string | null>(null);
  const [lines, setLines] = useState(100);
  const query = useQuery({
    queryKey: ["system-logs", lines],
    queryFn: () => api.systemLogs(lines),
    refetchInterval: 15_000,
  });
  const files = query.data?.files ?? [];
  const active: SystemLogFile | undefined =
    files.find((file) => file.path === selectedPath) ?? files[0];
  const activeName = active ? active.name ?? baseName(active.path) : null;

  const headerAction = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      <label className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-mist-500">
        Lines
        <select
          className="border border-ink-600 bg-ink-950 px-2 py-1 font-mono text-[11px] text-mist-200"
          value={lines}
          onChange={(event) => setLines(Number(event.target.value))}
          aria-label="Log lines"
        >
          {LINE_CHOICES.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
      </label>
      <RefreshButton onClick={() => void query.refetch()} busy={query.isFetching} />
    </div>
  );

  return (
    <Panel>
      <PanelHeader title="Logs" eyebrow="Read-only tail · refreshes every 15s" action={headerAction} />
      {query.isLoading ? (
        <LoadingBlock label="Reading log files" />
      ) : query.isError || !query.data ? (
        <div className="p-4">
          <ErrorNote
            title="Log files unavailable"
            detail={query.error instanceof Error ? query.error.message : "The dashboard API did not answer."}
          />
        </div>
      ) : files.length === 0 ? (
        <EmptyState
          icon={<FileText className="h-6 w-6" aria-hidden />}
          title="No log files configured"
          detail="The dashboard settings do not list any log paths."
        />
      ) : (
        <>
          <div className="flex flex-wrap gap-1 border-b border-ink-700/70 px-3 py-2" aria-label="Log files">
            {files.map((file) => {
              const name = file.name ?? baseName(file.path);
              const selected = active?.path === file.path;
              return (
                <button
                  key={file.path}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setSelectedPath(file.path)}
                  className={`flex items-center gap-1.5 border px-2.5 py-1.5 font-mono text-[10px] transition-colors ${
                    selected
                      ? "border-gold-500/50 bg-gold-500/10 text-gold-300"
                      : "border-ink-700 bg-ink-950/40 text-mist-500 hover:text-mist-200"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${file.available ? "bg-signal-up" : "bg-mist-600"}`}
                    aria-hidden
                  />
                  {name}
                </button>
              );
            })}
          </div>
          {active ? (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-700/50 px-4 py-2">
                <p className="min-w-0 break-all font-mono text-[10px] text-mist-500">{active.path}</p>
                <p className="shrink-0 font-mono text-[10px] text-mist-600">
                  {active.available
                    ? `${bytes(active.size_bytes)} · modified ${localTime(active.modified)} · ${active.lines.length} lines`
                    : "not available yet"}
                </p>
              </div>
              {!active.available ? (
                <EmptyState
                  icon={<FileText className="h-6 w-6" aria-hidden />}
                  title="Log file is not available yet"
                  detail={
                    active.reason ??
                    "The file does not exist yet. It appears here once the process writes to it."
                  }
                />
              ) : active.lines.length === 0 ? (
                <EmptyState
                  icon={<FileText className="h-6 w-6" aria-hidden />}
                  title="Log file is empty"
                  detail="The file exists but has no lines to show."
                />
              ) : (
                <pre
                  aria-label={`Log lines from ${activeName ?? active.path}`}
                  className="max-h-[520px] overflow-auto whitespace-pre-wrap break-words bg-ink-950/60 px-4 py-3 font-mono text-[10px] leading-relaxed text-mist-300"
                >
                  {active.lines.join("\n")}
                </pre>
              )}
            </div>
          ) : null}
        </>
      )}
    </Panel>
  );
}

export function SystemPage() {
  return (
    <div className="space-y-4 animate-rise">
      <HealthPanel />
      <RuntimePanel />
      <LogsPanel />
    </div>
  );
}
