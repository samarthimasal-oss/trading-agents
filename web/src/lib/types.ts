export type Nullable<T> = T | null;

export interface Account {
  login?: number;
  balance?: number;
  equity?: number;
  margin?: number;
  free_margin?: number;
  margin_level?: number;
  profit?: number;
  currency?: string;
  available?: boolean;
  reason?: string;
}

export interface Position {
  ticket: number;
  symbol: string;
  type?: number;
  side?: string;
  volume: number;
  price_open: number;
  price_current?: number;
  sl?: number;
  tp?: number;
  profit?: number;
  swap?: number;
  magic?: number;
  comment?: string;
  time?: number;
}

export interface Order {
  ticket: number;
  symbol: string;
  side?: string;
  volume_current?: number;
  price_open?: number;
  sl?: number;
  tp?: number;
  magic?: number;
}

export interface RunnerStatus {
  available?: boolean;
  mode: string;
  pid: number | null;
  started: number | null;
  stale?: boolean;
  stopped_pid?: number;
  state_file?: string;
  reason?: string | null;
  config?: string;
}

export interface AILiveSnapshot {
  available: boolean;
  reason?: string | null;
  mode: string | null;
  ts: number | null;
  age_seconds: number | null;
  stale: boolean;
  ai: Partial<AIVetoStatus> | null;
  v2: { enabled?: boolean; approved?: string[] } | null;
}

export interface AIVetoStatus {
  enabled: boolean;
  loaded: boolean;
  model_path: string;
  metadata_path: string;
  version: string;
  threshold: number;
  fail_closed: boolean;
  min_oos_auc: number;
  oos: { auc?: number; trades?: number; period?: string; [key: string]: unknown };
  trained_at?: string;
  feature_names?: string[];
  error: string;
  evaluations: number;
  vetoes: number;
  allows: number;
  last_reason: string;
  role: string;
  config_error?: string;
  live?: AILiveSnapshot;
  stale_after_seconds?: number;
}

export interface AIStatusPayload {
  ai: AIVetoStatus;
}

export interface GuardianState {
  available?: boolean;
  reason?: string;
  day?: string | null;
  day_start_equity?: number | null;
  halted_day?: string | null;
  halt_reason?: string;
  halted_at?: number | null;
  updated?: number | null;
}

export interface RiskLimits {
  risk_percent_per_trade?: number;
  fixed_lot?: number;
  max_positions?: number;
  max_open_same_symbol?: number;
  max_daily_loss_percent?: number;
  max_equity_drawdown_percent?: number;
  max_spread_points?: number;
  max_notional_leverage_per_position?: number;
  partial_close_enabled?: boolean;
  partial_close_at_r?: number;
  partial_close_pct?: number;
  time_stop_minutes?: number;
  breakeven_atr?: number;
  trailing_atr?: number;
  trailing_step_atr?: number;
  min_gap_seconds_between_same_symbol_trades?: number;
  trading_hours_utc?: number[];
  dead_market_atr_ratio?: number;
  max_spread_points_by_symbol?: Record<string, number>;
}

export interface GovernorLimits {
  max_risk_percent_per_trade?: number;
  max_daily_loss_percent?: number;
  max_equity_drawdown_percent?: number;
  max_positions?: number;
  max_same_symbol?: number;
  max_gross_leverage?: number;
  max_daily_trades?: number;
  max_loss_streak?: number;
  soft_loss_streak?: number;
  min_rr?: number;
  max_spread_points?: number;
}

export interface GovernorSnapshot {
  available?: boolean;
  state_file?: string;
  emergency: boolean;
  emergency_reason?: string;
  locked_out: boolean;
  lockout_until?: number;
  loss_streak?: number;
  trades_today?: number;
  day?: string;
  day_start_equity?: number;
  peak_equity?: number;
  pending_stop?: boolean;
  pending_resume?: boolean;
  limits: GovernorLimits;
  error?: string;
}

export interface RiskSnapshot {
  limits: RiskLimits;
  guardian: GuardianState;
  governor?: GovernorSnapshot;
  account: Account;
  open_positions: number;
  equity?: number;
  day?: string;
  daily_loss_limit_usd?: number | null;
  daily_pnl?: number | null;
  daily_pnl_source?: string | null;
  daily_loss_used_pct?: number | null;
  drawdown_from_peak_pct?: number | null;
  peak_equity?: number | null;
  peak_equity_ts?: number | null;
  magic?: number;
  runner: RunnerStatus;
}

