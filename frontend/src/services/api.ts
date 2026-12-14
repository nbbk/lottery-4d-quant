import axios from 'axios'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 120_000,
})

api.interceptors.request.use((config) => {
  const key = getAdminKey()
  if (key) config.headers.set('X-Admin-Key', key)
  return config
})

export interface Draw {
  id: string
  game: 'p5' | 'qxc'
  issue: string
  draw_date: string
  full_result: string
  p1: number
  p2: number
  p3: number
  p4: number
  rule_version: string
  verified: boolean
  created_at: string
}

export interface CollectorRun {
  id: string
  game: string
  mode: 'recent' | 'full'
  status: string
  requested_pages: number
  pages_fetched: number
  rows_received: number
  rows_inserted: number
  rows_updated: number
  started_at: string | null
  finished_at: string | null
  error_message: string | null
  created_at: string
}

export interface MetricRow {
  market: string
  mask: string
  k: number
  n: number
  hits: number
  hit_rate: number
  baseline_probability: number
  absolute_lift: number
  relative_lift: number | null
  wilson_low: number
  wilson_high: number
  p_value_one_sided: number
  significant_at_0_05: boolean
  bonferroni_alpha: number
  significant_after_bonferroni: boolean
  max_miss_streak: number
  mean_actual_rank: number
  median_actual_rank: number
  mean_selected_probability_mass: number
}

export interface BacktestJob {
  id: string
  game: string
  model_name: string
  parameters: Record<string, number>
  min_train_size: number
  k_values: number[]
  max_targets: number | null
  status: string
  progress_current: number
  progress_total: number
  summary: null | {
    target_start?: string
    target_end?: string
    metrics: MetricRow[]
    conclusion: string
    evaluated_targets: number
    k_by_mask?: Record<string, number[]>
    confirmed_signal_count: number
    warning: string
  }
  error_message: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface ReplayMarket {
  market: string
  mask: string
  candidate_space: number
  actual_candidate: string
  actual_rank: number
  baseline_by_k: Record<string, number>
  hit_by_k: Record<string, boolean>
  selected_mass_by_k: Record<string, number>
  ranking: Array<{ candidate: string; rank: number; probability: number }>
}

export interface ReplayResult {
  run_id: string
  game: string
  target_issue: string
  target_date: string
  actual_four: string
  model_name: string
  train_start_issue: string
  train_end_issue: string
  train_size: number
  generated_at: string
  markets: ReplayMarket[]
  warning: string
}

export interface BacktestResult {
  id: string
  job_id: string
  target_issue: string
  target_date: string
  market: string
  mask: string
  k: number
  hit: boolean
  actual_candidate: string
  actual_rank: number
  baseline_probability: number
  selected_probability_mass: number
}

export interface BacktestResultList {
  items: BacktestResult[]
  total: number
  limit: number
  offset: number
}

export interface ModelRunSummary {
  id: string
  game: string
  target_issue: string
  model_name: string
  model_version: string
  train_start_issue: string
  train_end_issue: string
  train_size: number
  generated_at: string
}

export function saveAdminKey(key: string): void {
  window.localStorage.removeItem('lottery_admin_key')
  if (key.trim()) window.sessionStorage.setItem('lottery_admin_key', key.trim())
  else window.sessionStorage.removeItem('lottery_admin_key')
}

export function getAdminKey(): string {
  return window.sessionStorage.getItem('lottery_admin_key') ?? ''
}
