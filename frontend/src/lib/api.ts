import type {
  PicksResponse,
  Portfolio,
  SystemStatus,
  AnalysisRecord,
  AnalysisStatus,
  Quant,
  Alert,
  AlertEvent,
  AlertInput,
  AppConfig,
  History,
  Market,
  NewsItem,
  Period,
  Quote,
  SearchResult,
  Settings,
} from './types'

// En prod (front sur Cloudflare Pages), VITE_API_URL pointe vers le backend (tunnel). Sinon même origine.
export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? ''

const TOKEN_KEY = 'sw-token'

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(t: string | null) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* stockage indisponible */
  }
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`${API_URL}/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Serveur injoignable.')
  }
  if (res.status === 401 && path !== '/auth/login') onUnauthorized?.()
  if (!res.ok) {
    let msg = `Erreur ${res.status}`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (Array.isArray(data.detail)) msg = data.detail.map((d: { msg: string }) => d.msg).join(' · ')
    } catch {
      /* pas de JSON */
    }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

const q = encodeURIComponent

export const api = {
  config: () => request<AppConfig>('GET', '/config'),
  login: (password: string) => request<{ token: string }>('POST', '/auth/login', { password }),
  me: () => request<{ ok: boolean; password_source: 'app' | 'env' | 'none' }>('GET', '/auth/me'),
  changePassword: (current: string, next: string) => request<{ token: string }>('POST', '/auth/password', { current, new: next }),
  revokeAll: () => request<{ token: string }>('POST', '/auth/revoke-all'),

  portfolio: () => request<Portfolio>('GET', '/portfolio'),
  setPosition: (symbol: string, p: { quantity: number; cost_price: number; note?: string; isin?: string }) => request<Portfolio>('PUT', `/portfolio/${q(symbol)}`, p),
  deletePosition: (symbol: string) => request<Portfolio>('DELETE', `/portfolio/${q(symbol)}`),

  picks: () => request<PicksResponse>('GET', '/picks'),
  runPicks: () => request<{ started: boolean }>('POST', '/picks/run'),

  system: () => request<SystemStatus>('GET', '/system'),
  testHeartbeat: () => request<{ ok: boolean }>('POST', '/system/heartbeat'),
  backupNow: () => request<{ name: string }>('POST', '/system/backup'),
  testRecap: () => request<{ title: string; body: string }>('POST', '/recap/test'),

  search: (query: string) => request<SearchResult[]>('GET', `/search?q=${q(query)}`),
  quote: (symbol: string) => request<Quote>('GET', `/quote?symbol=${q(symbol)}`),
  quotes: (symbols: string[]) => request<Quote[]>('GET', `/quotes?symbols=${q(symbols.join(','))}`),
  indices: () => request<Quote[]>('GET', '/indices'),
  history: (symbol: string, period: Period) => request<History>('GET', `/history?symbol=${q(symbol)}&period=${period}`),
  sparklines: (symbols: string[]) =>
    request<Record<string, [number, number][]>>('GET', `/sparklines?symbols=${q(symbols.join(','))}`),
  news: (symbol: string) => request<NewsItem[]>('GET', `/news?symbol=${q(symbol)}`),
  markets: () => request<Market[]>('GET', '/markets'),

  watchlist: () =>
    request<{ id: number; name: string; items: { symbol: string; quote: Quote | null }[] }>('GET', '/watchlist'),
  addToWatchlist: (symbol: string) => request<{ symbol: string; quote: Quote }>('POST', '/watchlist/items', { symbol }),
  removeFromWatchlist: (symbol: string) => request('DELETE', `/watchlist/items/${q(symbol)}`),
  reorderWatchlist: (symbols: string[]) => request('PUT', '/watchlist/order', { symbols }),

  alerts: (ticker?: string) => request<Alert[]>('GET', `/alerts${ticker ? `?ticker=${q(ticker)}` : ''}`),
  createAlert: (a: AlertInput) => request<Alert>('POST', '/alerts', a),
  updateAlert: (id: number, patch: Partial<AlertInput>) => request<Alert>('PATCH', `/alerts/${id}`, patch),
  duplicateAlert: (id: number) => request<Alert>('POST', `/alerts/${id}/duplicate`),
  deleteAlert: (id: number) => request('DELETE', `/alerts/${id}`),

  events: (params: { ticker?: string; type?: string; since?: number; limit?: number } = {}) => {
    const s = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => v != null && v !== '' && s.set(k, String(v)))
    return request<{ events: AlertEvent[]; unread: number }>('GET', `/events?${s}`)
  },
  event: (id: number) => request<AlertEvent>('GET', `/events/${id}`),
  markRead: (ids?: number[]) => request<{ unread: number }>('POST', '/events/read', { ids }),

  settings: () => request<Settings>('GET', '/settings'),
  updateSettings: (patch: Partial<Settings> | Record<string, unknown>) => request<Settings>('PUT', '/settings', patch),
  testChannel: (channel: string) => request('POST', '/notify/test', { channel }),
  pushSubscribe: (sub: PushSubscriptionJSON) => request('POST', '/push/subscribe', sub),
  pushUnsubscribe: (endpoint: string) => request('POST', '/push/unsubscribe', { endpoint, keys: {} }),

  analysis: (symbol: string) =>
    request<{ symbol: string; quant: Quant; latest: AnalysisRecord | null; status: AnalysisStatus | null }>('GET', `/analysis?symbol=${q(symbol)}`),
  runAnalysis: (symbol: string) => request<AnalysisStatus>('POST', '/analysis/run', { symbol }),
  aiModels: (url?: string) => request<{ ok: boolean; models: string[]; error?: string }>('GET', `/ai/models${url ? `?url=${q(url)}` : ''}`),

  exportData: () => request<unknown>('GET', '/export'),
  importData: (data: unknown) => request<{ watchlist: number; alerts: number }>('POST', '/import', data),
}

/** Télécharge un fichier protégé (en-tête d'authentification) puis le propose à l'enregistrement. */
export async function downloadFile(path: string, filename: string) {
  const token = getToken()
  const res = await fetch(`${API_URL}/api${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, `Téléchargement impossible (${res.status}).`)
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export function wsUrl(): string {
  const base = API_URL || window.location.origin
  const url = new URL('/ws', base.replace(/^http/, 'ws'))
  const token = getToken()
  if (token) url.searchParams.set('token', token)
  return url.toString()
}
