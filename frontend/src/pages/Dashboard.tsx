import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { BellRing, ChevronRight, ListPlus } from 'lucide-react'
import { api } from '../lib/api'
import * as f from '../lib/format'
import { useNow, useSparklines, useWatchlist } from '../lib/hooks'
import { useLive, useLiveSymbols } from '../lib/live'
import type { Market, Quote } from '../lib/types'
import { Sparkline } from '../components/Sparkline'
import { PortfolioCard } from '../components/Portfolio'
import { PicksCard } from '../components/Picks'
import { Button, Card, ChangeBadge, DataBadge, EmptyState, ICON, MarketStatus, Price, SectionTitle, Skeleton, TickerLogo, cx } from '../components/ui'

const INDICES: { symbol: string; label: string }[] = [
  { symbol: '^GSPC', label: 'S&P 500' },
  { symbol: '^IXIC', label: 'Nasdaq' },
  { symbol: '^FCHI', label: 'CAC 40' },
  { symbol: 'PSI20.LS', label: 'PSI' },
  { symbol: '^STOXX50E', label: 'Euro Stoxx 50' },
  { symbol: 'EURUSD=X', label: 'EUR/USD' },
]

export function Dashboard() {
  const quotes = useLive((s) => s.quotes)
  const connection = useLive((s) => s.connection)
  useLiveSymbols(INDICES.map((i) => i.symbol))
  const indexSparks = useSparklines(INDICES.map((i) => i.symbol)).data
  const wl = useWatchlist()
  const markets = useQuery({ queryKey: ['markets'], queryFn: api.markets, refetchInterval: 60_000 })
  const events = useQuery({ queryKey: ['events', 'recent'], queryFn: () => api.events({ limit: 5 }) })

  const movers = useMemo(() => {
    const list = (wl.data?.items ?? []).map((i) => quotes[i.symbol] ?? i.quote).filter((q): q is Quote => q?.change_pct != null)
    const sorted = [...list].sort((a, b) => b.change_pct! - a.change_pct!)
    return { up: sorted.filter((q) => q.change_pct! > 0).slice(0, 4), down: sorted.filter((q) => q.change_pct! < 0).reverse().slice(0, 4) }
  }, [wl.data, quotes])

  const today = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5 p-4 lg:p-6">
      <header className="flex items-end justify-between gap-3">
        <div>
          <h1 className="text-title">Tableau de bord</h1>
          <p className="text-body text-ink-muted first-letter:uppercase">{today}</p>
        </div>
        {connection === 'reconnecting' && <DataBadge freshness="live" connection="reconnecting" />}
      </header>

      {/* Indices */}
      <div className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-1 scrollbar-thin md:mx-0 md:grid md:grid-cols-3 md:overflow-visible md:px-0 xl:grid-cols-6">
        {INDICES.map((i) => (
          <IndexCard key={i.symbol} label={i.label} symbol={i.symbol} quote={quotes[i.symbol]} spark={indexSparks?.[i.symbol]} />
        ))}
      </div>

      {/* Marchés */}
      <Card className="p-4">
        <SectionTitle>Marchés</SectionTitle>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {markets.data ? markets.data.map((m) => <MarketClock key={m.code} market={m} />) : Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-16" />)}
        </div>
      </Card>

      <PortfolioCard />

      <PicksCard />

      {wl.data && wl.data.items.length === 0 ? (
        <Card>
          <EmptyState
            icon={ListPlus}
            title="Ajoute tes premiers titres"
            text="Ta watchlist est vide : ajoute quelques actions pour voir ici les plus fortes hausses et baisses du jour."
            action={
              <Link to="/watchlist">
                <Button variant="secondary">Ouvrir la watchlist</Button>
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <MoversCard title="Top hausses" quotes={movers.up} loading={wl.isLoading} empty="Aucun titre en hausse aujourd'hui." />
          <MoversCard title="Top baisses" quotes={movers.down} loading={wl.isLoading} empty="Aucun titre en baisse aujourd'hui." />
        </div>
      )}

      {/* Alertes récentes */}
      <Card>
        <div className="p-4 pb-2">
          <SectionTitle
            action={
              <Link to="/notifications" className="inline-flex items-center gap-0.5 text-label text-ink-muted hover:text-ink">
                Tout voir <ChevronRight size={14} {...ICON} />
              </Link>
            }
          >
            Alertes récentes
          </SectionTitle>
        </div>
        {events.isLoading ? (
          <div className="space-y-2 px-4 pb-4">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : events.data?.events.length ? (
          <ul className="divide-y divide-line">
            {events.data.events.map((e) => (
              <li key={e.id}>
                <Link to={`/stock/${encodeURIComponent(e.ticker)}?event=${e.id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-bg-200">
                  <TickerLogo symbol={e.ticker} size={28} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-body text-ink">{e.payload.title}</div>
                    <div className="truncate text-label font-normal text-ink-faint">{e.payload.name}</div>
                  </div>
                  <span className="num-xs text-ink-faint">{f.relative(e.triggered_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={BellRing} title="Aucune alerte déclenchée" text="Les alertes qui se déclenchent apparaîtront ici." />
        )}
      </Card>
    </div>
  )
}

function IndexCard({ label, symbol, quote, spark }: { label: string; symbol: string; quote: Quote | undefined; spark: [number, number][] | undefined }) {
  const navigate = useNavigate()
  const closed = quote?.market.status !== 'open'
  return (
    <button
      onClick={() => navigate(`/stock/${encodeURIComponent(symbol)}`)}
      className="flex min-w-[168px] snap-start flex-col gap-2 rounded-lg border border-line bg-bg-100 p-3 text-left transition-colors duration-150 hover:bg-bg-200"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-label text-ink-muted">{label}</span>
        {quote && (closed ? <span className="num-xs text-ink-faint">Clôture</span> : quote.freshness === 'delayed' ? <span className="num-xs text-ink-faint">15'</span> : null)}
      </div>
      {quote ? (
        <>
          <Price value={quote.price} size="lg" className="text-[20px] leading-6 xl:text-[18px]" />
          <div className="flex items-end justify-between gap-2">
            <ChangeBadge pct={quote.change_pct} />
            <Sparkline points={spark} prevClose={quote.prev_close} last={quote.price} closed={closed} width={56} height={24} />
          </div>
        </>
      ) : (
        <>
          <Skeleton className="h-6 w-24" />
          <Skeleton className="h-5 w-16" />
        </>
      )}
    </button>
  )
}

function MarketClock({ market }: { market: Market }) {
  const now = useNow(1000)
  const time = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: market.tz }).format(now)
  return (
    <div className="flex items-center justify-between gap-3 rounded-md bg-bg-000/50 p-3 border border-line">
      <div>
        <div className="text-body font-medium text-ink">{market.name}</div>
        <div className="num-xs text-ink-faint">
          {market.open}–{market.close} locale
        </div>
      </div>
      <div className="flex flex-col items-end gap-1">
        <span className="num-md text-ink">{time}</span>
        <MarketStatus market={market} compact />
        {market.status !== 'open' && market.next_open && <span className="num-xs text-ink-faint">ouvre dans {f.countdown(market.next_open, now)}</span>}
        {market.status === 'open' && market.next_close && <span className="num-xs text-ink-faint">ferme dans {f.countdown(market.next_close, now)}</span>}
      </div>
    </div>
  )
}

function MoversCard({ title, quotes, loading, empty }: { title: string; quotes: Quote[]; loading: boolean; empty: string }) {
  return (
    <Card>
      <div className="p-4 pb-1">
        <SectionTitle>{title}</SectionTitle>
      </div>
      {loading ? (
        <div className="space-y-2 px-4 pb-4">
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
        </div>
      ) : quotes.length ? (
        <ul className="divide-y divide-line pb-1">
          {quotes.map((q) => (
            <li key={q.symbol}>
              <Link to={`/stock/${encodeURIComponent(q.symbol)}`} className={cx('flex items-center gap-3 px-4 py-2 hover:bg-bg-200')}>
                <TickerLogo symbol={q.symbol} size={28} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-body text-ink">{q.name}</div>
                  <div className="num-xs text-ink-faint">{q.symbol}</div>
                </div>
                <div className="flex flex-col items-end">
                  <Price value={q.price} currency={q.currency} size="sm" />
                  <ChangeBadge pct={q.change_pct} variant="plain" />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 pb-4 text-body text-ink-muted">{empty}</p>
      )}
    </Card>
  )
}