export interface HealthCheck {
  ok?: boolean;
  required?: boolean;
  listening?: boolean;
  detail?: string;
  host?: string;
  port?: number;
  latency_ms?: number;
  mode?: string;
  pid?: number | null;
  config?: string;
  stale?: boolean;
  path?: string;
}

export interface Health {
  status: "ok" | "degraded";
  ts: number;
  uptime_seconds: number;
  checks: Record<string, HealthCheck>;
}

export interface Decision {
  ts: number;
  symbol: string;
  action: string;
  direction?: number;
  volume?: number;
  sl?: number;
  tp?: number;
  strength?: number;
  confidence?: number;
  reason?: string;
  executed?: number;
}

export interface JournalEvent {
  ts: number;
  kind: string;
  symbol?: string;
  detail?: string;
  retcode?: number;
  price?: number;
  volume?: number;
}

export interface EquityPoint {
  ts: number;
  equity: number;
  balance: number;
  margin?: number;
  floating?: number;
}

export interface CommitteeSymbol {
  price?: number;
  atr?: number;
  spread?: number;
  regime?: number | string;
  direction?: number;
  strength?: number;
  confidence?: number;
  action?: string;
  why?: string;
  agents?: Record<string, number>;
  kronos_direction?: number;
  kronos_summary?: string | null;
  kronos_agreement?: number;
  kronos_runs?: number;
  news?: string;
  htf?: unknown[];
  forecast_candles?: number[][];
}

export interface CommitteeDecision {
  ts: number;
  symbol?: string;
  action?: string;
  direction?: number;
  volume?: number;
  reason?: string;
  executed?: number;
}

export interface Committee {
  available: boolean;
  reason?: string;
  stale?: boolean;
  age_seconds?: number | null;
  mode?: string;
  equity?: number;
  daily_pnl?: number;
  symbols: Record<string, CommitteeSymbol>;
  warning?: string | null;
  decisions?: CommitteeDecision[];
  decisions_available?: boolean;
  decisions_reason?: string | null;
}

export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume?: number;
}

export interface MarketQuote {
  symbol: string;
  requested_symbol?: string;
  bid: number;
  ask: number;
  digits: number;
  point: number;
  spread_points: number;
  time: number;
}

export interface MarketFeatures {
  available: boolean;
  reason?: string;
  last_close?: number;
  ema_fast?: number;
  ema_slow?: number;
  rsi?: number;
  atr?: number;
  range_high?: number;
  range_low?: number;
  structure?: string;
  regime?: string;
  bars?: number;
}

export interface KronosSnapshot {
  available: boolean;
  reason?: string;
  stale?: boolean;
  age_seconds?: number | null;
  timeframe?: string;
  direction?: number | null;
  move?: number | null;
  move_next?: number | null;
  path_high?: number | null;
  path_low?: number | null;
  base_close?: number | null;
  base_ts?: number | null;
  summary?: string | null;
  ood?: boolean | null;
  forecast_candles?: number[][];
  warning?: string | null;
  source?: string;
}

export interface NewsEvent {
  ts: number;
  title?: string;
  currency?: string;
  impact?: string;
  blocking?: boolean;
  [key: string]: unknown;
}

export interface NewsBlock {
  available: boolean;
  enabled?: boolean;
  stale?: boolean;
  blocked: boolean;
  events: NewsEvent[];
  upcoming?: NewsEvent[];
  warning?: string | null;
  reason?: string;
  calendar_age_seconds?: number | null;
}

export interface MarketOverview {
  symbol: string;
  timeframe: string;
  ts: number;
  quote: MarketQuote;
  features: MarketFeatures;
  session: string;
  kronos: KronosSnapshot;
  news: NewsBlock;
  spread: { points: number; limit_points: number | null; ok: boolean };
  tradable: boolean;
  reasons: string[];
  candles: Candle[];
  candle_error?: string | null;
}

export interface StrategySignal {
  strategy: string;
  symbol: string;
  timeframe: string;
  direction: number;
  entry: number;
  stop: number;
  target: number;
  rr: number;
  confidence: number;
  expires_at: number;
  setup_id: string;
  evidence: string[];
  invalidators: string[];
  regime?: string;
  session?: string;
  bar_time: number;
  status?: "selected" | "rejected";
  reject_reason?: string | null;
  score?: number;
}

