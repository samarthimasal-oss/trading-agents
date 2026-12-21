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

function pctText(value: number | null | undefined, digits = 3): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${num(value, digits)}%`
    : EM_DASH;
}

function signedPctOrDash(value: number | null | undefined, digits = 3): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${signed(value, digits)}%`
    : EM_DASH;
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
        <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3">
          <KeyValue
            label="Hurst (aggregated variance)"
            value={numberOrDash(metrics.hurst?.value, 3)}
            tone="text-gold-300"
          />
          <KeyValue
            label="Hurst DFA cross-check"
            value={numberOrDash(metrics.hurst_dfa?.value, 3)}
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
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead>
              <tr className="border-b border-ink-700/70 text-[10px] uppercase tracking-[0.14em] text-mist-600">
                <th className="px-4 py-2 font-medium">Horizon q</th>
                <th className="px-4 py-2 font-medium">VR(q)</th>
                <th className="px-4 py-2 font-medium">z (homoskedastic)</th>
                <th className="px-4 py-2 font-medium">p (homosk.)</th>
                <th className="px-4 py-2 font-medium">z (robust)</th>
                <th className="px-4 py-2 font-medium">p (robust)</th>
                <th className="px-4 py-2 font-medium">reading</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
                const robustP = item.p_value_robust ?? item.p_value;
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
                      {signedOrDash(item.z_homoskedastic ?? item.z, 2)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                      {pText(item.p_value_homoskedastic ?? item.p_value)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                      {signedOrDash(item.z_robust, 2)}
                    </td>
                    <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                      {pText(robustP)}
                    </td>
                    <td className="px-4 py-2.5 text-mist-400">{reading}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
            VR below 1 means q-bar moves vary less than q times one-bar variance (mean-reverting
            tilt); above 1 means they persist (trending tilt). The homoskedastic z assumes constant
            variance; the Lo-MacKinlay robust z allows heteroskedasticity. Neither adjusts for
            multiple horizons or datasets, and overlapping returns remain.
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

function ciText(interval: [number | null, number | null] | null | undefined): string {
  if (!interval || interval.length !== 2) return EM_DASH;
  const [low, high] = interval;
  if (typeof low !== "number" || typeof high !== "number") return EM_DASH;
  return `[${num(low, 4)}, ${num(high, 4)}]`;
}

function excludesText(
  interval: [number | null, number | null] | null | undefined,
  nullValue: number,
): string {
  if (!interval || interval.length !== 2) return EM_DASH;
  const [low, high] = interval;
  if (typeof low !== "number" || typeof high !== "number") return EM_DASH;
  if (low > nullValue || high < nullValue) return "Excludes null";
  return "Includes null";
}

function sameSideText(value: boolean | null | undefined): string {
  if (value === true) return "same side";
  if (value === false) return "flipped";
  return EM_DASH;
}

function RobustnessPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const boot = metrics?.bootstrap;
  const ci = boot?.ci95;
  const split = metrics?.split_half;
  const first = split?.first;
  const second = split?.second;
  const same = split?.same_side_of_null;

  const rows: Array<{
    label: string;
    point: number | null | undefined;
    interval: [number | null, number | null] | null | undefined;
    nullValue: number;
    nullLabel: string;
  }> = [
    {
      label: "Autocorrelation lag 1",
      point: metrics?.autocorrelation?.lag1,
      interval: ci?.autocorrelation_lag1,
      nullValue: 0,
      nullLabel: "0",
    },
    {
      label: "Variance ratio VR(2)",
      point: vrFor(metrics, 2)?.ratio,
      interval: ci?.variance_ratio_q2,
      nullValue: 1,
      nullLabel: "1",
    },
    {
      label: "Variance ratio VR(4)",
      point: vrFor(metrics, 4)?.ratio,
      interval: ci?.variance_ratio_q4,
      nullValue: 1,
      nullLabel: "1",
    },
  ];

  return (
    <Panel>
      <PanelHeader
        title="Robustness checks"
        eyebrow="Block-bootstrap intervals and split-half stability - descriptive, unadjusted"
      />
      <div className="grid gap-0 xl:grid-cols-2 xl:divide-x xl:divide-ink-700/70">
        <div className="min-w-0">
          <h3 className="px-4 pt-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-mist-500">
            Circular block bootstrap
          </h3>
          {!boot ? (
            <p className="px-4 py-4 text-xs text-mist-500">
              Not enough clean returns for bootstrap intervals.
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[420px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-ink-700/70 text-[10px] uppercase tracking-[0.14em] text-mist-600">
                      <th className="px-4 py-2 font-medium">Metric</th>
                      <th className="px-4 py-2 font-medium">Point</th>
                      <th className="px-4 py-2 font-medium">95% CI</th>
                      <th className="px-4 py-2 font-medium">Null</th>
                      <th className="px-4 py-2 font-medium">Reading</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((item) => (
                      <tr key={item.label} className="border-b border-ink-800/60 last:border-b-0">
                        <td className="px-4 py-2.5 text-mist-300">{item.label}</td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-100">
                          {signedOrDash(item.point, 4)}
                        </td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                          {ciText(item.interval)}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-mist-500">{item.nullLabel}</td>
                        <td className="px-4 py-2.5 text-mist-400">
                          <span className="flex items-center gap-1.5">
                            {item.interval ? (
                              <Badge
                                tone={excludesText(item.interval, item.nullValue) === "Excludes null" ? "warn" : "idle"}
                              >
                                {excludesText(item.interval, item.nullValue)}
                              </Badge>
                            ) : (
                              EM_DASH
                            )}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
                Circular block bootstrap, {boot.resamples ?? EM_DASH} resamples, block length{" "}
                {boot.block_length ?? EM_DASH}, seed {boot.seed ?? EM_DASH}. Intervals are
                unadjusted for multiple datasets and metrics and are on reused windows; an interval
                excluding the null is not a tradable edge.
              </p>
            </>
          )}
        </div>
        <div className="min-w-0 border-t border-ink-700/70 xl:border-t-0">
          <h3 className="px-4 pt-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-mist-500">
            Split-half stability
          </h3>
          {!split ? (
            <p className="px-4 py-4 text-xs text-mist-500">
              Not enough clean returns for split-half comparison.
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[420px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-ink-700/70 text-[10px] uppercase tracking-[0.14em] text-mist-600">
                      <th className="px-4 py-2 font-medium">Window</th>
                      <th className="px-4 py-2 font-medium">Returns</th>
                      <th className="px-4 py-2 font-medium">Hurst</th>
                      <th className="px-4 py-2 font-medium">VR(2)</th>
                      <th className="px-4 py-2 font-medium">AC(1)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      { label: "First half", part: first },
                      { label: "Second half", part: second },
                    ].map(({ label, part }) => (
                      <tr key={label} className="border-b border-ink-800/60 last:border-b-0">
                        <td className="px-4 py-2.5 text-mist-300">{label}</td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                          {part?.returns ?? EM_DASH}
                        </td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-100">
                          {numberOrDash(part?.hurst, 3)}
                        </td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                          {numberOrDash(part?.variance_ratio_q2, 3)}
                        </td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-mist-300">
                          {signedOrDash(part?.autocorrelation_lag1, 4)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center gap-2 border-t border-ink-700/70 px-4 py-2.5 text-[10px] text-mist-500">
                <span>Same side of null:</span>
                <Badge tone={same?.hurst ? "ok" : "warn"}>
                  Hurst vs 0.5: {sameSideText(same?.hurst)}
                </Badge>
                <Badge tone={same?.variance_ratio_q2 ? "ok" : "warn"}>
                  VR(2) vs 1: {sameSideText(same?.variance_ratio_q2)}
                </Badge>
                <Badge tone={same?.autocorrelation_lag1 ? "ok" : "warn"}>
                  AC(1) vs 0: {sameSideText(same?.autocorrelation_lag1)}
                </Badge>
              </div>
            </>
          )}
        </div>
      </div>
    </Panel>
  );
}

function VolatilityDynamicsPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const dynamics = metrics?.volatility_dynamics;
  const arch = dynamics?.arch_lm ?? [];
  const arch5 = arch.find((item) => item.lags === 5);
  const arch10 = arch.find((item) => item.lags === 10);
  const squaredAc = dynamics?.squared_autocorrelation ?? {};
  const squaredLb = dynamics?.squared_ljung_box ?? {};
  const leverage = dynamics?.leverage;
  const jb = metrics?.jarque_bera;

  return (
    <Panel>
      <PanelHeader
        title="Volatility dynamics and tails"
        eyebrow="ARCH effects, range volatility and fat tails - descriptive"
      />
      <div className="p-4">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <KeyValue
            label="Realized vol (close-close)"
            value={pctText(metrics?.volatility_per_bar_pct)}
          />
          <KeyValue label="Parkinson range vol" value={pctText(metrics?.parkinson_volatility_pct)} />
          <KeyValue
            label="Garman-Klass range vol"
            value={pctText(metrics?.garman_klass_volatility_pct)}
          />
          <KeyValue
            label="Rogers-Satchell range vol"
            value={pctText(metrics?.rogers_satchell_volatility_pct)}
          />
        </div>
        <div className="mt-4 grid grid-cols-2 gap-4 border-t border-ink-700/70 pt-4 sm:grid-cols-3">
          <KeyValue label="ARCH-LM Q(5)" value={numberOrDash(arch5?.statistic, 2)} />
          <KeyValue label="ARCH-LM p (5)" value={pText(arch5?.p_value)} />
          <KeyValue label="ARCH-LM p (10)" value={pText(arch10?.p_value)} />
          <KeyValue label="Squared-return AC(1)" value={signedOrDash(squaredAc.lag1, 4)} />
          <KeyValue label="Squared Ljung-Box p" value={pText(squaredLb.p_value)} />
          <KeyValue label="Jarque-Bera p" value={pText(jb?.p_value)} />
          <KeyValue
            label="Return vs next squared corr."
            value={signedOrDash(leverage?.return_next_squared_correlation, 4)}
          />
          <KeyValue
            label="Down/up next |return| ratio"
            value={numberOrDash(leverage?.down_vs_up_next_abs_ratio, 3)}
          />
          <KeyValue label="Jarque-Bera statistic" value={numberOrDash(jb?.statistic, 1)} />
        </div>
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        ARCH-LM is observations x R-squared from regressing squared demeaned returns on 5 or 10
        of its own lags; a small p rejects constant variance. The Garman-Klass and
        Rogers-Satchell estimators combine each bar's open, high, low and close and are
        unavailable when open is missing. A down/up next-|return| ratio above 1 means larger
        absolute moves followed down bars. These describe dependence in variance, not a
        direction or timing rule.
      </p>
    </Panel>
  );
}

function TailRiskPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const tail = metrics?.tail_risk;

  return (
    <Panel>
      <PanelHeader
        title="Tail risk and normality"
        eyebrow="Empirical one-bar losses and fat tails - inspected window only"
      />
      <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4">
        <KeyValue label="Historical VaR 95% (1 bar)" value={pctText(tail?.var_95_pct)} />
        <KeyValue
          label="Expected shortfall 95%"
          value={pctText(tail?.expected_shortfall_95_pct)}
        />
        <KeyValue label="Historical VaR 99% (1 bar)" value={pctText(tail?.var_99_pct)} />
        <KeyValue
          label="Expected shortfall 99%"
          value={pctText(tail?.expected_shortfall_99_pct)}
        />
        <KeyValue label="Worst bar" value={signedPctOrDash(tail?.worst_bar_pct)} />
        <KeyValue label="Best bar" value={signedPctOrDash(tail?.best_bar_pct)} />
        <KeyValue
          label="Downside deviation (below 0)"
          value={pctText(tail?.downside_semideviation_pct)}
        />
        <KeyValue label="Jarque-Bera p (normality)" value={pText(metrics?.jarque_bera?.p_value)} />
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        VaR and expected shortfall are historical one-bar loss magnitudes from the empirical
        return quantiles (positive = loss, negative if the lower tail is still a gain). They
        describe this spent window only, ignore multi-bar moves, positions, spread, commission
        and slippage, and are not a risk limit or forecast. Jarque-Bera tests Gaussian skewness
        and kurtosis (df 2); a tiny p rejects normality, which is why normal-theory z-scores
        overstate evidence on these windows.
      </p>
    </Panel>
  );
}

function VolatilityScalingPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const scaling = metrics?.volatility_scaling;
  const arch = scaling?.arch_lm ?? [];
  const arch5 = arch.find((item) => item.lags === 5);
  const arch10 = arch.find((item) => item.lags === 10);

  return (
    <Panel>
      <PanelHeader
        title="EWMA volatility scaling"
        eyebrow="Causal z-scores and re-tested volatility clustering"
      />
      <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4">
        <KeyValue label="EWMA decay (lambda)" value={numberOrDash(scaling?.ewma_decay, 2)} />
        <KeyValue
          label="Warmup bars (seed)"
          value={numberOrDash(scaling?.warmup_observations, 0)}
        />
        <KeyValue
          label="Standardized observations"
          value={numberOrDash(scaling?.observations, 0)}
        />
        <KeyValue
          label="Latest EWMA vol / bar"
          value={pctText(scaling?.latest_ewma_volatility_pct)}
        />
        <KeyValue label="ARCH-LM Q(5) scaled" value={numberOrDash(arch5?.statistic, 2)} />
        <KeyValue label="ARCH-LM p (5) scaled" value={pText(arch5?.p_value)} />
        <KeyValue label="ARCH-LM p (10) scaled" value={pText(arch10?.p_value)} />
        <KeyValue
          label="Squared-return AC(1) scaled"
          value={signedOrDash(scaling?.squared_autocorrelation_lag1, 4)}
        />
        <KeyValue
          label="Squared Ljung-Box p scaled"
          value={pText(scaling?.squared_ljung_box_p)}
        />
        <KeyValue
          label="Standardized AC(1)"
          value={signedOrDash(scaling?.autocorrelation_lag1, 4)}
        />
        <KeyValue
          label="VR(2) scaled"
          value={numberOrDash(scaling?.variance_ratio_q2, 3)}
        />
        <KeyValue
          label="VR(2) robust p scaled"
          value={pText(scaling?.variance_ratio_q2_p_robust)}
        />
        <KeyValue
          label="Standardized excess kurtosis"
          value={numberOrDash(scaling?.excess_kurtosis, 2)}
        />
        <KeyValue
          label="Jarque-Bera p (scaled)"
          value={pText(scaling?.jarque_bera?.p_value)}
        />
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        Each return is divided by the square root of a causal EWMA variance seeded on the
        first 30 squared returns (lambda 0.94), then the clustering checks are repeated.
        Where clustering was purely volatility scaling the ARCH-LM and squared-return
        portmanteau p-values rise sharply; remaining fat tails or dependence mean
        i.i.d. normal-theory z-scores are still unreliable. The latest EWMA volatility is
        the last estimated per-bar sigma in this window, not a forecast or limit.
      </p>
    </Panel>
  );
}

function tailCounts(
  exceedances: number | null | undefined,
  observations: number | null | undefined,
): string {
  if (
    typeof exceedances !== "number" ||
    !Number.isFinite(exceedances) ||
    typeof observations !== "number" ||
    !Number.isFinite(observations)
  ) {
    return EM_DASH;
  }
  return `${num(exceedances, 0)} / ${num(observations, 0)}`;
}

function ExtremeTailRiskPanel({ metrics }: { metrics: MathMetrics | undefined }) {
  const extreme = metrics?.extreme_tail_risk;
  const lossCounts = tailCounts(extreme?.loss_exceedances, extreme?.loss_observations);
  const gainCounts = tailCounts(extreme?.gain_exceedances, extreme?.gain_observations);

  return (
    <Panel>
      <PanelHeader
        title="Extreme-value tails"
        eyebrow="Hill tail indices and Pareto EVT 99% loss - descriptive"
      />
      <div className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4">
        <KeyValue
          label="Loss Hill tail index"
          value={numberOrDash(extreme?.loss_hill_tail_index, 3)}
        />
        <KeyValue
          label="Gain Hill tail index"
          value={numberOrDash(extreme?.gain_hill_tail_index, 3)}
        />
        <KeyValue
          label="Loss 90th-pct threshold"
          value={pctText(extreme?.loss_threshold_pct)}
        />
        <KeyValue
          label="Gain 90th-pct threshold"
          value={pctText(extreme?.gain_threshold_pct)}
        />
        <KeyValue label="EVT VaR 99% (Pareto)" value={pctText(extreme?.evt_var_99_pct)} />
        <KeyValue
          label="EVT ES 99% (Pareto)"
          value={pctText(extreme?.evt_expected_shortfall_99_pct)}
        />
        <KeyValue label="Loss exceedances / obs" value={lossCounts} />
        <KeyValue label="Gain exceedances / obs" value={gainCounts} />
      </div>
      <p className="border-t border-ink-700/70 px-4 py-2.5 text-[10px] leading-relaxed text-mist-600">
        Hill indices fit the top 10% of each side&apos;s observations; a lower index means a
        heavier tail, and indices above 2 imply finite variance under the Pareto model. The
        EVT 99% loss extrapolates the fitted loss tail from its threshold to a 1% per-bar
        probability using the total bar count, with expected shortfall alpha / (alpha - 1)
        times VaR. Fits need at least 50 observations per side; compare with the historical
        VaR and ES above. These are uncalibrated descriptive tail fits on a spent window,
        not a forecast, risk limit or signal.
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
            non-overlapping block returns, cross-checked with order-1 detrended fluctuation
            analysis (DFA) on the return profile. H = 0.5 is a random walk; H &lt; 0.5 is
            anti-persistent (mean-reverting tilt); H &gt; 0.5 is persistent (trending tilt).
            Finite-sample bias exists and no significance test is attached here.
          </p>
        </div>
        <div className="flex items-start gap-2">
          <Activity className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Variance ratio:</span> VR(q) compares q-bar variance
            with q times one-bar variance. Values near 1 are random-walk-like; deviations are small
            in the spent caches, and costs are not included. The robust z uses the Lo-MacKinlay
            heteroskedasticity-consistent variance; neither z corrects for multiple testing.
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
        <div className="flex items-start gap-2">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Robustness:</span> circular block bootstrap resamples
            whole blocks to preserve local dependence, and split-half repeats H, VR(2) and AC(1) on
            each half to expose instability. A sign flip between halves or an unadjusted interval
            excluding the null is a warning sign, not a signal.
          </p>
        </div>
        <div className="flex items-start gap-2">
          <Activity className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">Volatility and tails:</span> ARCH-LM and
            squared-return Ljung-Box check whether variance is constant; the range estimators
            cross-check realized volatility, and historical VaR/ES plus Jarque-Bera summarise
            tail risk. Small p-values here mean the i.i.d. Gaussian assumptions behind simple
            z-tests are unreliable, not that direction can be forecast.
          </p>
        </div>
        <div className="flex items-start gap-2">
          <Activity className="mt-0.5 h-3.5 w-3.5 shrink-0 text-gold-400" aria-hidden />
          <p>
            <span className="text-mist-200">EWMA scaling and EVT tails:</span> returns are
            standardised by a causal EWMA variance (lambda 0.94) and the clustering checks
            repeated, showing how much dependence is volatility scaling alone. Hill indices
            fit the top 10% of losses and gains; a Pareto EVT estimate extrapolates the loss
            tail to a 1% per-bar quantile. Both are uncalibrated descriptive fits on spent
            windows, not risk limits or signals.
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
            <VolatilityDynamicsPanel metrics={payload.metrics} />
            <TailRiskPanel metrics={payload.metrics} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <VolatilityScalingPanel metrics={payload.metrics} />
            <ExtremeTailRiskPanel metrics={payload.metrics} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <OuPanel metrics={payload.metrics} />
            <MethodPanel />
          </div>
          <RobustnessPanel metrics={payload.metrics} />
        </>
      )}
    </div>
  );
}
