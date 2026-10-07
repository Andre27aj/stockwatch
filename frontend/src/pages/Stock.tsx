import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BellPlus, Check, ExternalLink, Plus, SearchX } from 'lucide-react'
import { api, ApiError } from '../lib/api'
import * as f from '../lib/format'
import { useAlerts, useWatchlist } from '../lib/hooks'
import { useLive, useQuote } from '../lib/live'
import type { Alert, Period } from '../lib/types'
import { useAlertEditor } from '../components/AlertEditor'
import { AlertRow } from '../components/AlertRow'
import { AnalysisPanel } from '../components/AnalysisPanel'
import { PositionCard } from '../components/Portfolio'
import { PriceChart, type ChartType } from '../components/PriceChart'
import { Button, Card, ChangeBadge, DataBadge, EmptyState, ICON, MarketStatus, PeriodSelector, Price, SectionTitle, Segmented, Skeleton, TickerLogo } from '../components/ui'

const DAY = 86400
const RATING: Record<string, string> = { strong_buy: 'achat fort', buy: 'achat', hold: 'conserver', underperform: 'sous-performance', sell: 'vente' }

function periodForAge(ageS: number): Period {
  if (ageS < DAY * 0.6) return '1D'
  if (ageS < DAY * 5) return '5D'
  if (ageS < DAY * 30) return '1M'
  return '6M'
}