export interface SignalScan {
  available: boolean;
  symbol: string;
  timeframe: string;
  generated_at: number;
  last_closed_bar: number;
  forming_bar_time: number;
  bars: number;
  closed_bars_only: boolean;
  spread_points: number | null;
  spread_source: string;
  spread_assumed_zero: boolean;
  engines: Array<{ name: string; enabled: boolean; proposals: number }>;
  proposals: StrategySignal[];
  selected: StrategySignal[];
  rejections: Record<string, number>;
  config_source: string;
  research_only: boolean;
}

export interface ReplayTrade {
  strategy: string;
  symbol: string;
  direction: number;
  entry_time: number;
  exit_time: number;
  entry: number;
  exit: number;
  r_net: number;
  mfe_r: number;
  mae_r: number;
  bars_held: number;
  exit_reason: string;
  session: string;
  regime: string;
  confidence: number;
}

export interface ReplayMetrics {
  strategy?: string;
  trades: number;
  wins?: number;
  losses?: number;
  win_rate: number;
  total_r: number;
  expectancy_r: number;
  profit_factor: number | null;
  max_drawdown_r?: number;
  avg_mfe_r?: number;
  avg_mae_r?: number;
  exit_reasons?: Record<string, number>;
}

export interface StrategyReplay {
  available: boolean;
  symbol: string;
  timeframe: string;
  generated_at: number;
  last_closed_bar: number;
  forming_bar_time: number;
  bars: number;
  closed_bars_only: boolean;
  data_note: string;
  spread_points: number;
  slippage_points: number;
  spread_source: string;
  proposals: number;
  selected: number;
  rejections: Record<string, number>;
  combined: ReplayMetrics;
  by_strategy: Record<string, ReplayMetrics>;
  by_session: Record<string, ReplayMetrics>;
  equity_curve: number[];
  trades: ReplayTrade[];
  trades_total: number;
  research_only: boolean;
  validation: { walkforward_passed: boolean; note: string };
}

export interface JournalStats {
  available?: boolean;
  reason?: string | null;
  decisions?: number;
  executed?: number;
  filled_orders?: number;
  equity_points?: number;
  fill_requests?: number;
  filled_fills?: number;
  avg_slippage_points?: number | null;
  p90_slippage_points?: number | null;
  avg_latency_ms?: number | null;
}

export interface FillRecord {
  ts: number;
  symbol: string;
  side: string;
  volume: number;
  requested_price: number | null;
  filled_price: number | null;
  spread_points: number | null;
  slippage_points: number | null;
  latency_ms: number | null;
  retcode: number | null;
  check_retcode?: number | null;
  order_id?: number | null;
  deal_id?: number | null;
  position_id?: number | null;
  status: string;
  magic?: number | null;
  comment?: string | null;
  detail?: string | null;
}

export interface Overview {
  type: string;
  ts: number;
  account: Account;
  positions: Position[];
  positions_count: number | null;
  orders_count: number | null;
  runner: RunnerStatus;
  risk: RiskSnapshot | { available: false; reason: string };
  bridge: HealthCheck;
  journal: JournalStats;
  health: { bridge: boolean; runner: string | null; account: boolean };
  committee: Committee;
  decisions: Decision[];
  decisions_available?: boolean;
  decisions_reason?: string | null;
  events: JournalEvent[];
  events_available?: boolean;
  events_reason?: string | null;
  equity: EquityPoint[];
  equity_available?: boolean;
  equity_reason?: string | null;
  strategies: StrategyList | { available: false; reason: string };
  generated_at: number;
}

export interface Strategy {
  name: string;
  description: string;
  enabled: boolean;
  configured_enabled: boolean;
  weight: number;
  params: Record<string, unknown>;
  editable_params?: string[];
  overrides: Record<string, unknown>;
  research_only: boolean;
}

export interface StrategyList {
  strategies: Strategy[];
  research_only: boolean;
  live_path: string;
  overrides_available?: boolean;
  overrides_reason?: string | null;
  section: Record<string, unknown>;
  validated: boolean;
  validation_note: string;
}

export interface PublicSettings {
  trading: Record<string, unknown>;
  risk: Record<string, unknown>;
  mt5: Record<string, unknown> & {
    password_present?: boolean;
  };
  kronos: Record<string, unknown>;
  news: Record<string, unknown>;
  telegram: Record<string, unknown> & { bot_token_present?: boolean };
  ea: Record<string, unknown> & { token_present?: boolean };
  strategies: Record<string, unknown>;
}

