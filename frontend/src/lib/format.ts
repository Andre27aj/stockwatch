// Nombres fr-FR : 7 412,85 · +2,14 % · 548,20 € · 182,40 $. Moins typographique (U+2212).
export const MINUS = '−'
const NBSP = ' '

const nfCache = new Map<string, Intl.NumberFormat>()
function nf(min: number, max = min): Intl.NumberFormat {
  const key = `${min}-${max}`
  let f = nfCache.get(key)
  if (!f) {
    f = new Intl.NumberFormat('fr-FR', { minimumFractionDigits: min, maximumFractionDigits: max })
    nfCache.set(key, f)
  }
  return f
}

export function decimalsFor(v: number): number {
  return Math.abs(v) < 2 ? 4 : 2
}

export function num(v: number | null | undefined, decimals?: number): string {
  if (v == null || Number.isNaN(v)) return '—'
  const d = decimals ?? decimalsFor(v)
  const s = nf(d).format(Math.abs(v))
  return v < 0 ? MINUS + s : s
}

const SYMBOLS: Record<string, string> = { EUR: '€', USD: '$', GBP: '£', GBp: 'p', JPY: '¥', CHF: 'CHF' }

export function currencySymbol(c: string | undefined | null): string {
  if (!c) return ''
  return SYMBOLS[c] ?? c
}

export function price(v: number | null | undefined, currency?: string | null, decimals?: number): string {
  if (v == null) return '—'
  const sym = currencySymbol(currency)
  return sym ? `${num(v, decimals)}${NBSP}${sym}` : num(v, decimals)
}

export function signed(v: number | null | undefined, decimals?: number): string {
  if (v == null || Number.isNaN(v)) return '—'
  // Une valeur qui s'arrondit à zéro s'affiche « 0,00 », pas « −0,00 ».
  if (Math.abs(v) < 0.5 * 10 ** -(decimals ?? decimalsFor(v))) v = 0
  const sign = v > 0 ? '+' : v < 0 ? MINUS : ''
  return sign + num(Math.abs(v), decimals)
}

export function signedPct(v: number | null | undefined, decimals = 2): string {
  if (v == null || Number.isNaN(v)) return '—'
  return `${signed(v, decimals)}${NBSP}%`
}

/** Seuil en % sans décimales inutiles : 3 %, 2,5 %. */
export function pct(v: number): string {
  return `${nf(0, 2).format(v)}${NBSP}%`
}

export function compact(v: number | null | undefined, currency?: string | null): string {
  if (v == null) return '—'
  const s = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 2 }).format(v)
  const sym = currencySymbol(currency)
  return sym ? `${s}${NBSP}${sym}` : s
}

export function trend(v: number | null | undefined): 'up' | 'down' | 'flat' {
  if (v == null || v === 0) return 'flat'
  return v > 0 ? 'up' : 'down'
}

const tf = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('fr-FR', opts)
const timeFmt = tf({ hour: '2-digit', minute: '2-digit' })
const dateFmt = tf({ day: 'numeric', month: 'short' })
const dateTimeFmt = tf({ day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const fullDateFmt = tf({ day: 'numeric', month: 'short', year: 'numeric' })

export function time(ts: number): string {
  return timeFmt.format(ts * 1000)
}

export function dateTime(ts: number): string {
  return dateTimeFmt.format(ts * 1000)
}

export function date(ts: number, withYear = false): string {
  return (withYear ? fullDateFmt : dateFmt).format(ts * 1000)
}

/** « à l'instant », « il y a 5 min », « hier 17:32 »… */
export function relative(ts: number, now = Date.now() / 1000): string {
  const d = now - ts
  if (d < 60) return "à l'instant"
  if (d < 3600) return `il y a ${Math.floor(d / 60)}${NBSP}min`
  const today = new Date()
  const then = new Date(ts * 1000)
  if (then.toDateString() === today.toDateString()) return time(ts)
  const y = new Date(today)
  y.setDate(today.getDate() - 1)
  if (then.toDateString() === y.toDateString()) return `hier ${time(ts)}`
  return dateTime(ts)
}

export function countdown(iso: string, now = Date.now()): string {
  let s = Math.max(0, Math.floor((new Date(iso).getTime() - now) / 1000))
  const d = Math.floor(s / 86400)
  s -= d * 86400
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (d > 0) return `${d}${NBSP}j ${h}${NBSP}h`
  if (h > 0) return `${h}${NBSP}h ${String(m).padStart(2, '0')}`
  return `${m}${NBSP}min`
}

/** Saisie utilisateur « 182,40 » ou « 182.40 » → nombre. */
export function parseNumber(s: string): number | null {
  const v = Number(s.replace(/\s/g, '').replace(',', '.'))
  return Number.isFinite(v) ? v : null
}
