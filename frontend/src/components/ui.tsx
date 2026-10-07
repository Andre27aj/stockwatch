import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { Loader2, MessageCircle, Monitor, Smartphone, type LucideIcon } from 'lucide-react'
import * as f from '../lib/format'
import type { Channel, Freshness, MarketInfo, Period } from '../lib/types'
import type { Connection } from '../lib/live'
import { useNow } from '../lib/hooks'

export const ICON = { strokeWidth: 1.75 } as const

export function cx(...c: (string | false | null | undefined)[]): string {
  return c.filter(Boolean).join(' ')
}

// --- Button ----------------------------------------------------------------------------------
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: 'md' | 'sm'
  icon?: LucideIcon
  loading?: boolean
}

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-accent text-on-accent hover:brightness-105 active:brightness-95',
  secondary: 'bg-bg-200 text-ink border border-line-strong hover:bg-bg-300',
  ghost: 'text-ink-muted hover:text-ink hover:bg-bg-200',
  danger: 'text-down border border-line-strong hover:bg-down-soft',
}

export function Button({ variant = 'secondary', size = 'md', icon: Icon, loading, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-md font-medium whitespace-nowrap transition-[background,filter,color] duration-150 disabled:opacity-50 disabled:pointer-events-none select-none',
        size === 'md' ? 'h-9 px-3.5 text-[13px]' : 'h-7 px-2.5 text-label',
        VARIANTS[variant],
        className,
      )}
    >
      {loading ? <Loader2 size={15} className="animate-spin" {...ICON} /> : Icon && <Icon size={15} {...ICON} />}
      {children}
    </button>
  )
}

export function IconButton({ icon: Icon, label, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { icon: LucideIcon; label: string }) {
  return (
    <button
      {...rest}
      aria-label={label}
      title={label}
      className={cx('inline-flex size-8 items-center justify-center rounded-md text-ink-muted hover:bg-bg-200 hover:text-ink transition-colors duration-150', className)}
    >
      <Icon size={17} {...ICON} />
    </button>
  )
}

// --- Switch ----------------------------------------------------------------------------------
export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation()
        onChange(!checked)
      }}
      className={cx(
        'relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-150 disabled:opacity-50',
        checked ? 'bg-accent border-accent' : 'bg-bg-300 border-line-strong',
      )}
    >
      <span
        className={cx(
          'inline-block size-3.5 rounded-full transition-transform duration-150',
          checked ? 'translate-x-[18px] bg-on-accent' : 'translate-x-[2px] bg-ink-muted',
        )}
      />
    </button>
  )
}

// --- Skeleton / EmptyState -----------------------------------------------------------------------
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx('skeleton rounded-sm', className)} />
}

export function EmptyState({ icon: Icon, title, text, action }: { icon?: LucideIcon; title: string; text: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center px-6 py-12 gap-2">
      {Icon && (
        <div className="mb-2 flex size-11 items-center justify-center rounded-full bg-bg-200 text-ink-muted">
          <Icon size={20} {...ICON} />
        </div>
      )}
      <h3 className="text-heading">{title}</h3>
      <p className="text-body text-ink-muted max-w-xs">{text}</p>
      {action && <div className="mt-3">{action}</div>}
    </div>
  )
}

// --- ChangeBadge -------------------------------------------------------------------------------
export function ChangeBadge({ pct, change, variant = 'soft', decimals, className }: { pct: number | null | undefined; change?: number | null; variant?: 'soft' | 'plain'; decimals?: number; className?: string }) {
  const t = f.trend(pct)
  const arrow = t === 'up' ? '▲' : t === 'down' ? '▼' : ''
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1 num-sm whitespace-nowrap',
        variant === 'soft' && 'rounded-sm px-1.5 py-0.5',
        t === 'up' && 'text-up',
        t === 'down' && 'text-down',
        t === 'flat' && 'text-ink-muted',
        variant === 'soft' && t === 'up' && 'bg-up-soft',
        variant === 'soft' && t === 'down' && 'bg-down-soft',
        variant === 'soft' && t === 'flat' && 'bg-bg-200',
        className,
      )}
    >
      {arrow && <span aria-hidden className="text-[9px]">{arrow}</span>}
      {change != null && <span>{f.signed(change, decimals)}</span>}
      <span>{change != null ? `(${f.signedPct(pct)})` : f.signedPct(pct)}</span>
    </span>
  )
}