export interface SettingsPayload {
  settings: PublicSettings;
  meta: { config_path: string; restart_required: boolean; secrets: string };
}

export interface BacktestMetrics {
  available: boolean;
  reason?: string;
  trades?: number | null;
  wins?: number | null;
  losses?: number | null;
  win_rate?: number | null;
  total_r?: number | null;
  expectancy_r?: number | null;
  profit_factor?: number | null;
  max_drawdown_r?: number | null;
  max_consecutive_losses?: number | null;
  sharpe?: number | null;
  avg_mfe_r?: number | null;
  avg_mae_r?: number | null;
  exit_reasons?: Record<string, number>;
}

export interface BacktestGate {
  name?: string;
  passed?: boolean;
  skipped?: boolean;
  detail?: string;
  status?: string;
}

export interface BacktestArtifact {
  name: string;
  path: string;
  available: boolean;
  reason?: string;
  created?: number;
  passed?: boolean | null;
  data_note?: string | null;
  oos?: BacktestMetrics;
  holdout?: BacktestMetrics;
  folds?: Array<{
    index?: number | null;
    test_start?: unknown;
    test_end?: unknown;
    metrics: BacktestMetrics;
  }>;
  gates?: BacktestGate[];
  gate_counts?: { pass: number; fail: number; skip: number };
  monte_carlo?: Record<string, unknown> | null;
  sensitivity?: unknown[] | null;
  config?: Record<string, unknown>;
  split?: Record<string, unknown>;
  holdout_window?: Record<string, unknown>;
}

export interface BacktestJob {
  id: string;
  created: number;
  updated: number;
  status: string;
  params?: Record<string, unknown>;
  pid?: number | null;
  result_path?: string;
  log_path?: string;
  error?: string;
}

export interface BacktestsPayload {
  jobs: BacktestJob[];
  queue?: { queued: number; running: number; cap: number };
  artifacts: BacktestArtifact[];
  available: boolean;
  note: string;
}

export interface BacktestJobDetail {
  job: BacktestJob & {
    artifact?: BacktestArtifact | null;
    log_tail?: string | null;
  };
}

export interface KronosStatBlock {
  graded: number;
  hits: number;
  hit_rate: number | null;
  avg_realized_pct: number | null;
  avg_error_pct: number | null;
}

export interface KronosCalibrationBin {
  bin: number;
  low: number | null;
  high: number | null;
  count: number;
  mean_predicted: number | null;
  observed: number | null;
}

export interface KronosCalibration {
  n: number;
  brier: number | null;
  ece: number | null;
  base_rate: number | null;
  bins: KronosCalibrationBin[];
}

export interface KronosRecentCall {
  symbol: string | null;
  tf: string | null;
  dir: number | null;
  hit: number | null;
  horizon: number;
  realized_pct: number | null;
  agreement: number | null;
  runs: number | null;
  graded_at: number | null;
}

export interface KronosScorecardPayload {
  available: boolean;
  reason?: string;
  source?: string;
  has_data?: boolean;
  updated?: number | null;
  graded?: number;
  hits?: number;
  hit_rate?: number | null;
  recent_hit_rate?: number | null;
  recent_graded?: number;
  avg_realized_pct?: number | null;
  avg_error_pct?: number | null;
  pending?: number;
  by_tf?: Record<string, KronosStatBlock>;
  by_horizon?: Record<string, KronosStatBlock>;
  calibration?: KronosCalibration;
  calibration_by_horizon?: Record<string, KronosCalibration>;
  agreement_split?: { unanimous: KronosStatBlock; split: KronosStatBlock } | null;
  recent?: KronosRecentCall[];
}

export interface TrialStatusPayload {
  available: boolean;
  source?: string;
  reason?: string;
  as_of_utc?: string;
  trial_id?: string;
  registered?: boolean;
  decision?: string | null;
  source_digest_matches?: boolean;
  cutoff_utc?: string;
  earliest_evaluation_utc?: string;
  evaluation_open?: boolean;
  cache_tag?: string;
  bar_cache_exists?: boolean;
  signal_cache_exists?: boolean;
  cache_status?: string;
  fresh_bars?: number;
  cache_period?: string[];
}

export interface EdgeTrialSummary {
  trial_id: string;
  family: string;
  timeframe?: string | null;
  symbols?: string[];
  decision: string;
  revision?: number | null;
  period?: string[] | null;
  created_at?: string | null;
}

