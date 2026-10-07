export type MarketState = 'open' | 'pre' | 'post' | 'closed'
export type Freshness = 'live' | 'delayed' | 'closed'
export type Period = '1D' | '5D' | '1M' | '6M' | 'YTD' | '1Y' | '5Y' | 'MAX'
export type Channel = 'push' | 'ntfy' | 'discord'
export type AlertType = 'price' | 'day_change' | 'steps'
export type Frequency = 'once' | 'cooldown' | 'daily'

export interface MarketInfo {
  status: MarketState
  next_open: string | null
  next_close: string | null
}

export interface Quote {
  symbol: string
  name: string
  currency: string
  exchange: string
  exchange_name: string
  quote_type: string
  price: number | null
  prev_close: number | null
  open: number | null
  high: number | null
  low: number | null
  volume: number | null
  ts: number | null
  market_cap: number | null
  pe: number | null
  dividend_yield: number | null
  high_52w: number | null
  low_52w: number | null
  avg_volume: number | null
  sector?: string
  industry?: string
  forward_pe?: number | null
  price_to_book?: number | null
  revenue_growth?: number | null
  earnings_growth?: number | null
  profit_margin?: number | null
  debt_to_equity?: number | null
  beta?: number | null
  target_mean?: number | null
  analyst_count?: number | null
  analyst_rating?: string
  change: number | null
  change_pct: number | null
  market: MarketInfo
  freshness: Freshness
}

export interface Bar {
  time: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface History {
  symbol: string
  period: Period
  interval_s: number
  prev_close: number | null
  bars: Bar[]
}

export interface SearchResult {
  symbol: string
  name: string
  exchange_name: string
  type: string
}

export interface NewsItem {
  title: string
  source: string
  url: string
  ts: number | null
}

export interface Market extends MarketInfo {
  code: string
  name: string
  tz: string
  open: string
  close: string
}

export interface AlertParams {
  direction?: 'above' | 'below' | 'up' | 'down'
  price?: number
  pct?: number
  step?: number
}

export interface Alert {
  id: number
  ticker: string
  name: string
  type: AlertType
  params: AlertParams
  channels: Channel[]
  frequency: Frequency
  cooldown_min: number
  active_hours: 'market' | 'always'
  note: string
  enabled: boolean
  last_triggered_at: number | null
  created_at: number
  rule: string
}

export type AlertInput = Pick<
  Alert,
  'ticker' | 'type' | 'params' | 'channels' | 'frequency' | 'cooldown_min' | 'active_hours' | 'note'
> & { enabled?: boolean }

export interface AlertEvent {
  id: number
  alert_id: number | null
  ticker: string
  type: AlertType
  triggered_at: number
  price: number
  payload: {
    title: string
    body: string
    rule: string
    name: string
    currency: string
    change_pct: number | null
    direction: string | null
    note: string
    silenced?: boolean
  }
  delivered_channels: Channel[]
  read: boolean
}

export interface Settings {
  theme: 'dark' | 'light' | 'system'
  timezone: string
  language: string
  dnd: { enabled: boolean; start: string; end: string }
  push: { enabled: boolean }
  ntfy: { enabled: boolean; server: string; topic: string; token: string }
  discord: { enabled: boolean; webhook_url: string }
  default_channels: Channel[]
  ai: AiSettings
  monitoring: { heartbeat_url: string; stream_alerts: boolean }
  recap: { enabled: boolean; time: string }
  picks: { enabled: boolean; time: string; notify: boolean }
  onboarded: boolean
}

export interface AppConfig {
  auth_required: boolean
  vapid_public_key: string
  provider: string
}

export interface Indicators {
  enough_data: boolean
  price: number
  sma20: number | null
  sma50: number | null
  sma200: number | null
  dist_sma50: number | null
  dist_sma200: number | null
  trend: string
  rsi14: number | null
  vol20: number | null
  vol1y: number | null
  perf_1w: number | null
  perf_1m: number | null
  perf_3m: number | null
  perf_1y: number | null
  perf_ytd: number | null
  high_52w: number
  low_52w: number
  from_high_52w: number
  max_drawdown_1y: number | null
  volume_ratio: number | null
}

export interface ConeLevels {
  p05: number
  p16: number
  p50: number
  p84: number
  p95: number
}

export interface BacktestModel {
  label: string
  hit_rate: number | null
  samples: number
  prediction: 'hausse' | 'baisse' | null
}

export interface Signal {
  label: 'achat' | 'neutre' | 'vente'
  strength: 'fort' | 'modéré'
  score: number
  threshold: number
  components: { key: string; label: string; value: number; weight: number }[]
  backtest: {
    years: number
    strategy_return: number
    buyhold_return: number
    strategy_max_drawdown: number
    buyhold_max_drawdown: number
    time_in_market: number | null
    trades: number
    trade_cost_pct: number
    horizon_days: number
    buy_hit_rate: number | null
    buy_samples: number
    sell_hit_rate: number | null
    sell_samples: number
  }
}

export interface Quant {
  signal: Signal | null
  indicators: Indicators
  cone: { price: number; sigma_daily: number; horizons: Record<string, ConeLevels> } | null
  backtest: { horizon_days: number; years: number; up_share: number | null; models: Record<string, BacktestModel> } | null
  data_points: number
}

export interface AnalystReport {
  label: string
  text: string
  model: string
  seconds: number
}

export interface AnalysisRecord {
  id: number
  ticker: string
  created_at: number
  trigger: 'manual' | 'nightly'
  quant: Quant
  reports: Record<string, AnalystReport>
  error: string | null
}

export interface AnalysisStatus {
  state: 'queued' | 'running' | 'done' | 'partial' | 'error'
  step?: string | null
  error?: string | null
}

export interface AiSettings {
  enabled: boolean
  url: string
  model: string
  models: Record<'technical' | 'fundamental' | 'news' | 'contrarian' | 'synthesis', string>
  nightly: boolean
  nightly_time: string
}

export interface Position {
  ticker: string
  isin: string
  ls_id: number | null
  price_source: 'ls' | 'yahoo'
  ls_error: string | null
  name: string
  quantity: number
  cost_price: number
  note: string
  currency: string
  price: number | null
  value?: number
  pnl?: number
  pnl_pct?: number | null
  day_pnl?: number
  value_eur?: number | null
  weight?: number | null
}

export interface Portfolio {
  positions: Position[]
  total: { value: number; cost: number; day_pnl: number; pnl: number; pnl_pct: number | null; day_pct: number | null; currency: string; complete: boolean }
}

export interface SystemStatus {
  stream: { ok: boolean; stale: string[] }
  heartbeat: { at: number; ok: boolean; status?: number; error?: string } | null
  backups: { name: string; size: number; at: number }[]
  last_backup: number | null
  extra_backup_dir: string | null
}

export interface WatchPick {
  id: number
  day: string
  rank: number
  created_at: number
  symbol: string
  name: string
  currency: string
  price: number | null
  current: number | null
  theme: string
  theme_label: string
  theme_labels: string[]
  estimates: {
    analyst_upside?: number
    analyst_count?: number | null
    m1?: { low: number; high: number }
    m3?: { low: number; high: number }
  }
  reason: string
  source: string
  model: string | null
}

export interface PicksResponse {
  day: string | null
  picks: WatchPick[]
  status: { state: 'idle' | 'running' | 'done' | 'error'; step?: string; error?: string; candidates?: number; scored?: number }
  scoreboard: Record<string, { n: number; avg: number; bench_avg: number; beat_share: number }>
}