export function StockView({ symbol }: { symbol: string }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const eventId = params.get('event') ? Number(params.get('event')) : null
  const openEditor = useAlertEditor((s) => s.open)
  const live = useQuote(symbol)
  const connection = useLive((s) => s.connection)
  const [period, setPeriod] = useState<Period>('1D')
  const [chartType, setChartType] = useState<ChartType>('area')

  const quoteQ = useQuery({ queryKey: ['quote', symbol], queryFn: () => api.quote(symbol), enabled: !live })
  const quote = live ?? quoteQ.data
  const history = useQuery({ queryKey: ['history', symbol, period], queryFn: () => api.history(symbol, period), refetchInterval: period === '1D' ? 120_000 : false })
  const alerts = useAlerts(symbol).data ?? []
  const wl = useWatchlist().data
  const inWatchlist = wl?.items.some((i) => i.symbol === symbol)
  const news = useQuery({ queryKey: ['news', symbol], queryFn: () => api.news(symbol), staleTime: 600_000 })
  const events = useQuery({ queryKey: ['events', 'ticker', symbol], queryFn: () => api.events({ ticker: symbol, limit: 20 }) })
  const event = useQuery({ queryKey: ['event', eventId], queryFn: () => api.event(eventId!), enabled: eventId != null })

  // Notification ouverte : on choisit une période qui contient le déclenchement et on la marque lue.
  useEffect(() => {
    if (!event.data) return
    setPeriod(periodForAge(Date.now() / 1000 - event.data.triggered_at))
    if (!event.data.read)
      api.markRead([event.data.id]).then((r) => {
        useLive.getState().setUnread(r.unread)
        qc.invalidateQueries({ queryKey: ['events'] })
      })
  }, [event.data]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => setPeriod((p) => (eventId ? p : '1D')), [symbol]) // eslint-disable-line react-hooks/exhaustive-deps

  const toggleWatch = useMutation({
    mutationFn: () => (inWatchlist ? api.removeFromWatchlist(symbol) : api.addToWatchlist(symbol)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }),
  })
  const moveAlert = useMutation({
    mutationFn: ({ a, price }: { a: Alert; price: number }) => api.updateAlert(a.id, { params: { ...a.params, price } }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['alerts'] }),
  })
  const onMoveAlert = useMemo(() => (a: Alert, price: number) => moveAlert.mutate({ a, price }), []) // eslint-disable-line react-hooks/exhaustive-deps

  const notFound = quoteQ.error instanceof ApiError && quoteQ.error.status === 404
  if (notFound)
    return (
      <EmptyState
        icon={SearchX}
        title="Ticker introuvable"
        text={`Aucune cotation pour « ${symbol} ». Vérifie le ticker (ex. MC.PA pour LVMH à Paris).`}
        action={<Button onClick={() => navigate('/watchlist')}>Retour à la watchlist</Button>}
      />
    )

  const closed = quote?.market.status !== 'open'
  const stats: [string, string][] = quote
    ? [
        ['Ouverture', f.price(quote.open, quote.currency)],
        ['Clôture préc.', f.price(quote.prev_close, quote.currency)],
        ['Plus haut', f.price(quote.high, quote.currency)],
        ['Plus bas', f.price(quote.low, quote.currency)],
        ['+ haut 52 sem.', f.price(quote.high_52w, quote.currency)],
        ['+ bas 52 sem.', f.price(quote.low_52w, quote.currency)],
        ['Volume', f.compact(quote.volume)],
        ['Capitalisation', f.compact(quote.market_cap, quote.currency)],
        ['PER', quote.pe != null ? f.num(quote.pe, 1) : '—'],
        ['Rendement', quote.dividend_yield != null ? `${f.num(quote.dividend_yield, 2)} %` : '—'],
        ['PER attendu', quote.forward_pe != null ? f.num(quote.forward_pe, 1) : '—'],
        ['Cours / val. comptable', quote.price_to_book != null ? f.num(quote.price_to_book, 1) : '—'],
        ['Croissance du CA', quote.revenue_growth != null ? f.signedPct(quote.revenue_growth, 1) : '—'],
        ['Croissance bénéfices', quote.earnings_growth != null ? f.signedPct(quote.earnings_growth, 1) : '—'],
        ['Marge nette', quote.profit_margin != null ? `${f.num(quote.profit_margin, 1)}\u00a0%` : '—'],
        ['Dette / fonds propres', quote.debt_to_equity != null ? `${f.num(quote.debt_to_equity, 0)}\u00a0%` : '—'],
        ['Bêta', quote.beta != null ? f.num(quote.beta, 2) : '—'],
        ['Objectif analystes', quote.target_mean != null ? f.price(quote.target_mean, quote.currency) : '—'],
      ]
    : []

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 p-4 lg:p-6">
      {/* En-tête */}
      <header className="flex flex-col gap-3">
        <div className="flex items-center gap-3">
          <Link to="/watchlist" aria-label="Retour" className="-ml-1 rounded-md p-1 text-ink-muted hover:text-ink lg:hidden">
            <ArrowLeft size={20} {...ICON} />
          </Link>
          <TickerLogo symbol={symbol} size={40} />
          <div className="min-w-0 flex-1">
            {quote ? <h1 className="truncate text-title">{quote.name}</h1> : <Skeleton className="h-7 w-48" />}
            <div className="flex flex-wrap items-center gap-x-2 num-xs text-ink-faint">
              <span>{symbol}</span>
              {quote && (
                <>
                  <span>· {quote.exchange_name}</span>
                  <span>· {quote.currency}</span>
                </>
              )}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-col gap-1">
            {quote ? (
              <div className="flex flex-wrap items-baseline gap-3">
                <Price value={quote.price} currency={quote.currency} size="xl" />
                <ChangeBadge pct={quote.change_pct} change={quote.change} decimals={quote.price != null ? f.decimalsFor(quote.price) : 2} />
              </div>
            ) : (
              <Skeleton className="h-11 w-56" />
            )}
            <div className="flex flex-wrap items-center gap-2">
              <MarketStatus market={quote?.market} />
              <DataBadge freshness={quote?.freshness} connection={connection} />
              {quote?.ts && <span className="num-xs text-ink-faint">{closed ? 'clôture' : 'màj'} {f.relative(quote.ts)}</span>}
            </div>
          </div>
          <div className="flex gap-2">
            <Button variant="secondary" icon={inWatchlist ? Check : Plus} onClick={() => toggleWatch.mutate()} loading={toggleWatch.isPending}>
              {inWatchlist ? 'Dans ma liste' : 'Suivre'}
            </Button>
            <Button variant="primary" icon={BellPlus} onClick={() => openEditor({ ticker: symbol })}>
              Nouvelle alerte
            </Button>
          </div>
        </div>
      </header>

      {/* Graphique */}
      <Card className="p-3 sm:p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <PeriodSelector value={period} onChange={setPeriod} />
          <Segmented
            label="Type de graphique"
            value={chartType}
            onChange={setChartType}
            options={[
              { value: 'area', label: 'Aire' },
              { value: 'line', label: 'Ligne' },
              { value: 'candles', label: 'Bougies' },
            ]}
          />
        </div>
        <PriceChart
          history={history.data}
          quote={quote}
          alerts={alerts}
          chartType={chartType}
          loading={history.isLoading}
          error={history.error ? (history.error as Error).message : null}
          markerTime={event.data?.ticker === symbol ? event.data.triggered_at : null}
          onCreateAlertAt={(price) => openEditor({ ticker: symbol, price })}
          onMoveAlert={onMoveAlert}
        />
        <p className="mt-2 text-label font-normal text-ink-faint">Clique sur le graphique pour créer une alerte à ce niveau ; glisse une ligne ambrée pour modifier son seuil.</p>
        {eventId && event.data && (
          <div className="mt-2 flex items-center justify-between gap-2 rounded-md bg-accent-soft px-3 py-2 text-label">
            <span className="text-accent-ink">
              Alerte déclenchée {f.dateTime(event.data.triggered_at)} à {f.price(event.data.price, quote?.currency)} — {event.data.payload.rule}
            </span>
            <button className="text-ink-muted hover:text-ink" onClick={() => setParams({})}>
              Masquer
            </button>
          </div>
        )}
      </Card>

      {/* Analyse */}
      <Card className="p-4">
        <SectionTitle>Analyse</SectionTitle>
        <AnalysisPanel symbol={symbol} currency={quote?.currency ?? ''} />
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* Stats */}
        <Card className="p-4">
          <SectionTitle>Chiffres clés</SectionTitle>
          {quote?.sector && (
            <p className="-mt-2 mb-3 text-label font-normal text-ink-faint">
              {quote.sector}
              {quote.industry ? ` · ${quote.industry}` : ''}
              {quote.analyst_rating && quote.analyst_count ? ` · consensus de ${f.num(quote.analyst_count, 0)} analystes : ${RATING[quote.analyst_rating] ?? quote.analyst_rating}` : ''}
            </p>
          )}
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5">
            {quote
              ? stats.map(([k, v]) => (
                  <div key={k} className="flex items-baseline justify-between gap-2 border-b border-line pb-2">
                    <dt className="text-label font-normal text-ink-muted">{k}</dt>
                    <dd className="num-sm text-ink">{v}</dd>
                  </div>
                ))
              : Array.from({ length: 18 }, (_, i) => <Skeleton key={i} className="h-5" />)}
          </dl>
        </Card>

        <PositionCard symbol={symbol} quote={quote} />

        {/* Alertes du titre */}
        <Card>
          <div className="p-4 pb-1">
            <SectionTitle
              action={
                <Button size="sm" variant="ghost" icon={BellPlus} onClick={() => openEditor({ ticker: symbol })}>
                  Nouvelle alerte
                </Button>
              }
            >
              Alertes sur {symbol}
            </SectionTitle>
          </div>
          {alerts.length ? (
            <div className="divide-y divide-line">
              {alerts.map((a) => (
                <AlertRow key={a.id} alert={a} showTicker={false} />
              ))}
            </div>
          ) : (
            <p className="px-4 pb-4 text-body text-ink-muted">Aucune alerte. Clique sur un niveau du graphique pour en créer une.</p>
          )}
        </Card>

        {/* Historique des déclenchements */}
        <Card className="p-4">
          <SectionTitle>Alertes déclenchées</SectionTitle>
          {events.data?.events.length ? (
            <ul className="flex flex-col divide-y divide-line">
              {events.data.events.map((e) => (
                <li key={e.id}>
                  <button onClick={() => setParams({ event: String(e.id) })} className="flex w-full items-baseline justify-between gap-3 py-2 text-left hover:text-ink">
                    <span className="text-body text-ink">{e.payload.title}</span>
                    <span className="shrink-0 num-xs text-ink-faint">{f.dateTime(e.triggered_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-body text-ink-muted">Aucun déclenchement pour l'instant.</p>
          )}
        </Card>

        {/* Actus */}
        <Card className="p-4">
          <SectionTitle>Actualités</SectionTitle>
          {news.isLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : news.data?.length ? (
            <ul className="flex flex-col divide-y divide-line">
              {news.data.slice(0, 8).map((n) => (
                <li key={n.url}>
                  <a href={n.url} target="_blank" rel="noreferrer" className="group flex items-start gap-2 py-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="text-body text-ink group-hover:underline group-hover:underline-offset-2">{n.title}</div>
                      <div className="mt-0.5 num-xs text-ink-faint">
                        {n.source}
                        {n.ts ? ` · ${f.relative(n.ts)}` : ''}
                      </div>
                    </div>
                    <ExternalLink size={14} className="mt-1 shrink-0 text-ink-faint" {...ICON} />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-body text-ink-muted">Pas d'actualité récente.</p>
          )}
        </Card>
      </div>
    </div>
  )
}