export interface EdgeEvidence {
  available: boolean;
  source: string;
  reason?: string;
  unique_trials?: number;
  failed?: number;
  pending?: number;
  passed?: number;
  other?: number;
  trials?: EdgeTrialSummary[];
}

export interface EdgeEngineRow {
  name: string;
  decision: string;
  live: boolean;
}

export interface EdgeEngines {
  available: boolean;
  source: string;
  reason?: string;
  updated?: string | null;
  total?: number;
  live_promoted?: number;
  research_only?: number;
  engines?: EdgeEngineRow[];
}

export interface EdgeAdaptation {
  available: boolean;
  source: string;
  reason?: string;
  note?: string;
  signal?: {
    model?: string;
    consensus_threshold?: number | null;
    weights?: Record<string, number | null>;
    ema_fast?: number | null;
    ema_slow?: number | null;
    atr_period?: number | null;
    kronos_enabled?: boolean | null;
    kronos_timeframes?: string[];
    kronos_runs?: number | null;
    kronos_min_agreement?: number | null;
    news_filter_enabled?: boolean | null;
    news_window_before_min?: number | null;
    news_window_after_min?: number | null;
    news_min_impact?: string | null;
  };
  risk?: {
    risk_per_trade_pct?: number | null;
    max_leverage?: number | null;
    max_positions?: number | null;
    max_same_symbol?: number | null;
    daily_loss_limit_pct?: number | null;
    max_drawdown_pct?: number | null;
    max_spread_points?: number | null;
    xauusd_max_spread_points?: number | null;
    trading_hours_utc?: number[] | null;
  };
  management?: {
    stop_atr?: number | null;
    target_atr?: number | null;
    breakeven_atr?: number | null;
    trailing_atr?: number | null;
    trailing_step_atr?: number | null;
    partial_close_enabled?: boolean | null;
    partial_close_at_r?: number | null;
    partial_close_pct?: number | null;
    time_stop_minutes?: number | null;
    dead_market_atr_ratio?: number | null;
    same_symbol_cooldown_seconds?: number | null;
  };
  guards?: {
    ai_veto_enabled?: boolean;
    ai_veto_role?: string;
    v2_pipeline_enabled?: boolean;
    ea_allow_live?: boolean;
    require_llm_approval?: boolean;
    funded_trial_id?: string | null;
  };
}

export interface EdgeStatusPayload {
  available: boolean;
  reason?: string;
  as_of_utc?: string;
  verdict?: {
    code: string;
    label: string;
    state: "live" | "validated" | "none" | "pending" | "unknown" | string;
    live?: boolean | null;
    detail: string;
  };
  evidence?: EdgeEvidence;
  engines?: EdgeEngines;
  adaptation?: EdgeAdaptation;
  trial?: TrialStatusPayload;
}

export interface MathDataset {
  key: string;
  label: string;
  symbol: string;
  timeframe: string;
  window: string;
  source: string;
  available: boolean;
  spent_cache: boolean;
  trial_data: boolean;
}

export interface MathVarianceRatio {
  q: number;
  ratio: number;
  z?: number | null;
  p_value?: number | null;
  se?: number | null;
  z_homoskedastic?: number | null;
  p_value_homoskedastic?: number | null;
  z_robust?: number | null;
  p_value_robust?: number | null;
  se_robust?: number | null;
}

export interface MathBootstrapInterval {
  method?: string;
  resamples?: number;
  block_length?: number;
  seed?: number;
  ci95?: {
    autocorrelation_lag1?: [number | null, number | null] | null;
    variance_ratio_q2?: [number | null, number | null] | null;
    variance_ratio_q4?: [number | null, number | null] | null;
  } | null;
}

export interface MathSplitHalf {
  first?: {
    returns?: number;
    hurst?: number | null;
    variance_ratio_q2?: number | null;
    autocorrelation_lag1?: number | null;
  } | null;
  second?: {
    returns?: number;
    hurst?: number | null;
    variance_ratio_q2?: number | null;
    autocorrelation_lag1?: number | null;
  } | null;
  same_side_of_null?: {
    hurst?: boolean | null;
    variance_ratio_q2?: boolean | null;
    autocorrelation_lag1?: boolean | null;
  } | null;
}

export interface MathArchLm {
  lags?: number;
  observations?: number;
  r_squared?: number | null;
  statistic?: number | null;
  p_value?: number | null;
}

