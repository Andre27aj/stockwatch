import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Copy, Pencil, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import * as f from '../lib/format'
import type { Alert } from '../lib/types'
import { useAlertEditor } from './AlertEditor'
import { ChannelIcons, IconButton, Switch, TickerLogo, cx } from './ui'

const FREQ = { once: 'Une fois', cooldown: 'À chaque fois', daily: '1× par jour' }

export function AlertRow({ alert, showTicker = true }: { alert: Alert; showTicker?: boolean }) {
  const qc = useQueryClient()
  const open = useAlertEditor((s) => s.open)
  const invalidate = () => qc.invalidateQueries({ queryKey: ['alerts'] })
  const toggle = useMutation({ mutationFn: (enabled: boolean) => api.updateAlert(alert.id, { enabled }), onSuccess: invalidate })
  const dup = useMutation({ mutationFn: () => api.duplicateAlert(alert.id), onSuccess: invalidate })
  const del = useMutation({ mutationFn: () => api.deleteAlert(alert.id), onSuccess: invalidate })
  const freq = alert.frequency === 'cooldown' ? `${FREQ.cooldown} (délai ${alert.cooldown_min < 60 ? `${alert.cooldown_min} min` : `${alert.cooldown_min / 60} h`})` : FREQ[alert.frequency]

  return (
    <div className={cx('group flex items-center gap-3 px-4 py-3', !alert.enabled && 'opacity-60')}>
      {showTicker && (
        <Link to={`/stock/${encodeURIComponent(alert.ticker)}`} className="shrink-0">
          <TickerLogo symbol={alert.ticker} />
        </Link>
      )}
      <button onClick={() => open({ alert })} className="min-w-0 flex-1 text-left">
        <div className="flex flex-wrap items-baseline gap-x-2">
          {showTicker && <span className="num-sm text-ink">{alert.ticker}</span>}
          <span className="text-body text-ink">{alert.rule}</span>
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-label font-normal text-ink-faint">
          <ChannelIcons channels={alert.channels} />
          <span>{freq}</span>
          <span>· {alert.active_hours === 'market' ? 'pendant le marché' : 'tout le temps'}</span>
          {alert.last_triggered_at && <span>· déclenchée {f.relative(alert.last_triggered_at)}</span>}
        </div>
        {alert.note && <div className="mt-1 truncate text-label font-normal italic text-ink-muted">« {alert.note} »</div>}
      </button>
      <div className="flex items-center gap-0.5 lg:opacity-0 lg:group-hover:opacity-100 lg:focus-within:opacity-100">
        <IconButton icon={Pencil} label="Modifier" onClick={() => open({ alert })} />
        <IconButton icon={Copy} label="Dupliquer" onClick={() => dup.mutate()} />
        <IconButton icon={Trash2} label="Supprimer" onClick={() => del.mutate()} className="hover:text-down" />
      </div>
      <Switch checked={alert.enabled} onChange={(v) => toggle.mutate(v)} label={alert.enabled ? 'Mettre en pause' : 'Activer'} />
    </div>
  )
}
