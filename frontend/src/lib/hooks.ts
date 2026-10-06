import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from './api'

/** Re-rendu périodique (horloges, comptes à rebours, « il y a 5 min »). */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(id)
  }, [intervalMs])
  return now
}

export function useMediaQuery(query: string): boolean {
  const [match, setMatch] = useState(() => matchMedia(query).matches)
  useEffect(() => {
    const m = matchMedia(query)
    const fn = () => setMatch(m.matches)
    m.addEventListener('change', fn)
    return () => m.removeEventListener('change', fn)
  }, [query])
  return match
}

export const useIsDesktop = () => useMediaQuery('(min-width: 1024px)')

export function useConfig() {
  return useQuery({ queryKey: ['config'], queryFn: api.config, staleTime: Infinity })
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: api.settings })
}

export function useWatchlist() {
  return useQuery({ queryKey: ['watchlist'], queryFn: api.watchlist })
}

export function useAlerts(ticker?: string) {
  return useQuery({ queryKey: ['alerts', ticker ?? 'all'], queryFn: () => api.alerts(ticker) })
}

export function useSparklines(symbols: string[]) {
  const key = [...symbols].sort().join(',')
  return useQuery({
    queryKey: ['sparklines', key],
    queryFn: () => api.sparklines(symbols),
    enabled: symbols.length > 0,
    staleTime: 120_000,
    refetchInterval: 180_000,
  })
}

/** Ignore les mises à jour trop rapprochées d'une valeur (recherche). */
export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms)
    return () => clearTimeout(id)
  }, [value, ms])
  return v
}
