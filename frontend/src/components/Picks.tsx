import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Check, Loader2, Plus, Sparkles, Telescope } from 'lucide-react'
import { api } from '../lib/api'
import * as f from '../lib/format'
import { useWatchlist } from '../lib/hooks'
import { useLive } from '../lib/live'
import type { WatchPick } from '../lib/types'
import { Button, Card, EmptyState, ICON, SectionTitle, Skeleton, TickerLogo, cx } from './ui'

const HORIZON_LABEL: Record<string, string> = { '1': '1 jour', '5': '1 semaine', '21': '1 mois' }

/** Carte « Actions à surveiller » : 5 titres hors watchlist choisis chaque matin, avec le bilan des choix passés. */
export function PicksCard() {
  const qc = useQueryClient()
  const quotes = useLive((s) => s.quotes)
  const wl = useWatchlist().data
  const { data, isLoading } = useQuery({
    queryKey: ['picks'],
    queryFn: api.picks,
    refetchInterval: (q) => (q.state.data?.status.state === 'running' ? 4000 : 120_000),
  })
  const run = useMutation({ mutationFn: api.runPicks, onSuccess: () => qc.invalidateQueries({ queryKey: ['picks'] }) })
  const add = useMutation({
    mutationFn: (s: string) => api.addToWatchlist(s),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }),
  })
  const running = data?.status.state === 'running' || run.isPending
  const inList = new Set(wl?.items.map((i) => i.symbol))
  const picks = data?.picks ?? []
  const byAi = picks.find((p) => p.source === 'ia')

  return (
    <Card className="p-4">
      <SectionTitle
        action={
          <Button size="sm" variant="secondary" icon={Sparkles} loading={running} onClick={() => run.mutate()} className="shrink-0">
            {running ? 'En cours' : picks.length ? 'Relancer' : 'Lancer'}
          </Button>
        }
      >
        Actions à surveiller
      </SectionTitle>
      {data?.day && (
        <p className="-mt-2 mb-3 text-label font-normal text-ink-faint">
          Sélection du {f.date(new Date(data.day).getTime() / 1000, true)} · {byAi ? `choisies par l'IA (${byAi.model})` : 'choisies par les règles'} parmi{' '}
          {data.status.candidates ? `${data.status.candidates} titres` : 'les listes Yahoo et les grandes valeurs européennes'}
        </p>
      )}
      {running && (
        <div className="mb-3 flex items-center gap-2 rounded-md bg-bg-200 px-3 py-2 text-label text-ink-muted">
          <Loader2 size={14} className="animate-spin" {...ICON} /> En cours : {data?.status.step ?? 'démarrage'}… (2 à 5 minutes)
        </div>
      )}
      {data?.status.state === 'error' && <p className="mb-3 text-label text-down">Échec de la sélection : {data.status.error}</p>}

      {isLoading ? (
        <Skeleton className="h-48" />
      ) : !picks.length ? (
        !running && (
          <EmptyState
            icon={Telescope}
            title="Pas encore de sélection"
            text="Chaque matin de semaine à 8 h, 5 actions hors de ta watchlist sont repérées puis choisies par l'IA. Tu peux aussi lancer la première maintenant."
          />
        )
      ) : (
        <ul className="divide-y divide-line">
          {picks.map((p) => {
            const now = quotes[p.symbol]?.price ?? p.current
            const since = now != null && p.price ? (now / p.price - 1) * 100 : null
            return (
              <li key={p.id} className="flex gap-3 py-3">
                <Link to={`/stock/${encodeURIComponent(p.symbol)}`} className="shrink-0">
                  <TickerLogo symbol={p.symbol} />
                </Link>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                    <Link to={`/stock/${encodeURIComponent(p.symbol)}`} className="num-sm text-ink hover:underline">
                      {p.symbol}
                    </Link>
                    {(p.theme_labels?.length ? p.theme_labels : [p.theme_label]).map((t) => (
                      <span key={t} className="rounded-sm bg-bg-200 px-1.5 py-0.5 text-label text-ink-muted">
                        {t}
                      </span>
                    ))}
                  </div>
                  {/* Nom sur sa propre ligne : dans une ligne flex-wrap, un texte « truncate » élargissait toute la carte. */}
                  <div className="truncate text-label font-normal text-ink-muted">{p.name}</div>
                  <p className="mt-1 break-words text-body text-ink-muted">{p.reason}</p>
                  <Estimates e={p.estimates} />
                  <p className="mt-1 num-xs text-ink-faint">
                    {f.price(p.price, p.currency)} à la sélection
                    {since != null && (
                      <>
                        {' · '}
                        <span className={cx(since > 0 && 'text-up', since < 0 && 'text-down')}>{f.signedPct(since)} depuis</span>
                      </>
                    )}
                    {p.source !== 'ia' && ' · choisie par les règles'}
                  </p>
                </div>
                <div className="shrink-0">
                  {inList.has(p.symbol) ? (
                    <span className="inline-flex size-8 items-center justify-center text-ink-faint" title="Dans ta watchlist">
                      <Check size={16} {...ICON} />
                    </span>
                  ) : (
                    <button
                      aria-label={`Ajouter ${p.symbol} à la watchlist`}
                      title="Ajouter à la watchlist"
                      onClick={() => add.mutate(p.symbol)}
                      className="inline-flex size-8 items-center justify-center rounded-md text-ink-muted hover:bg-bg-200 hover:text-ink"
                    >
                      <Plus size={16} {...ICON} />
                    </button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}

      <Scoreboard board={data?.scoreboard ?? {}} />
      <p className="mt-3 text-label font-normal text-ink-faint">
        Titres au potentiel pas encore réalisé (ceux qui ont déjà pris plus de 30 % en 3 mois sont écartés). Potentiel estimé : objectif moyen des analystes et
        fourchette où le cours a 68 % de chances de se trouver dans 3 mois selon sa volatilité. Ce sont des pistes à surveiller, pas des recommandations : rien ne garantit
        qu'un titre « pète », et le risque à la baisse est réel.
      </p>
    </Card>
  )
}

function Scoreboard({ board }: { board: Record<string, { n: number; avg: number; bench_avg: number; beat_share: number }> }) {
  const rows = Object.entries(board)
  return (
    <div className="mt-3 rounded-md border border-line p-3">
      <p className="mb-2 text-label text-ink-muted">Bilan des sélections passées (90 jours)</p>
      {rows.length ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {rows.map(([h, b]) => (
            <div key={h}>
              <p className="text-label font-normal text-ink-faint">Après {HORIZON_LABEL[h] ?? `${h} j`}</p>
              <p className={cx('num-sm', b.avg > b.bench_avg ? 'text-up' : 'text-down')}>{f.signedPct(b.avg)}</p>
              <p className="num-xs text-ink-faint">
                indice {f.signedPct(b.bench_avg)} · {f.num(b.beat_share, 0)}&nbsp;% battent l'indice · {b.n} choix
              </p>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-label font-normal text-ink-faint">Le bilan apparaîtra après quelques jours : chaque sélection est comparée à l'indice (S&P 500 ou Euro Stoxx 50).</p>
      )}
    </div>
  )
}

function Estimates({ e }: { e: WatchPick['estimates'] | undefined }) {
  if (!e || (!e.analyst_upside && !e.m3)) return null
  const pct = (v: number) => <span className={cx(v > 0 ? 'text-up' : 'text-down')}>{f.signedPct(v, 0)}</span>
  return (
    <p className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 num-xs text-ink-muted">
      <span className="font-sans text-label text-ink-faint">Potentiel estimé</span>
      {e.analyst_upside != null && (
        <span>
          analystes {pct(e.analyst_upside)}
          {e.analyst_count ? <span className="text-ink-faint"> ({f.num(e.analyst_count, 0)} avis)</span> : null}
        </span>
      )}
      {e.m3 && (
        <span>
          3 mois {pct(e.m3.low)} / {pct(e.m3.high)}
          <span className="text-ink-faint"> (68 %)</span>
        </span>
      )}
    </p>
  )
}
