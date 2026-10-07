import { useEffect, useState, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { X } from 'lucide-react'
import { create } from 'zustand'
import { api } from '../lib/api'
import * as f from '../lib/format'
import { useSettings } from '../lib/hooks'
import { useQuote } from '../lib/live'
import type { Alert, AlertInput, AlertType, Channel, Frequency } from '../lib/types'
import { Modal } from './Modal'
import { SearchField } from './SearchField'
import { Button, ChangeBadge, CHANNELS, ChannelChip, Field, ICON, Segmented, TickerLogo, cx, inputClass } from './ui'

// --- Ouverture depuis n'importe où ------------------------------------------------------------------
interface EditorTarget {
  ticker?: string
  price?: number
  alert?: Alert
}
export const useAlertEditor = create<{ target: EditorTarget | null; open: (t?: EditorTarget) => void; close: () => void }>((set) => ({
  target: null,
  open: (t = {}) => set({ target: t }),
  close: () => set({ target: null }),
}))

type Condition = 'above' | 'below' | 'up' | 'down' | 'steps'
const CONDITIONS: { value: Condition; label: string }[] = [
  { value: 'above', label: 'passe au-dessus de' },
  { value: 'below', label: 'passe en dessous de' },
  { value: 'up', label: 'monte de' },
  { value: 'down', label: 'baisse de' },
  { value: 'steps', label: 'bouge par paliers de' },
]
const COOLDOWNS = [5, 15, 30, 60, 240, 1440]

function conditionOf(a: Alert): Condition {
  if (a.type === 'steps') return 'steps'
  return (a.params.direction ?? 'above') as Condition
}

function typeOf(c: Condition): AlertType {
  return c === 'above' || c === 'below' ? 'price' : c === 'steps' ? 'steps' : 'day_change'
}

function Token({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('inline-flex h-8 items-center rounded-md border border-line-strong bg-bg-300 align-middle', className)}>{children}</span>
}

export function AlertEditorHost() {
  const target = useAlertEditor((s) => s.target)
  const close = useAlertEditor((s) => s.close)
  return (
    <Modal open={!!target} onClose={close} title={target?.alert ? "Modifier l'alerte" : 'Nouvelle alerte'}>
      {target && <AlertForm key={JSON.stringify(target)} target={target} onDone={close} />}
    </Modal>
  )
}

function AlertForm({ target, onDone }: { target: EditorTarget; onDone: () => void }) {
  const qc = useQueryClient()
  const settings = useSettings().data
  const editing = target.alert
  const [ticker, setTicker] = useState(editing?.ticker ?? target.ticker ?? '')
  const quote = useQuote(ticker || undefined)
  const [cond, setCond] = useState<Condition>(editing ? conditionOf(editing) : target.price != null ? 'above' : 'down')
  const [value, setValue] = useState(() => {
    if (editing) return String(editing.params.price ?? editing.params.pct ?? editing.params.step ?? '').replace('.', ',')
    if (target.price != null) return String(target.price).replace('.', ',')
    return '3'
  })
  const [channels, setChannels] = useState<Channel[]>(editing?.channels ?? settings?.default_channels ?? ['push'])
  const [frequency, setFrequency] = useState<Frequency>(editing?.frequency ?? 'once')
  const [cooldown, setCooldown] = useState(editing?.cooldown_min ?? 30)
  const [hours, setHours] = useState<'market' | 'always'>(editing?.active_hours ?? 'market')
  const [note, setNote] = useState(editing?.note ?? '')
  const [error, setError] = useState<string | null>(null)

  // Prix venu du graphique : le sens découle de la position par rapport au cours.
  useEffect(() => {
    if (!editing && target.price != null && quote?.price != null) setCond(target.price >= quote.price ? 'above' : 'below')
  }, [quote?.price != null])

  const isPrice = cond === 'above' || cond === 'below'
  const num = f.parseNumber(value)

  const save = useMutation({
    mutationFn: async () => {
      if (!ticker) throw new Error('Choisis un titre.')
      if (num == null || num <= 0) throw new Error(isPrice ? 'Indique un prix positif.' : 'Indique un pourcentage positif.')
      if (!channels.length) throw new Error('Choisis au moins un canal.')
      const type = typeOf(cond)
      const params = type === 'price' ? { direction: cond, price: num } : type === 'day_change' ? { direction: cond, pct: num } : { step: num }
      const body: AlertInput = { ticker, type, params: params as AlertInput['params'], channels, frequency, cooldown_min: cooldown, active_hours: hours, note }
      return editing ? api.updateAlert(editing.id, { ...body, enabled: true }) : api.createAlert(body)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['alerts'] })
      onDone()
    },
    onError: (e: Error) => setError(e.message),
  })

  const del = useMutation({
    mutationFn: () => api.deleteAlert(editing!.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['alerts'] })
      onDone()
    },
  })

  const configured = (c: Channel) =>
    !settings || (c === 'push' ? settings.push.enabled : c === 'ntfy' ? settings.ntfy.enabled && !!settings.ntfy.topic : settings.discord.enabled && !!settings.discord.webhook_url)
  const unconfigured = channels.filter((c) => !configured(c))

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        setError(null)
        save.mutate()
      }}
      className="flex flex-col gap-5"
    >
      {/* La phrase */}
      <div className="rounded-lg border border-line bg-bg-000/40 p-4 text-[15px] leading-[2.4] text-ink-muted">
        <span>Quand </span>
        {ticker ? (
          <Token className="gap-1.5 pl-1.5 pr-1 font-medium text-ink">
            <TickerLogo symbol={ticker} size={20} />
            <span className="num-sm">{ticker}</span>
            {!editing && !target.ticker && (
              <button type="button" aria-label="Changer de titre" onClick={() => setTicker('')} className="ml-0.5 rounded-sm p-0.5 text-ink-faint hover:text-ink">
                <X size={13} {...ICON} />
              </button>
            )}
          </Token>
        ) : (
          <span className="inline-block w-full align-middle leading-normal sm:w-64">
            <SearchField autoFocus placeholder="Quel titre ?" onPick={(r) => setTicker(r.symbol)} />
          </span>
        )}{' '}
        <Token>
          <select
            aria-label="Condition"
            value={cond}
            onChange={(e) => setCond(e.target.value as Condition)}
            className="h-full cursor-pointer bg-transparent px-2 text-[14px] font-medium text-ink outline-none"
          >
            {CONDITIONS.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </Token>{' '}
        <Token className="pr-2">
          <input
            aria-label={isPrice ? 'Prix' : 'Pourcentage'}
            inputMode="decimal"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className="h-full w-20 bg-transparent px-2 text-right num-sm text-ink outline-none"
          />
          <span className="num-sm text-ink-muted">{isPrice ? f.currencySymbol(quote?.currency) || '' : '%'}</span>
        </Token>
        {(cond === 'up' || cond === 'down' || cond === 'steps') && <span> dans la journée</span>}
        <span>, préviens-moi par </span>
        <span className="inline-flex flex-wrap gap-1.5 align-middle">
          {CHANNELS.map((c) => (
            <ChannelChip
              key={c.id}
              channel={c.id}
              active={channels.includes(c.id)}
              onClick={() => setChannels((cur) => (cur.includes(c.id) ? cur.filter((x) => x !== c.id) : [...cur, c.id]))}
            />
          ))}
        </span>
        <span>.</span>
      </div>

      {quote && (
        <p className="-mt-3 flex flex-wrap items-center gap-2 text-label text-ink-faint">
          Cours actuel <span className="num-sm text-ink">{f.price(quote.price, quote.currency)}</span>
          <ChangeBadge pct={quote.change_pct} variant="plain" />
          {isPrice && num != null && quote.price ? <span>· seuil à {f.signedPct((num / quote.price - 1) * 100)} du cours</span> : null}
        </p>
      )}
      {unconfigured.length > 0 && (
        <p className="-mt-2 text-label text-accent-ink">
          {unconfigured.map((c) => CHANNELS.find((x) => x.id === c)!.label).join(', ')} n'est pas encore configuré :{' '}
          <Link to="/settings" onClick={onDone} className="underline underline-offset-2">
            ouvrir les réglages
          </Link>
          .
        </p>
      )}

      <div className="grid grid-cols-1 gap-4">
        <Field label="Fréquence">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              label="Fréquence"
              value={frequency}
              onChange={setFrequency}
              options={[
                { value: 'once', label: 'Une seule fois' },
                { value: 'cooldown', label: 'À chaque fois' },
                { value: 'daily', label: '1× par jour' },
              ]}
            />
            {frequency === 'cooldown' && (
              <select aria-label="Délai minimum" value={cooldown} onChange={(e) => setCooldown(Number(e.target.value))} className={cx(inputClass, 'h-8 w-auto pr-8')}>
                {COOLDOWNS.map((m) => (
                  <option key={m} value={m}>
                    délai {m < 60 ? `${m} min` : m < 1440 ? `${m / 60} h` : '24 h'}
                  </option>
                ))}
              </select>
            )}
          </div>
        </Field>
        <Field label="Plage horaire" hint={hours === 'market' ? 'Rien en dehors des heures de séance de la place.' : 'Le « ne pas déranger » des réglages reste appliqué.'}>
          <Segmented
            label="Plage horaire"
            value={hours}
            onChange={setHours}
            options={[
              { value: 'market', label: 'Pendant le marché' },
              { value: 'always', label: 'Tout le temps' },
            ]}
          />
        </Field>
        <Field label="Note (facultatif)">
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={2}
            maxLength={500}
            placeholder="Ex. : revoir la thèse si ça casse 200"
            className={cx(inputClass, 'h-auto py-2 resize-none')}
          />
        </Field>
      </div>

      {error && (
        <p role="alert" className="text-body text-down">
          {error}
        </p>
      )}
      <div className="flex items-center justify-between gap-2 border-t border-line pt-4">
        {editing ? (
          <Button type="button" variant="danger" onClick={() => del.mutate()} loading={del.isPending}>
            Supprimer
          </Button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Button type="button" variant="ghost" onClick={onDone}>
            Annuler
          </Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {editing ? 'Enregistrer' : "Créer l'alerte"}
          </Button>
        </div>
      </div>
    </form>
  )
}
