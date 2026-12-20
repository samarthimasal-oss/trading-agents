import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, BookOpen, Gauge, RefreshCw, ShieldCheck } from "lucide-react";

import { api } from "../lib/api";
import type {
  MathDataset,
  MathDiagnosticsPayload,
  MathMetrics,
  MathVarianceRatio,
} from "../lib/types";
import { EM_DASH, num, signed } from "../lib/format";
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

type Tone = "ok" | "warn" | "bad" | "idle" | "gold";

function structureTone(code: string | undefined): Tone {
  switch (code) {
    case "mean_reverting":
      return "gold";
    case "trending":
      return "warn";
    case "random_walk":
      return "idle";
    default:
      return "idle";
  }
}

function structureBadge(code: string | undefined): string {
  switch (code) {
    case "mean_reverting":
      return "MEAN-REVERTING BIAS";
    case "trending":
      return "TRENDING BIAS";
    case "random_walk":
      return "NEAR RANDOM WALK";
    default:
      return "STRUCTURE UNCLEAR";
  }
}

function numberOrDash(value: number | null | undefined, digits = 3): string {
  return typeof value === "number" && Number.isFinite(value) ? num(value, digits) : EM_DASH;
}

function signedOrDash(value: number | null | undefined, digits = 3): string {
  return typeof value === "number" && Number.isFinite(value) ? signed(value, digits) : EM_DASH;
}

function pText(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return EM_DASH;
  if (value < 0.0001) return "<0.0001";
  return value.toFixed(4);
}

function vrFor(metrics: MathMetrics | undefined, q: number): MathVarianceRatio | undefined {
  return (metrics?.variance_ratio ?? []).find((item) => item.q === q);
}