// --- Price (flashe à chaque tick) --------------------------------------------------------------
const PRICE_SIZES = { xl: 'price-xl', lg: 'price-lg', md: 'num-md', sm: 'num-sm' }

export function Price({ value, currency, size = 'md', className, muted }: { value: number | null | undefined; currency?: string; size?: keyof typeof PRICE_SIZES; className?: string; muted?: boolean }) {
  const prev = useRef(value)
  const [flash, setFlash] = useState<{ dir: 'up' | 'down'; n: number } | null>(null)
  useEffect(() => {
    if (value != null && prev.current != null && value !== prev.current) {
      const dir = value > prev.current ? 'up' : 'down'
      setFlash((fl) => ({ dir, n: (fl?.n ?? 0) + 1 }))
    }
    prev.current = value
  }, [value])
  return (
    <span
      key={flash?.n}
      className={cx(PRICE_SIZES[size], 'rounded-sm -mx-1 px-1', flash && `flash-${flash.dir}`, muted ? 'text-ink-faint' : 'text-ink', className)}
    >
      {f.price(value, currency)}
    </span>
  )
}

// --- DataBadge -----------------------------------------------------------------------------------
export function LiveDot({ className }: { className?: string }) {
  return <span aria-hidden className={cx('live-dot inline-block size-1.5 rounded-full bg-live', className)} />
}

export function DataBadge({ freshness, connection }: { freshness: Freshness | undefined; connection?: Connection }) {
  const base = 'inline-flex items-center gap-1.5 rounded-sm px-1.5 py-0.5 text-label border'
  if (connection === 'reconnecting' && freshness !== 'closed')
    return (
      <span className={cx(base, 'border-accent/40 text-accent-ink')}>
        <Loader2 size={11} className="animate-spin" {...ICON} /> Reconnexion…
      </span>
    )
  if (freshness === 'live')
    return (
      <span className={cx(base, 'border-line text-ink-muted')}>
        <LiveDot /> Direct
      </span>
    )
  if (freshness === 'delayed') return <span className={cx(base, 'border-line text-ink-muted')}>Différé 15 min</span>
  if (freshness === 'closed') return <span className={cx(base, 'border-line text-ink-faint')}>Clôture</span>
  return null
}

// --- MarketStatus --------------------------------------------------------------------------------
const STATUS_LABEL = { open: 'Marché ouvert', pre: 'Pré-marché', post: 'Après-clôture', closed: 'Fermé' }

export function MarketStatus({ market, compact }: { market: MarketInfo | undefined; compact?: boolean }) {
  const now = useNow(30_000)
  if (!market) return null
  const s = market.status
  return (
    <span className={cx('inline-flex items-center gap-1.5 overline', s === 'open' ? 'text-live' : 'text-ink-faint')}>
      {s === 'open' ? <LiveDot /> : <span aria-hidden className={cx('inline-block size-1.5 rounded-full', s === 'closed' ? 'bg-ink-faint' : 'bg-accent')} />}
      {STATUS_LABEL[s]}
      {!compact && s !== 'open' && market.next_open && (
        <span className="normal-case tracking-normal font-medium num-xs text-ink-faint">· ouvre dans {f.countdown(market.next_open, now)}</span>
      )}
    </span>
  )
}

