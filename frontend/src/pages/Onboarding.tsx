import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { X } from 'lucide-react'
import { api } from '../lib/api'
import { useWatchlist } from '../lib/hooks'
import { useLive } from '../lib/live'
import { useAlertEditor } from '../components/AlertEditor'
import { Wordmark } from '../components/Nav'
import { PushSetup } from '../components/PushSetup'
import { SearchField } from '../components/SearchField'
import { Button, ChangeBadge, ICON, Price, TickerLogo, cx } from '../components/ui'

const SUGGESTIONS = ['AAPL', 'NVDA', 'MSFT', 'MC.PA', 'AIR.PA', 'TTE.PA', 'GALP.LS', 'EDP.LS', 'SAP.DE']
const STEPS = ['Ajoute des titres', 'Active les notifications', 'Crée ta première alerte']

export function Onboarding() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const wl = useWatchlist().data
  const quotes = useLive((s) => s.quotes)
  const openEditor = useAlertEditor((s) => s.open)
  const symbols = wl?.items.map((i) => i.symbol) ?? []
  const [error, setError] = useState<string | null>(null)

  const add = useMutation({
    mutationFn: (s: string) => api.addToWatchlist(s),
    onSuccess: (r) => {
      setError(null)
      useLive.getState().setQuotes([r.quote])
      qc.invalidateQueries({ queryKey: ['watchlist'] })
    },
    onError: (e: Error) => setError(e.message),
  })
  const remove = useMutation({ mutationFn: (s: string) => api.removeFromWatchlist(s), onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }) })

  const finish = async (then?: () => void) => {
    await api.updateSettings({ onboarded: true })
    await qc.invalidateQueries({ queryKey: ['settings'] })
    navigate('/', { replace: true })
    then?.()
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-lg flex-col gap-6 p-4 pt-8">
      <div className="flex items-center justify-between">
        <Wordmark />
        <Button variant="ghost" size="sm" onClick={() => finish()}>
          Passer
        </Button>
      </div>
      <ol className="flex gap-2" aria-label="Étapes">
        {STEPS.map((s, i) => (
          <li key={s} className="flex-1">
            <div className={cx('h-1 rounded-full', i <= step ? 'bg-accent' : 'bg-bg-300')} />
            <span className={cx('mt-1.5 block text-label', i === step ? 'text-ink' : 'text-ink-faint')}>
              {i + 1}. {s}
            </span>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <section className="flex flex-col gap-4">
          <div>
            <h1 className="text-title">Quelles actions veux-tu suivre ?</h1>
            <p className="text-body text-ink-muted">Cherche par nom ou ticker. US et Europe (Paris, Lisbonne, Francfort…).</p>
          </div>
          <SearchField autoFocus existing={symbols} onPick={(r) => add.mutate(r.symbol)} />
          {error && <p className="text-label text-down">{error}</p>}
          <div className="flex flex-wrap gap-1.5">
            {SUGGESTIONS.filter((s) => !symbols.includes(s)).map((s) => (
              <button key={s} onClick={() => add.mutate(s)} className="h-7 rounded-md border border-line-strong px-2.5 num-sm text-ink-muted hover:text-ink">
                + {s}
              </button>
            ))}
          </div>
          {symbols.length > 0 && (
            <ul className="divide-y divide-line rounded-lg border border-line bg-bg-100">
              {symbols.map((s) => {
                const q = quotes[s] ?? wl?.items.find((i) => i.symbol === s)?.quote
                return (
                  <li key={s} className="flex items-center gap-3 px-3 py-2">
                    <TickerLogo symbol={s} size={28} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-body text-ink">{q?.name ?? s}</div>
                      <div className="num-xs text-ink-faint">{s}</div>
                    </div>
                    {q && (
                      <div className="flex flex-col items-end">
                        <Price value={q.price} currency={q.currency} size="sm" />
                        <ChangeBadge pct={q.change_pct} variant="plain" />
                      </div>
                    )}
                    <button aria-label={`Retirer ${s}`} onClick={() => remove.mutate(s)} className="rounded-sm p-1 text-ink-faint hover:text-ink">
                      <X size={14} {...ICON} />
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          <Button variant="primary" className="self-end" disabled={!symbols.length} onClick={() => setStep(1)}>
            Continuer
          </Button>
        </section>
      )}

      {step === 1 && (
        <section className="flex flex-col gap-4">
          <div>
            <h1 className="text-title">Reçois les alertes, même app fermée</h1>
            <p className="text-body text-ink-muted">Active le push sur cet appareil. Tu pourras aussi brancher ntfy ou Discord dans les réglages.</p>
          </div>
          <div className="rounded-lg border border-line bg-bg-100 p-4">
            <PushSetup compact />
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => setStep(0)}>
              Retour
            </Button>
            <Button variant="secondary" onClick={() => setStep(2)}>
              Continuer
            </Button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="flex flex-col gap-4">
          <div>
            <h1 className="text-title">Ta première alerte</h1>
            <p className="text-body text-ink-muted">
              Par exemple : « Quand <span className="num-sm text-ink">{symbols[0] ?? 'NVDA'}</span> baisse de 3 % dans la journée, préviens-moi. »
            </p>
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => finish()}>
              Plus tard
            </Button>
            <Button variant="primary" onClick={() => finish(() => openEditor({ ticker: symbols[0] }))}>
              Créer une alerte
            </Button>
          </div>
        </section>
      )}
    </div>
  )
}