function RefreshButton({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  return (
    <button type="button" className="btn btn-ghost" onClick={onClick} disabled={busy}>
      <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden />
      Refresh
    </button>
  );
}

function DatasetPanel({
  payload,
  dataset,
  onSelect,
  onRefresh,
  busy,
}: {
  payload: MathDiagnosticsPayload | undefined;
  dataset: string;
  onSelect: (value: string) => void;
  onRefresh: () => void;
  busy: boolean;
}) {
  const options: MathDataset[] =
    payload?.datasets?.length
      ? payload.datasets
      : [{ key: dataset, label: dataset, symbol: "", timeframe: "", window: "", source: "", available: false, spent_cache: true, trial_data: false }];
  const period =
    Array.isArray(payload?.period) && payload.period.length === 2
      ? `${payload.period[0]} -> ${payload.period[1]}`
      : EM_DASH;

  return (
    <Panel>
      <PanelHeader
        title="Mathematical diagnostics"
        eyebrow="Spent research caches only - never trial1"
        action={
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            {payload?.available ? (
              <Badge tone={structureTone(payload.structure?.code)}>
                {structureBadge(payload.structure?.code)}
              </Badge>
            ) : null}
            <RefreshButton onClick={onRefresh} busy={busy} />
          </div>
        }
      />
      <div className="grid gap-3 p-4 md:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <label className="block">
          <span className="label">Allow-listed spent dataset</span>
          <select
            aria-label="Math dataset"
            className="mt-1 w-full border border-ink-600 bg-ink-950/70 px-2 py-1.5 font-mono text-xs text-mist-100"
            value={dataset}
            onChange={(event) => onSelect(event.target.value)}
          >
            {options.map((item) => (
              <option key={item.key} value={item.key}>
                {item.label}
              </option>
            ))}
          </select>
          <p className="mt-2 text-[10px] leading-relaxed text-mist-600">
            Read-only statistics from reused windows. The pending forward trial cache is not
            allow-listed and cannot be selected.
          </p>
        </label>
        <div className="grid grid-cols-2 gap-3">
          <KeyValue label="Source" value={payload?.source ?? EM_DASH} />
          <KeyValue label="Bars" value={payload?.observations ?? EM_DASH} />
          <KeyValue label="Last close" value={numberOrDash(payload?.last_close, 2)} />
          <KeyValue label="As of (UTC)" value={payload?.as_of_utc ?? EM_DASH} />
          <div className="col-span-2">
            <KeyValue label="Period" value={period} />
          </div>
        </div>
      </div>
      {payload?.note ? (
        <div className="flex items-start gap-2 border-t border-ink-700/70 bg-ink-950/40 px-4 py-3 text-[11px] leading-relaxed text-mist-400">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>{payload.note}</p>
        </div>
      ) : null}
    </Panel>
  );
}

function StructurePanel({ payload }: { payload: MathDiagnosticsPayload }) {
  const metrics = payload.metrics ?? {};
  const vr2 = vrFor(metrics, 2);
  const ou = metrics.ou ?? {};

  return (
    <Panel>
      <PanelHeader title="Sample structure" eyebrow="Memory, persistence and mean reversion" />
      <div className="p-4">
        <p className="text-sm leading-relaxed text-mist-200">
          {payload.structure?.detail ?? "No structure summary is available."}
        </p>
        <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <KeyValue
            label="Hurst exponent"
            value={numberOrDash(metrics.hurst?.value, 3)}
            tone="text-gold-300"
          />
          <KeyValue label="Variance ratio VR(2)" value={numberOrDash(vr2?.ratio, 3)} />
          <KeyValue
            label="Lag-1 autocorrelation"
            value={signedOrDash(metrics.autocorrelation?.lag1, 3)}
          />
          <KeyValue
            label="OU half-life (bars)"
            value={numberOrDash(ou.half_life_bars, 1)}
          />
          <KeyValue
            label="Efficiency ratio (20-bar)"
            value={numberOrDash(metrics.efficiency_ratio, 3)}
          />
          <KeyValue
            label="Permutation entropy"
            value={numberOrDash(metrics.permutation_entropy, 3)}
          />
          <KeyValue
            label="Realized vol / bar"
            value={
              typeof metrics.volatility_per_bar_pct === "number"
                ? `${num(metrics.volatility_per_bar_pct, 3)}%`
                : EM_DASH
            }
          />
          <KeyValue
            label="Ljung-Box p (10 lags)"
            value={pText(metrics.ljung_box?.p_value)}
          />
        </div>
      </div>
    </Panel>
  );
}

function VarianceRatioPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const rows = metrics?.variance_ratio ?? [];
  return (
    <Panel>
      <PanelHeader
        title="Variance-ratio ladder"
        eyebrow="VR(q) = Var(q-bar return) / (q * Var(1-bar return))"
      />
      {rows.length === 0 ? (
        <EmptyState
          icon={<Gauge className="h-6 w-6" aria-hidden />}
          title="No variance ratios"
          detail="Not enough clean returns to estimate the ladder."
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[440px] text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700/70 text-[10px] uppercase tracking-[0.14em] text-mist-600">
                <th className="px-4 py-2 font-medium">Horizon q</th>
                <th className="px-4 py-2 font-medium">VR(q)</th>
                <th className="px-4 py-2 font-medium">z (homoskedastic)</th>
                <th className="px-4 py-2 font-medium">two-sided p</th>
                <th className="px-4 py-2 font-medium">reading</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
                const reading =
                  item.ratio < 0.97
                    ? "mean-reverting tilt"
                    : item.ratio > 1.03
                      ? "trending tilt"
                      : "random-walk-like";
                return (
                  <tr key={item.q} className="border-b border-ink-800/60 last:border-b-0">
                    <td className="px-4 py-2.5 font-mono text-mist-200">{item.q}</td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-100">
                      {numberOrDash(item.ratio, 3)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                      {signedOrDash(item.z, 2)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                      {pText(item.p_value)}
                    </td>
                    <td className="px-4 py-2.5 text-mist-400">{reading}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
            VR below 1 means q-bar moves vary less than q times one-bar variance (mean-reverting
            tilt); above 1 means they persist (trending tilt). The z-score uses the standard
            homoskedastic asymptotic standard error and overlapping returns; heteroskedasticity and
            multiple horizons are not corrected here.
          </p>
        </div>
      )}
    </Panel>
  );
}

function DistributionPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const ac = metrics?.autocorrelation ?? {};
  return (
    <Panel>
      <PanelHeader title="Return distribution and memory" eyebrow="Per-bar log returns" />
      <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-3">
        <KeyValue
          label="Drift / bar"
          value={
            typeof metrics?.drift_per_bar_pct === "number"
              ? `${signed(metrics.drift_per_bar_pct, 4)}%`
              : EM_DASH
          }
        />
        <KeyValue
          label="Realized vol / bar"
          value={
            typeof metrics?.volatility_per_bar_pct === "number"
              ? `${num(metrics.volatility_per_bar_pct, 3)}%`
              : EM_DASH
          }
        />
        <KeyValue
          label="Parkinson vol / bar"
          value={
            typeof metrics?.parkinson_volatility_pct === "number"
              ? `${num(metrics.parkinson_volatility_pct, 3)}%`
              : EM_DASH
          }
        />
        <KeyValue label="Skew" value={numberOrDash(metrics?.skew, 3)} />
        <KeyValue label="Excess kurtosis" value={numberOrDash(metrics?.excess_kurtosis, 2)} />
        <KeyValue
          label="Autocorr 95% band"
          value={
            typeof metrics?.autocorrelation_ci95 === "number"
              ? `+/- ${num(metrics.autocorrelation_ci95, 4)}`
              : EM_DASH
          }
        />
        <KeyValue label="AC lag 1" value={signedOrDash(ac.lag1, 4)} />
        <KeyValue label="AC lag 2" value={signedOrDash(ac.lag2, 4)} />
        <KeyValue label="AC lag 3" value={signedOrDash(ac.lag3, 4)} />
        <KeyValue
          label="Ljung-Box Q"
          value={numberOrDash(metrics?.ljung_box?.statistic, 2)}
        />
        <KeyValue
          label="Ljung-Box df"
          value={
            typeof metrics?.ljung_box?.df === "number" ? String(metrics.ljung_box.df) : EM_DASH
          }
        />
        <KeyValue label="Ljung-Box p" value={pText(metrics?.ljung_box?.p_value)} />
      </div>
    </Panel>
  );
}

function OuPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const ou = metrics?.ou ?? {};
  return (
    <Panel>
      <PanelHeader
        title="Ornstein-Uhlenbeck calibration"
        eyebrow="AR(1) on demeaned log close: x(t+1) = phi * x(t) + e"
      />
      <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4">
        <KeyValue label="phi" value={numberOrDash(ou.phi, 5)} />
        <KeyValue label="Half-life (bars)" value={numberOrDash(ou.half_life_bars, 1)} />
        <KeyValue label="Speed (1 - phi)" value={numberOrDash(ou.speed, 5)} />
        <KeyValue label="R-squared" value={numberOrDash(ou.r_squared, 4)} />
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        Half-life is -ln(2) / ln(phi) when 0 &lt; phi &lt; 1; a value near or above the sample
        length means the window does not show a usable pull to a constant mean. A trending price
        can bias phi toward 1, so read this alongside the Hurst exponent and variance ratios.
      </p>
    </Panel>
  );
}

function MethodPanel() {
  return (
    <Panel>
      <PanelHeader title="How to read this" eyebrow="Formulas and limits" />
      <div className="space-y-3 p-4 text-[11px] leading-relaxed text-mist-400">
        <div className="flex items-start gap-2">
          <BookOpen className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Hurst exponent:</span> aggregated-variance scaling of
            non-overlapping block returns. H = 0.5 is a random walk; H &lt; 0.5 is anti-persistent
            (mean-reverting tilt); H &gt; 0.5 is persistent (trending tilt). Finite-sample bias
            exists and no significance test is attached here.
          </p>
        </div>
        <div className="flex items-start gap-2">
          <Activity className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Variance ratio:</span> VR(q) compares q-bar variance
            with q times one-bar variance. Values near 1 are random-walk-like; deviations are small
            in the spent caches, and costs are not included.
          </p>
        </div>
        <div className="flex items-start gap-2">
          <Gauge className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Efficiency ratio and entropy:</span> ER is the average
            |net move| / path length over 20-bar blocks (0 = noise, 1 = straight trend). Permutation
            entropy (order 3, normalised by ln 6) is near 1 when ordinal patterns are uniform.
          </p>
        </div>
        <p className="border-t border-ink-700/70 pt-3 text-mist-500">
          These are descriptive statistics on spent, reused windows, not a hypothesis test of a
          trading rule. They cannot validate an edge, and live/funded trading remains disabled.
        </p>
      </div>
    </Panel>
  );
}

export function MathDiagnosticsPage() {
  const [dataset, setDataset] = useState("xauusd_m15_dev");
  const query = useQuery({
    queryKey: ["math-diagnostics", dataset],
    queryFn: () => api.mathDiagnostics(dataset),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
  const refresh = () => void query.refetch();

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        <SafetyBanner />
        <Panel>
          <PanelHeader title="Mathematical diagnostics" eyebrow="Spent research caches only" />
          <LoadingBlock label="Computing sample statistics from the spent cache" />
        </Panel>
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        <SafetyBanner />
        <DatasetPanel
          payload={undefined}
          dataset={dataset}
          onSelect={setDataset}
          onRefresh={refresh}
          busy={query.isFetching}
        />
        <Panel>
          <PanelHeader title="Diagnostics unavailable" eyebrow="Read-only" danger />
          <div className="p-4">
            <ErrorNote
              title="Could not read mathematical diagnostics"
              detail={
                query.error instanceof Error
                  ? query.error.message
                  : "The dashboard API did not answer."
              }
            />
          </div>
        </Panel>
      </div>
    );
  }

  const payload = query.data;

  return (
    <div className="space-y-4">
      <SafetyBanner />
      <DatasetPanel
        payload={payload}
        dataset={dataset}
        onSelect={setDataset}
        onRefresh={refresh}
        busy={query.isFetching}
      />
      {!payload.available ? (
        <Panel>
          <PanelHeader title="Diagnostics unavailable" eyebrow="Read-only" danger />
          <div className="p-4">
            <ErrorNote
              title="This spent cache is not readable"
              detail={payload.reason ?? "The diagnostics service did not return usable bars."}
            />
          </div>
        </Panel>
      ) : (
        <>
          <StructurePanel payload={payload} />
          <div className="grid gap-4 xl:grid-cols-2">
            <VarianceRatioPanel metrics={payload.metrics} />
            <DistributionPanel metrics={payload.metrics} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <OuPanel metrics={payload.metrics} />
            <MethodPanel />
          </div>
        </>
      )}
    </div>
  );
}
