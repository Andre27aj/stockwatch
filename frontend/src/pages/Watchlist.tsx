import { useMemo, useState, type HTMLAttributes, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { DndContext, KeyboardSensor, PointerSensor, TouchSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core'
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { ListPlus } from 'lucide-react'
import { api } from '../lib/api'
import { useAlerts, useSparklines, useWatchlist } from '../lib/hooks'
import { useLive } from '../lib/live'
import type { Quote } from '../lib/types'
import { useAlertEditor } from '../components/AlertEditor'
import { SearchField } from '../components/SearchField'
import { WatchlistRow, WatchlistRowSkeleton } from '../components/WatchlistRow'
import { DataBadge, EmptyState, Segmented } from '../components/ui'

type Sort = 'custom' | 'change' | 'name'

export function WatchlistPanel({ selected }: { selected?: string }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const openEditor = useAlertEditor((s) => s.open)
  const { data, isLoading } = useWatchlist()
  const alerts = useAlerts().data
  const quotes = useLive((s) => s.quotes)
  const connection = useLive((s) => s.connection)
  const [sort, setSort] = useState<Sort>('custom')
  const [error, setError] = useState<string | null>(null)

  const symbols = useMemo(() => data?.items.map((i) => i.symbol) ?? [], [data])
  const sparks = useSparklines(symbols).data
  const alertTickers = useMemo(() => new Set(alerts?.filter((a) => a.enabled).map((a) => a.ticker)), [alerts])
  const quoteOf = (s: string): Quote | undefined => quotes[s] ?? data?.items.find((i) => i.symbol === s)?.quote ?? undefined

  const sorted = useMemo(() => {
    if (sort === 'custom') return symbols
    const arr = [...symbols]
    if (sort === 'name') arr.sort((a, b) => (quoteOf(a)?.name || a).localeCompare(quoteOf(b)?.name || b, 'fr'))
    else arr.sort((a, b) => (quoteOf(b)?.change_pct ?? -Infinity) - (quoteOf(a)?.change_pct ?? -Infinity))
    return arr
    // Le tri par variation se recalcule à chaque tick : voulu.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbols, sort, sort === 'change' ? quotes : null])

  const add = useMutation({
    mutationFn: (symbol: string) => api.addToWatchlist(symbol),
    onSuccess: (r) => {
      setError(null)
      useLive.getState().setQuotes([r.quote])
      qc.invalidateQueries({ queryKey: ['watchlist'] })
    },
    onError: (e: Error) => setError(e.message),
  })
  const remove = useMutation({
    mutationFn: (symbol: string) => api.removeFromWatchlist(symbol),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }),
  })
  const reorder = useMutation({ mutationFn: (syms: string[]) => api.reorderWatchlist(syms) })

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )

  const onDragEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id || !data) return
    const next = arrayMove(symbols, symbols.indexOf(String(e.active.id)), symbols.indexOf(String(e.over.id)))
    qc.setQueryData(['watchlist'], { ...data, items: next.map((s) => data.items.find((i) => i.symbol === s)!) })
    reorder.mutate(next)
  }

  return (
    <div className="flex flex-col">
      <header className="sticky top-0 z-20 flex flex-col gap-3 border-b border-line bg-bg-000/95 px-4 pb-3 pt-4 backdrop-blur">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-title">{data?.name ?? 'Watchlist'}</h1>
          {connection === 'reconnecting' && <DataBadge freshness="live" connection="reconnecting" />}
        </div>
        <SearchField shortcut existing={symbols} onPick={(r) => add.mutate(r.symbol)} placeholder="Ajouter un titre…  (nom ou ticker)" />
        {error && <p className="text-label text-down">{error}</p>}
        {symbols.length > 1 && (
          <Segmented
            label="Tri"
            value={sort}
            onChange={setSort}
            options={[
              { value: 'custom', label: 'Mon ordre' },
              { value: 'change', label: 'Variation %' },
              { value: 'name', label: 'Nom' },
            ]}
          />
        )}
      </header>

      {isLoading ? (
        <div className="py-1">
          {Array.from({ length: 6 }, (_, i) => (
            <WatchlistRowSkeleton key={i} />
          ))}
        </div>
      ) : symbols.length === 0 ? (
        <EmptyState icon={ListPlus} title="Ta watchlist est vide" text="Cherche une action par son nom ou son ticker pour commencer à la suivre." />
      ) : (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
          <SortableContext items={sorted} strategy={verticalListSortingStrategy}>
            <div className="divide-y divide-line py-1">
              {sorted.map((s) => (
                <SortableRow key={s} id={s} disabled={sort !== 'custom'}>
                  {(handle) => (
                    <WatchlistRow
                      symbol={s}
                      quote={quoteOf(s)}
                      spark={sparks?.[s]}
                      hasAlert={alertTickers.has(s)}
                      selected={s === selected}
                      showHandle={sort === 'custom'}
                      dragHandle={handle}
                      onOpen={() => navigate(`/stock/${encodeURIComponent(s)}`)}
                      onNewAlert={() => openEditor({ ticker: s })}
                      onRemove={() => remove.mutate(s)}
                    />
                  )}
                </SortableRow>
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
    </div>
  )
}

function SortableRow({ id, disabled, children }: { id: string; disabled: boolean; children: (handle: HTMLAttributes<HTMLButtonElement>) => ReactNode }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id, disabled })
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition, zIndex: isDragging ? 10 : undefined, position: 'relative' }}
      className={isDragging ? 'bg-bg-200 shadow-pop' : undefined}
    >
      {children({ ...attributes, ...listeners } as HTMLAttributes<HTMLButtonElement>)}
    </div>
  )
}
