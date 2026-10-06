import { useEffect, useRef, useState, type HTMLAttributes } from 'react'
import { Bell, BellPlus, ExternalLink, GripVertical, MoreHorizontal, Trash2 } from 'lucide-react'
import type { Quote } from '../lib/types'
import { Sparkline } from './Sparkline'
import { ChangeBadge, ICON, Price, Skeleton, TickerLogo, cx } from './ui'

interface Props {
  symbol: string
  quote: Quote | undefined
  spark: [number, number][] | undefined
  hasAlert: boolean
  selected?: boolean
  onOpen: () => void
  onNewAlert: () => void
  onRemove: () => void
  dragHandle?: HTMLAttributes<HTMLButtonElement>
  showHandle?: boolean
}

export function WatchlistRow({ symbol, quote, spark, hasAlert, selected, onOpen, onNewAlert, onRemove, dragHandle, showHandle }: Props) {
  const [menu, setMenu] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const closed = quote?.market.status !== 'open'
  const delayed = quote?.freshness === 'delayed'

  useEffect(() => {
    if (!menu) return
    const close = (e: MouseEvent) => !menuRef.current?.contains(e.target as Node) && setMenu(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [menu])

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={(e) => e.key === 'Enter' && onOpen()}
      className={cx(
        'group relative flex items-center gap-3 px-4 py-2.5 cursor-pointer outline-none transition-colors duration-150 focus-visible:bg-bg-200',
        selected ? 'bg-bg-300' : 'hover:bg-bg-200',
      )}
    >
      {showHandle && (
        <button
          {...dragHandle}
          onClick={(e) => e.stopPropagation()}
          aria-label={`Déplacer ${symbol}`}
          className="-ml-2 touch-none cursor-grab text-ink-faint hover:text-ink-muted active:cursor-grabbing"
        >
          <GripVertical size={15} {...ICON} />
        </button>
      )}
      <TickerLogo symbol={symbol} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="num-sm text-ink">{symbol}</span>
          {hasAlert && <Bell size={12} className="shrink-0 text-accent" aria-label="Alerte active" {...ICON} />}
          {delayed && <span title="Données différées" className="rounded-sm border border-line px-0.5 num-xs text-[10px] text-ink-faint">15'</span>}
        </div>
        <div className="truncate text-label font-normal text-ink-muted">{quote?.name || symbol}</div>
      </div>
      <Sparkline points={spark} prevClose={quote?.prev_close} last={quote?.price} closed={closed} className="hidden min-[380px]:block shrink-0" />
      <div className="flex w-[104px] shrink-0 flex-col items-end gap-0.5">
        {quote ? (
          <>
            <Price value={quote.price} currency={quote.currency} />
            <ChangeBadge pct={quote.change_pct} variant="plain" />
          </>
        ) : (
          <>
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-3.5 w-14" />
          </>
        )}
      </div>
      <div ref={menuRef} className="relative -mr-2">
        <button
          aria-label={`Actions pour ${symbol}`}
          aria-haspopup="menu"
          aria-expanded={menu}
          onClick={(e) => {
            e.stopPropagation()
            setMenu((m) => !m)
          }}
          className="flex size-7 items-center justify-center rounded-md text-ink-faint hover:bg-bg-300 hover:text-ink lg:opacity-0 lg:group-hover:opacity-100 focus-visible:opacity-100"
        >
          <MoreHorizontal size={16} {...ICON} />
        </button>
        {menu && (
          <div role="menu" onClick={(e) => e.stopPropagation()} className="anim-fade absolute right-0 top-8 z-30 w-48 rounded-lg bg-bg-100 py-1 shadow-pop">
            <MenuItem icon={BellPlus} label="Nouvelle alerte" accent onClick={() => (setMenu(false), onNewAlert())} />
            <MenuItem icon={ExternalLink} label="Ouvrir la fiche" onClick={() => (setMenu(false), onOpen())} />
            <MenuItem icon={Trash2} label="Retirer de la liste" danger onClick={() => (setMenu(false), onRemove())} />
          </div>
        )}
      </div>
    </div>
  )
}

function MenuItem({ icon: Icon, label, onClick, danger, accent }: { icon: typeof Bell; label: string; onClick: () => void; danger?: boolean; accent?: boolean }) {
  return (
    <button role="menuitem" onClick={onClick} className={cx('flex w-full items-center gap-2 px-3 py-2 text-body hover:bg-bg-200', danger ? 'text-down' : 'text-ink')}>
      <Icon size={15} className={accent ? 'text-accent-ink' : undefined} {...ICON} /> {label}
    </button>
  )
}

export function WatchlistRowSkeleton() {
  return (
    <div className="flex items-center gap-3 px-4 py-2.5">
      <Skeleton className="size-8 rounded-full" />
      <div className="flex-1 space-y-1.5">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-3 w-16" />
      </div>
      <Skeleton className="h-7 w-[72px]" />
      <div className="flex w-[104px] flex-col items-end gap-1">
        <Skeleton className="h-4 w-20" />
        <Skeleton className="h-3.5 w-14" />
      </div>
    </div>
  )
}
