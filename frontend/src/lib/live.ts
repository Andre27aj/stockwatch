import { useEffect } from 'react'
import { create } from 'zustand'
import { api, wsUrl } from './api'
import { queryClient } from './queryClient'
import type { AlertEvent, Quote } from './types'

export type Connection = 'connecting' | 'open' | 'reconnecting'

interface LiveState {
  quotes: Record<string, Quote>
  connection: Connection
  unread: number
  toasts: AlertEvent[]
  setQuotes: (qs: Quote[]) => void
  setUnread: (n: number) => void
  pushToast: (e: AlertEvent) => void
  dismissToast: (id: number) => void
}

const MAX_TOASTS = 3
const TOAST_MS = 8000

export const useLive = create<LiveState>((set, get) => ({
  quotes: {},
  connection: 'connecting',
  unread: 0,
  toasts: [],
  setQuotes: (qs) =>
    set((s) => {
      const next = { ...s.quotes }
      for (const q of qs) next[q.symbol] = q
      return { quotes: next }
    }),
  setUnread: (n) => set({ unread: n }),
  pushToast: (e) => {
    set((s) => ({ toasts: [e, ...s.toasts.filter((t) => t.id !== e.id)].slice(0, MAX_TOASTS) }))
    setTimeout(() => get().dismissToast(e.id), TOAST_MS)
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))

// --- Connexion WebSocket (une seule pour toute l'app) -------------------------------------
let ws: WebSocket | null = null
let retry = 0
let retryTimer: ReturnType<typeof setTimeout> | null = null
let stopped = true
const refs = new Map<string, number>()

function send(msg: object) {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg))
}

function connect() {
  if (stopped) return
  useLive.setState({ connection: retry === 0 ? 'connecting' : 'reconnecting' })
  const sock = new WebSocket(wsUrl())
  ws = sock
  sock.onopen = () => {
    retry = 0
    useLive.setState({ connection: 'open' })
    if (refs.size) send({ type: 'subscribe', symbols: [...refs.keys()] })
  }
  sock.onmessage = (ev) => {
    const msg = JSON.parse(ev.data)
    const st = useLive.getState()
    if (msg.type === 'snapshot') {
      st.setQuotes(msg.quotes)
      st.setUnread(msg.unread)
    } else if (msg.type === 'quotes') {
      st.setQuotes(msg.quotes)
    } else if (msg.type === 'alert_event') {
      const e: AlertEvent = msg.event
      st.pushToast(e)
      useLive.setState((s) => ({ unread: s.unread + 1 }))
      queryClient.invalidateQueries({ queryKey: ['events'] })
      queryClient.invalidateQueries({ queryKey: ['alerts'] })
    }
  }
  sock.onclose = (ev) => {
    if (ws !== sock) return
    ws = null
    if (stopped) return
    if (ev.code === 4401) {
      useLive.setState({ connection: 'reconnecting' })
      return // jeton invalide : l'écran de connexion prendra le relais
    }
    useLive.setState({ connection: 'reconnecting' })
    const delay = Math.min(30000, 1000 * 2 ** retry++)
    retryTimer = setTimeout(connect, delay)
  }
}

export function startLive() {
  if (!stopped) return
  stopped = false
  retry = 0
  connect()
  // Reconnexion immédiate au retour en premier plan (mobile).
  document.addEventListener('visibilitychange', onVisible)
}

export function stopLive() {
  stopped = true
  document.removeEventListener('visibilitychange', onVisible)
  if (retryTimer) clearTimeout(retryTimer)
  ws?.close()
  ws = null
}

function onVisible() {
  if (document.visibilityState === 'visible' && !ws) {
    if (retryTimer) clearTimeout(retryTimer)
    retry = 0
    connect()
  }
}

/** Abonne la page à des symboles hors watchlist (fiche action, recherche…). */
export function useLiveSymbols(symbols: string[]) {
  const key = symbols.join(',')
  useEffect(() => {
    const syms = key ? key.split(',') : []
    const added: string[] = []
    for (const s of syms) {
      const n = refs.get(s) ?? 0
      refs.set(s, n + 1)
      if (n === 0) added.push(s)
    }
    if (added.length) send({ type: 'subscribe', symbols: added })
    // Premier affichage sans attendre le flux.
    const missing = syms.filter((s) => !useLive.getState().quotes[s])
    if (missing.length) api.quotes(missing).then((qs) => useLive.getState().setQuotes(qs)).catch(() => {})
    return () => {
      const removed: string[] = []
      for (const s of syms) {
        const n = (refs.get(s) ?? 1) - 1
        if (n <= 0) {
          refs.delete(s)
          removed.push(s)
        } else refs.set(s, n)
      }
      if (removed.length) send({ type: 'unsubscribe', symbols: removed })
    }
  }, [key])
}

export function useQuote(symbol: string | undefined): Quote | undefined {
  useLiveSymbols(symbol ? [symbol] : [])
  return useLive((s) => (symbol ? s.quotes[symbol] : undefined))
}