export interface MathVolatilityDynamics {
  arch_lm?: MathArchLm[];
  squared_autocorrelation?: Record<string, number | null>;
  squared_ljung_box?: {
    statistic?: number | null;
    df?: number | null;
    p_value?: number | null;
  } | null;
  leverage?: {
    return_next_squared_correlation?: number | null;
    down_vs_up_next_abs_ratio?: number | null;
    down_observations?: number;
    up_observations?: number;
  } | null;
}

export interface MathTailRisk {
  var_95_pct?: number | null;
  expected_shortfall_95_pct?: number | null;
  var_99_pct?: number | null;
  expected_shortfall_99_pct?: number | null;
  worst_bar_pct?: number | null;
  best_bar_pct?: number | null;
  downside_semideviation_pct?: number | null;
  quantiles_pct?: Record<string, number | null> | null;
}

export interface MathVolatilityScaling {
  ewma_decay?: number;
  warmup_observations?: number;
  observations?: number;
  latest_ewma_volatility_pct?: number | null;
  skew?: number | null;
  excess_kurtosis?: number | null;
  jarque_bera?: MathJarqueBera | null;
  autocorrelation_lag1?: number | null;
  variance_ratio_q2?: number | null;
  variance_ratio_q2_p_robust?: number | null;
  squared_autocorrelation_lag1?: number | null;
  squared_ljung_box_p?: number | null;
  arch_lm?: MathArchLm[];
}

export interface MathExtremeTailRisk {
  tail_fraction?: number | null;
  evt_probability?: number | null;
  observations?: number | null;
  loss_observations?: number | null;
  loss_exceedances?: number | null;
  loss_threshold_pct?: number | null;
  loss_hill_tail_index?: number | null;
  evt_var_99_pct?: number | null;
  evt_expected_shortfall_99_pct?: number | null;
  gain_observations?: number | null;
  gain_exceedances?: number | null;
  gain_threshold_pct?: number | null;
  gain_hill_tail_index?: number | null;
}

export interface MathJarqueBera {
  statistic?: number | null;
  df?: number | null;
  p_value?: number | null;
}

export interface MathMetrics {
  drift_per_bar_pct?: number | null;
  volatility_per_bar_pct?: number | null;
  parkinson_volatility_pct?: number | null;
  garman_klass_volatility_pct?: number | null;
  rogers_satchell_volatility_pct?: number | null;
  skew?: number | null;
  excess_kurtosis?: number | null;
  jarque_bera?: MathJarqueBera | null;
  autocorrelation?: Record<string, number | null>;
  autocorrelation_ci95?: number | null;
  ljung_box?: {
    statistic?: number | null;
    df?: number | null;
    p_value?: number | null;
  };
  variance_ratio?: MathVarianceRatio[];
  hurst?: {
    value?: number | null;
    r_squared?: number | null;
    method?: string;
    block_sizes?: number[];
  } | null;
  hurst_dfa?: {
    value?: number | null;
    r_squared?: number | null;
    method?: string;
    scales?: number[];
  } | null;
  ou?: {
    phi?: number | null;
    half_life_bars?: number | null;
    r_squared?: number | null;
    speed?: number | null;
  } | null;
  efficiency_ratio?: number | null;
  permutation_entropy?: number | null;
  bootstrap?: MathBootstrapInterval | null;
  split_half?: MathSplitHalf | null;
  volatility_dynamics?: MathVolatilityDynamics | null;
  tail_risk?: MathTailRisk | null;
  volatility_scaling?: MathVolatilityScaling | null;
  extreme_tail_risk?: MathExtremeTailRisk | null;
}

export interface MathDiagnosticsPayload {
  available: boolean;
  reason?: string;
  dataset?: string;
  label?: string;
  symbol?: string;
  timeframe?: string;
  window?: string;
  source?: string;
  spent_cache?: boolean;
  trial_data?: boolean;
  note?: string;
  default_dataset?: string;
  datasets?: MathDataset[];
  as_of_utc?: string;
  observations?: number;
  returns?: number;
  period?: string[] | null;
  last_close?: number | null;
  metrics?: MathMetrics;
  structure?: {
    code: string;
    label: string;
    detail?: string;
  };
}

