import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Briefcase, Pencil, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import * as f from '../lib/format'
import type { Portfolio, Quote } from '../lib/types'
import { Button, Card, EmptyState, Field, IconButton, SectionTitle, Skeleton, TickerLogo, cx, inputClass } from './ui'

export function usePortfolio() {
  return useQuery({ queryKey: ['portfolio'], queryFn: api.portfolio, refetchInterval: 15_000 })
}

function Pnl({ v, pct, currency, decimals = 2, percent }: { v: number | null | undefined; pct?: number | null; currency?: string; decimals?: number; percent?: boolean }) {
  const t = f.trend(v)
  return (
    <span className={cx('num-sm', t === 'up' && 'text-up', t === 'down' && 'text-down', t === 'flat' && 'text-ink-muted')}>
      {t === 'up' ? '▲ ' : t === 'down' ? '▼ ' : ''}
      {percent ? f.signedPct(v, decimals) : f.signed(v, decimals)}
      {currency ? ` ${f.currencySymbol(currency)}` : ''}
      {pct != null && <span className="text-ink-faint"> ({f.signedPct(pct)})</span>}
    </span>
  )
}

/** Carte « Portefeuille » du tableau de bord : valeur totale en euros, gains du jour et depuis l'achat. */
export function PortfolioCard() {
  const { data, isLoading } = usePortfolio()
  return (
    <Card className="p-4">
      <SectionTitle>Portefeuille</SectionTitle>
      {isLoading ? (
        <Skeleton className="h-28" />
      ) : !data?.positions.length ? (
        <EmptyState icon={Briefcase} title="Aucune position" text="Ouvre la fiche d'un titre et renseigne « Ma position » (quantité et prix de revient) pour suivre tes gains." />
      ) : (
        <PortfolioBody pf={data} />
      )}
    </Card>
  )
}

function PortfolioBody({ pf }: { pf: Portfolio }) {
  const t = pf.total
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-x-8 gap-y-2">
        <div>
          <p className="text-label text-ink-muted">Valeur totale</p>
          <p className="price-lg text-ink">{f.price(t.value, 'EUR')}</p>
        </div>
        <div>
          <p className="text-label text-ink-muted">Aujourd'hui</p>
          <Pnl v={t.day_pnl} pct={t.day_pct} currency="EUR" />
        </div>
        <div>
          <p className="text-label text-ink-muted">Depuis l'achat</p>
          <Pnl v={t.pnl} pct={t.pnl_pct} currency="EUR" />
        </div>
      </div>
      {!t.complete && <p className="text-label font-normal text-ink-faint">Total partiel : une cotation ou un taux de change manque encore.</p>}
      <ul className="divide-y divide-line">
        {pf.positions.map((p) => (
          <li key={p.ticker}>
            <Link to={`/stock/${encodeURIComponent(p.ticker)}`} className="-mx-2 flex items-center gap-3 rounded-md px-2 py-2 hover:bg-bg-200">
              <TickerLogo symbol={p.ticker} size={28} />
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline gap-2">
                  <span className="num-sm text-ink">{p.ticker}</span>
                  <span className="num-xs text-ink-faint">
                    {f.num(p.quantity, p.quantity % 1 ? 2 : 0)} × {f.price(p.price, p.currency)}
                  </span>
                </div>
                <div className="mt-1 h-1 rounded-full bg-bg-300">
                  <div className="h-full rounded-full bg-line-strong" style={{ width: `${p.weight ?? 0}%` }} />
                </div>
              </div>
              <div className="flex flex-col items-end">
                <span className="num-sm text-ink">{f.price(p.value, p.currency)}</span>
                <Pnl v={p.pnl_pct} percent />
              </div>
            </Link>
          </li>
        ))}
      </ul>
      <p className="text-label font-normal text-ink-faint">
        {pf.positions.every((p) => p.price_source === 'ls')
          ? 'Valorisé au prix LS Exchange, comme dans Trade Republic.'
          : pf.positions.some((p) => p.price_source === 'ls')
            ? 'Lignes avec ISIN valorisées au prix LS Exchange (Trade Republic), les autres au prix Yahoo.'
            : 'Valorisé au prix Yahoo, converti en euros au cours de change actuel.'}{' '}
        Les barres montrent le poids de chaque ligne.
      </p>
    </div>
  )
}

