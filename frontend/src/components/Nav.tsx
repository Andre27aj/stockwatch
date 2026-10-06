import { NavLink } from 'react-router-dom'
import { Bell, BellRing, LayoutDashboard, List, Settings } from 'lucide-react'
import { useLive } from '../lib/live'
import { DataBadge, ICON, cx } from './ui'
import { useAlertEditor } from './AlertEditor'
import { BellPlus } from 'lucide-react'

const ITEMS = [
  { to: '/', label: 'Accueil', icon: LayoutDashboard, end: true },
  { to: '/watchlist', label: 'Watchlist', icon: List },
  { to: '/alerts', label: 'Alertes', icon: Bell },
  { to: '/notifications', label: 'Notifs', longLabel: 'Notifications', icon: BellRing, badge: true },
  { to: '/settings', label: 'Réglages', icon: Settings },
]

function UnreadBadge({ n, className }: { n: number; className?: string }) {
  if (!n) return null
  return (
    <span aria-label={`${n} non lues`} className={cx('inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 num-xs font-medium text-on-accent', className)}>
      {n > 99 ? '99+' : n}
    </span>
  )
}

export function Wordmark() {
  return <span className="text-[17px] font-semibold tracking-tight text-ink">StockWatch</span>
}

export function Sidebar() {
  const unread = useLive((s) => s.unread)
  const connection = useLive((s) => s.connection)
  const openEditor = useAlertEditor((s) => s.open)
  return (
    <aside className="sticky top-0 hidden h-dvh w-56 shrink-0 flex-col border-r border-line bg-bg-100 px-3 py-4 lg:flex">
      <div className="px-2 pb-5">
        <Wordmark />
      </div>
      <nav className="flex flex-col gap-0.5">
        {ITEMS.map(({ to, label, longLabel, icon: Icon, end, badge }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cx('flex h-9 items-center gap-2.5 rounded-md px-2.5 text-body transition-colors duration-150', isActive ? 'bg-bg-200 text-ink font-medium' : 'text-ink-muted hover:bg-bg-200 hover:text-ink')
            }
          >
            <Icon size={18} {...ICON} />
            <span className="flex-1">{longLabel ?? label}</span>
            {badge && <UnreadBadge n={unread} />}
          </NavLink>
        ))}
      </nav>
      <button
        onClick={() => openEditor()}
        className="mt-4 flex h-9 items-center justify-center gap-1.5 rounded-md bg-accent text-[13px] font-medium text-on-accent hover:brightness-105"
      >
        <BellPlus size={15} {...ICON} /> Nouvelle alerte
      </button>
      <div className="mt-auto px-2">{connection !== 'open' && <DataBadge freshness="live" connection="reconnecting" />}</div>
    </aside>
  )
}

export function TabBar() {
  const unread = useLive((s) => s.unread)
  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-bg-100/95 backdrop-blur safe-bottom lg:hidden">
      <div className="mx-auto flex max-w-xl">
        {ITEMS.map(({ to, label, icon: Icon, end, badge }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) => cx('relative flex h-14 flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium', isActive ? 'text-ink' : 'text-ink-faint')}
          >
            <span className="relative">
              <Icon size={20} {...ICON} />
              {badge && <UnreadBadge n={unread} className="absolute -right-2.5 -top-1.5" />}
            </span>
            {label}
          </NavLink>
        ))}
      </div>
    </nav>
  )
}