// --- TickerLogo ------------------------------------------------------------------------------------
const HUES = [210, 160, 30, 280, 340, 190, 50, 250]
export function TickerLogo({ symbol, size = 32 }: { symbol: string; size?: number }) {
  const clean = symbol.replace(/^\^/, '').split(/[.=]/)[0]
  const initials = clean.slice(0, clean.length <= 3 ? 3 : 2)
  const hue = HUES[[...symbol].reduce((a, c) => a + c.charCodeAt(0), 0) % HUES.length]
  return (
    <span
      aria-hidden
      className="inline-flex shrink-0 items-center justify-center rounded-full font-mono font-medium"
      style={{
        width: size,
        height: size,
        fontSize: size * (initials.length > 2 ? 0.3 : 0.36),
        background: `color-mix(in oklab, hsl(${hue} 60% 50%) 18%, var(--bg-200))`,
        color: `color-mix(in oklab, hsl(${hue} 70% 60%) 70%, var(--ink))`,
      }}
    >
      {initials}
    </span>
  )
}

// --- ChannelChip -------------------------------------------------------------------------------------
export const CHANNELS: { id: Channel; label: string; icon: LucideIcon }[] = [
  { id: 'push', label: 'Push', icon: Monitor },
  { id: 'ntfy', label: 'ntfy', icon: Smartphone },
  { id: 'discord', label: 'Discord', icon: MessageCircle },
]

export function ChannelChip({ channel, active, onClick, disabled, title }: { channel: Channel; active: boolean; onClick?: () => void; disabled?: boolean; title?: string }) {
  const c = CHANNELS.find((x) => x.id === channel)!
  const Icon = c.icon
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={cx(
        'inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-label transition-colors duration-150 disabled:opacity-40',
        active ? 'border-accent bg-accent-soft text-accent-ink' : 'border-line-strong text-ink-muted hover:text-ink',
      )}
    >
      <Icon size={13} {...ICON} />
      {c.label}
    </button>
  )
}

export function ChannelIcons({ channels }: { channels: Channel[] }) {
  return (
    <span className="inline-flex items-center gap-1 text-ink-faint">
      {CHANNELS.filter((c) => channels.includes(c.id)).map(({ id, label, icon: Icon }) => (
        <Icon key={id} size={13} aria-label={label} {...ICON} />
      ))}
    </span>
  )
}

// --- Segmented / PeriodSelector ---------------------------------------------------------------------
export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex rounded-md bg-bg-100 border border-line p-0.5 gap-0.5 overflow-x-auto max-w-full scrollbar-thin">
      {options.map((o) => (
        <button
          key={o.value}
          role="tab"
          aria-selected={o.value === value}
          onClick={() => onChange(o.value)}
          className={cx(
            'h-7 shrink-0 rounded-sm px-2.5 num-sm transition-colors duration-150',
            o.value === value ? 'bg-bg-300 text-ink' : 'text-ink-muted hover:text-ink',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export const PERIODS: { value: Period; label: string }[] = [
  { value: '1D', label: '1J' },
  { value: '5D', label: '5J' },
  { value: '1M', label: '1M' },
  { value: '6M', label: '6M' },
  { value: 'YTD', label: 'YTD' },
  { value: '1Y', label: '1A' },
  { value: '5Y', label: '5A' },
  { value: 'MAX', label: 'Max' },
]

export function PeriodSelector({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  return <Segmented label="Période" options={PERIODS} value={value} onChange={onChange} />
}

// --- Champs ----------------------------------------------------------------------------------------
export const inputClass =
  'h-9 w-full rounded-md border border-line-strong bg-bg-300 px-3 text-body text-ink placeholder:text-ink-faint outline-none focus:border-focus'

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-label text-ink-muted">{label}</span>
      {children}
      {hint && <span className="text-label font-normal text-ink-faint">{hint}</span>}
    </label>
  )
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <section className={cx('rounded-lg bg-bg-100 border border-line', className)}>{children}</section>
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 mb-3">
      <h2 className="min-w-0 text-heading">{children}</h2>
      {action}
    </div>
  )
}