export interface LearningTrade {
  position_id: number;
  symbol: string;
  side: string;
  volume: number;
  entry_price: number;
  exit_price: number;
  net: number;
  open_time: number;
  close_time: number;
  magic: number;
  comment?: string;
  sl?: number | null;
  tp?: number | null;
  session: string;
  is_bot: boolean;
  realized_r: number | null;
  risk_basis: string | null;
  digits?: number | null;
}

export interface LearningMetrics {
  closed_trades: number;
  wins: number;
  losses: number;
  win_rate: number | null;
  total_net: number;
  avg_r: number | null;
  r_known: number;
  sessions: Record<string, number>;
  symbols: Record<string, number>;
  bot_trades: number;
  non_bot_trades: number;
}

export interface LearningPayload {
  available: boolean;
  reason?: string;
  missing_fields?: string[];
  data_source?: string;
  window_days?: number;
  closed_trades?: number | null;
  metrics?: LearningMetrics | null;
  next_step?: string;
  attribution_note?: string;
  journal_available?: boolean;
  note?: string;
  trades?: LearningTrade[];
  count?: number;
  limit?: number;
}

export interface FunnelStage {
  key: string;
  label: string;
  reached: number;
  passed: number;
  rejected: number;
  skipped: number;
  outcomes: Record<string, number>;
  available?: boolean;
  reason?: string;
  win_rate?: number | null;
  net?: number;
}

export interface FunnelRejection {
  stage: string;
  reason: string;
  count: number;
}

export interface FunnelSymbol {
  symbol: string;
  signals: number;
  executed: number;
  rejected: number;
  closed: number;
}

export interface FunnelOrders {
  filled: number;
  rejected: number;
  closed: number;
  partial_closes: number;
  sl_modified: number;
}

export interface FunnelPayload {
  available: boolean;
  orders_available?: boolean;
  generated_at: number;
  window_hours: number;
  since: number;
  symbol?: string | null;
  latest_ts?: number | null;
  evaluations: number;
  stages: FunnelStage[];
  rejections: FunnelRejection[];
  by_symbol: FunnelSymbol[];
  orders: FunnelOrders;
  note: string;
  cached?: boolean;
}

export interface SystemInfo {
  python: string;
  platform: string;
  auth_required?: boolean;
  root: string;
  config_path: string;
  database: string;
  token_file: string;
  bridge: { host: string; port: number };
  ws_interval: number;
  static_dir: string | null;
  time: number;
}

export interface SystemLogFile {
  path: string;
  name?: string;
  available: boolean;
  lines: string[];
  size_bytes?: number;
  modified?: number;
  reason?: string;
}

export interface SystemLogsPayload {
  files: SystemLogFile[];
  requested_lines: number;
}

export interface TradeRecord {
  id: number;
  position_id?: number | null;
  symbol: string;
  side: string;
  volume: number;
  entry_price: number;
  entry_ts: number;
  sl?: number;
  tp?: number;
  planned_rr?: number;
  strategy?: string;
  setup_id?: string;
  regime?: string;
  session?: string;
  reasons?: string;
  ai_confidence?: number | null;
  ai_verdict?: string;
  ai_reason?: string;
  spread_at_entry?: number;
  slippage_points?: number;
  exit_ts?: number | null;
  exit_price?: number | null;
  exit_reason?: string;
  gross_pnl?: number | null;
  commission?: number | null;
  swap?: number | null;
  net_pnl?: number | null;
  r_multiple?: number | null;
  mfe_r?: number | null;
  mae_r?: number | null;
  status: "open" | "closed" | string;
  detail?: string;
}

export interface TradeStats {
  available?: boolean;
  reason?: string | null;
  total?: number;
  open?: number;
  closed?: number;
  wins?: number;
  losses?: number;
  win_rate?: number | null;
  expectancy_r?: number | null;
  net_pnl?: number | null;
  avg_mfe_r?: number;
  avg_mae_r?: number;
  exit_reasons?: Record<string, number>;
  by_strategy?: Record<string, unknown>;
}

export interface TradeJournalPayload {
  stats: TradeStats;
  open: TradeRecord[];
  trades: TradeRecord[];
}

export interface Snapshot {
  type: "snapshot";
  ts: number;
  account: Account;
  positions: Position[];
  positions_count: number | null;
  orders_count: number | null;
  runner: RunnerStatus;
  risk: RiskSnapshot | { available: false; reason: string };
  bridge: HealthCheck;
  journal: Record<string, unknown>;
  health: { bridge: boolean; runner: string | null; account: boolean };
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    detail?: unknown;
  };
}
