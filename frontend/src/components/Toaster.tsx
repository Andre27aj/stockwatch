import { Bell, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import * as f from '../lib/format'
import { useLive } from '../lib/live'
import { ICON } from './ui'

/** Notifications in-app au déclenchement d'une alerte (max 3 empilées, 8 s). */
export function Toaster() {
  const toasts = useLive((s) => s.toasts)
  const dismiss = useLive((s) => s.dismissToast)
  const navigate = useNavigate()
  if (!toasts.length) return null
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-0 top-0 z-[60] flex flex-col items-center gap-2 p-3 lg:inset-x-auto lg:right-4 lg:top-4 lg:items-end">
      {toasts.map((t) => (
        <div key={t.id} role="status" className="anim-sheet pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-lg bg-bg-100 p-3 shadow-pop">
          <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-ink">
            <Bell size={14} {...ICON} />
          </span>
          <button
            className="min-w-0 flex-1 text-left"
            onClick={() => {
              dismiss(t.id)
              navigate(`/stock/${encodeURIComponent(t.ticker)}?event=${t.id}`)
            }}
          >
            <div className="text-body font-medium text-ink">{t.payload.title}</div>
            <div className="mt-0.5 line-clamp-2 text-label font-normal text-ink-muted">{t.payload.body}</div>
            <div className="mt-1 num-xs text-ink-faint">{f.time(t.triggered_at)}</div>
          </button>
          <button aria-label="Fermer" onClick={() => dismiss(t.id)} className="rounded-sm p-0.5 text-ink-faint hover:text-ink">
            <X size={14} {...ICON} />
          </button>
        </div>
      ))}
    </div>
  )
}
