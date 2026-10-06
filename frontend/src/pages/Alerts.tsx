import { useMemo, useState } from 'react'
import { Bell, BellPlus, Search } from 'lucide-react'
import { useAlerts } from '../lib/hooks'
import { useAlertEditor } from '../components/AlertEditor'
import { AlertRow } from '../components/AlertRow'
import { Button, Card, EmptyState, ICON, Segmented, Skeleton, cx, inputClass } from '../components/ui'

type Filter = 'active' | 'paused' | 'all'

export function AlertsPage() {
  const { data, isLoading } = useAlerts()
  const open = useAlertEditor((s) => s.open)
  const [filter, setFilter] = useState<Filter>('active')
  const [q, setQ] = useState('')

  const list = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (data ?? []).filter(
      (a) =>
        (filter === 'all' || (filter === 'active' ? a.enabled : !a.enabled)) &&
        (!needle || a.ticker.toLowerCase().includes(needle) || a.name.toLowerCase().includes(needle) || a.note.toLowerCase().includes(needle)),
    )
  }, [data, filter, q])

  const counts = { active: data?.filter((a) => a.enabled).length ?? 0, paused: data?.filter((a) => !a.enabled).length ?? 0 }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-4 lg:p-6">
      <header className="flex items-center justify-between gap-3">
        <h1 className="text-title">Alertes</h1>
        <Button variant="primary" icon={BellPlus} onClick={() => open()}>
          Nouvelle alerte
        </Button>
      </header>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <Segmented
          label="Filtre"
          value={filter}
          onChange={setFilter}
          options={[
            { value: 'active', label: `Actives · ${counts.active}` },
            { value: 'paused', label: `En pause · ${counts.paused}` },
            { value: 'all', label: 'Toutes' },
          ]}
        />
        <div className="relative flex-1">
          <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" {...ICON} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filtrer par titre ou note" className={cx(inputClass, 'pl-9')} />
        </div>
      </div>
      <Card>
        {isLoading ? (
          <div className="space-y-3 p-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : !data?.length ? (
          <EmptyState
            icon={Bell}
            title="Aucune alerte"
            text="Crée une règle pour être prévenu quand un titre franchit un prix ou bouge fortement."
            action={
              <Button variant="primary" icon={BellPlus} onClick={() => open()}>
                Créer une alerte
              </Button>
            }
          />
        ) : list.length ? (
          <div className="divide-y divide-line">
            {list.map((a) => (
              <AlertRow key={a.id} alert={a} />
            ))}
          </div>
        ) : (
          <p className="p-6 text-center text-body text-ink-muted">Aucune alerte ne correspond.</p>
        )}
      </Card>
    </div>
  )
}
