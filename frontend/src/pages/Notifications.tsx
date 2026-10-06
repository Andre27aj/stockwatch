import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { BellOff, BellRing, MoonStar } from 'lucide-react'
import { api } from '../lib/api'
import * as f from '../lib/format'
import { useLive } from '../lib/live'
import type { AlertEvent } from '../lib/types'
import { Card, ChannelIcons, EmptyState, ICON, Segmented, Skeleton, TickerLogo, cx, inputClass } from '../components/ui'

type Range = 'today' | '7d' | '30d' | 'all'
const TYPES = [
  { value: '', label: 'Tous les types' },
  { value: 'price', label: 'Seuil de prix' },
  { value: 'day_change', label: 'Variation du jour' },
  { value: 'steps', label: 'Paliers' },
]

function sinceOf(r: Range): number | undefined {
  const now = new Date()
  if (r === 'today') return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000
  if (r === '7d') return Date.now() / 1000 - 7 * 86400
  if (r === '30d') return Date.now() / 1000 - 30 * 86400
  return undefined
}

export function NotificationsPage() {
  const qc = useQueryClient()
  const [ticker, setTicker] = useState('')
  const [type, setType] = useState('')
  const [range, setRange] = useState<Range>('all')
  const since = useMemo(() => sinceOf(range), [range])
  const { data, isLoading } = useQuery({
    queryKey: ['events', 'list', ticker, type, range],
    queryFn: () => api.events({ ticker, type, since, limit: 300 }),
  })
  const all = useQuery({ queryKey: ['events', 'tickers'], queryFn: () => api.events({ limit: 500 }) })
  const tickers = useMemo(() => [...new Set(all.data?.events.map((e) => e.ticker))].sort(), [all.data])

  // Ouvrir la page marque tout comme lu, mais on garde la mise en avant pendant la visite.
  const [highlight, setHighlight] = useState<Set<number>>(() => new Set())
  useEffect(() => {
    if (!data) return
    const fresh = data.events.filter((e) => !e.read).map((e) => e.id)
    if (fresh.length) setHighlight((h) => new Set([...h, ...fresh]))
    if (data.unread > 0)
      api.markRead().then((r) => {
        useLive.getState().setUnread(r.unread)
        qc.invalidateQueries({ queryKey: ['events', 'recent'] })
      })
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps

  const grouped = useMemo(() => {
    const out: { day: string; events: AlertEvent[] }[] = []
    for (const e of data?.events ?? []) {
      const day = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(e.triggered_at * 1000)
      if (out.at(-1)?.day !== day) out.push({ day, events: [] })
      out.at(-1)!.events.push(e)
    }
    return out
  }, [data])

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-4 lg:p-6">
      <h1 className="text-title">Notifications</h1>
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <Segmented
          label="Période"
          value={range}
          onChange={setRange}
          options={[
            { value: 'today', label: "Aujourd'hui" },
            { value: '7d', label: '7 jours' },
            { value: '30d', label: '30 jours' },
            { value: 'all', label: 'Tout' },
          ]}
        />
        <div className="flex gap-2">
          <select aria-label="Titre" value={ticker} onChange={(e) => setTicker(e.target.value)} className={cx(inputClass, 'h-8 w-auto')}>
            <option value="">Tous les titres</option>
            {tickers.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <select aria-label="Type" value={type} onChange={(e) => setType(e.target.value)} className={cx(inputClass, 'h-8 w-auto')}>
            {TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {isLoading ? (
        <Card className="space-y-3 p-4">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-12" />
          ))}
        </Card>
      ) : !grouped.length ? (
        <Card>
          <EmptyState icon={BellRing} title="Aucune notification" text={ticker || type || range !== 'all' ? 'Rien ne correspond à ces filtres.' : 'Quand une alerte se déclenche, elle apparaît ici.'} />
        </Card>
      ) : (
        grouped.map((g) => (
          <section key={g.day}>
            <h2 className="mb-2 overline text-ink-faint">{g.day}</h2>
            <Card>
              <ul className="divide-y divide-line">
                {g.events.map((e) => {
                  const unread = highlight.has(e.id)
                  return (
                    <li key={e.id}>
                      <Link to={`/stock/${encodeURIComponent(e.ticker)}?event=${e.id}`} className={cx('flex items-start gap-3 px-4 py-3 hover:bg-bg-200', unread && 'bg-accent-soft')}>
                        <TickerLogo symbol={e.ticker} />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-baseline justify-between gap-2">
                            <span className="text-body font-medium text-ink">{e.payload.title}</span>
                            <span className="shrink-0 num-xs text-ink-faint">{f.time(e.triggered_at)}</span>
                          </div>
                          <p className="mt-0.5 whitespace-pre-line text-label font-normal text-ink-muted">{e.payload.body}</p>
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-label font-normal text-ink-faint">
                            <span>Règle : {e.payload.rule}</span>
                            <span>·</span>
                            {e.payload.silenced ? (
                              <span className="inline-flex items-center gap-1">
                                <MoonStar size={12} {...ICON} /> Ne pas déranger
                              </span>
                            ) : e.delivered_channels.length ? (
                              <span className="inline-flex items-center gap-1">
                                Envoyée via <ChannelIcons channels={e.delivered_channels} />
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1">
                                <BellOff size={12} {...ICON} /> Dans l'app uniquement
                              </span>
                            )}
                          </div>
                        </div>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </Card>
          </section>
        ))
      )}
    </div>
  )
}