/** Bloc « Ma position » de la fiche action. */
export function PositionCard({ symbol, quote }: { symbol: string; quote: Quote | undefined }) {
  const qc = useQueryClient()
  const { data } = usePortfolio()
  const pos = data?.positions.find((p) => p.ticker === symbol)
  const [editing, setEditing] = useState(false)
  const [qty, setQty] = useState('')
  const [cost, setCost] = useState('')
  const [isin, setIsin] = useState('')
  const [error, setError] = useState<string | null>(null)
  const cur = quote?.currency ?? pos?.currency ?? ''

  const save = useMutation({
    mutationFn: () => {
      const quantity = f.parseNumber(qty)
      const cost_price = f.parseNumber(cost)
      if (!quantity || quantity <= 0 || !cost_price || cost_price <= 0) throw new Error('Indique une quantité et un prix de revient positifs.')
      return api.setPosition(symbol, { quantity, cost_price, note: pos?.note ?? '', isin: isin.trim() })
    },
    onSuccess: (pf) => {
      qc.setQueryData(['portfolio'], pf)
      setEditing(false)
      setError(null)
    },
    onError: (e: Error) => setError(e.message),
  })
  const remove = useMutation({
    mutationFn: () => api.deletePosition(symbol),
    onSuccess: (pf) => qc.setQueryData(['portfolio'], pf),
  })

  const startEdit = () => {
    setQty(pos ? String(pos.quantity).replace('.', ',') : '')
    setIsin(pos?.isin ?? '')
    setCost(pos ? String(pos.cost_price).replace('.', ',') : quote?.price != null ? String(quote.price.toFixed(2)).replace('.', ',') : '')
    setEditing(true)
  }

  return (
    <Card className="p-4">
      <SectionTitle
        action={
          pos && !editing ? (
            <div className="flex gap-0.5">
              <IconButton icon={Pencil} label="Modifier la position" onClick={startEdit} />
              <IconButton icon={Trash2} label="Supprimer la position" onClick={() => remove.mutate()} className="hover:text-down" />
            </div>
          ) : null
        }
      >
        Ma position
      </SectionTitle>
      {editing ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate()
          }}
        >
          <div className="grid grid-cols-2 gap-3">
            <Field label="Quantité">
              <input inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} className={cx(inputClass, 'num-sm')} autoFocus />
            </Field>
            <Field label={`Prix de revient unitaire (${f.currencySymbol(cur) || cur})`}>
              <input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} className={cx(inputClass, 'num-sm')} />
            </Field>
          </div>
          <Field label="ISIN (facultatif)" hint="Pour valoriser la ligne au prix LS Exchange, comme Trade Republic. Ex. US67066G1040.">
            <input value={isin} onChange={(e) => setIsin(e.target.value.toUpperCase())} maxLength={12} placeholder="US67066G1040" className={cx(inputClass, 'num-sm uppercase')} />
          </Field>
          {error && <p className="text-label text-down">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
              Annuler
            </Button>
            <Button type="submit" variant="secondary" loading={save.isPending}>
              Enregistrer
            </Button>
          </div>
        </form>
      ) : pos ? (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5">
          {(
            [
              ['Quantité', f.num(pos.quantity, pos.quantity % 1 ? 2 : 0)],
              ['Prix de revient', f.price(pos.cost_price, cur)],
              ['Valeur', f.price(pos.value, cur)],
              ['Poids', pos.weight != null ? `${f.num(pos.weight, 1)} %` : '—'],
              ['Gain du jour', <Pnl key="d" v={pos.day_pnl} currency={cur} />],
              ['Gain total', <Pnl key="t" v={pos.pnl} pct={pos.pnl_pct} currency={cur} />],
            ] as [string, ReactNode][]
          ).map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-2 border-b border-line pb-2">
              <dt className="text-label font-normal text-ink-muted">{k}</dt>
              <dd className="num-sm text-ink">{v}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {pos && !editing && (
        <p className="mt-3 text-label font-normal text-ink-faint">
          {pos.price_source === 'ls'
            ? `Prix LS Exchange (bourse de Trade Republic) · ISIN ${pos.isin}`
            : pos.isin
              ? `Prix Yahoo : LS Exchange indisponible pour le moment${pos.ls_error ? ` (${pos.ls_error})` : ''}`
              : 'Prix Yahoo. Ajoute l\'ISIN pour utiliser le prix LS Exchange de Trade Republic.'}
        </p>
      )}
      {!pos && !editing && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-body text-ink-muted">Tu détiens ce titre ? Renseigne ta position pour suivre tes gains.</p>
          <Button variant="secondary" size="sm" onClick={startEdit}>
            Ajouter ma position
          </Button>
        </div>
      )}
    </Card>
  )
}
