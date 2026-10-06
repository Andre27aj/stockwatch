import { useEffect, useId, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Loader2, Plus, Search, Check } from 'lucide-react'
import { api } from '../lib/api'
import { useDebounced } from '../lib/hooks'
import type { SearchResult } from '../lib/types'
import { ICON, TickerLogo, cx } from './ui'

interface Props {
  onPick: (r: SearchResult) => void
  placeholder?: string
  /** Symboles déjà présents (affichés cochés). */
  existing?: string[]
  autoFocus?: boolean
  /** Raccourci clavier « / » pour focaliser. */
  shortcut?: boolean
  className?: string
}

export function SearchField({ onPick, placeholder = 'Rechercher une action, un ticker…', existing = [], autoFocus, shortcut, className }: Props) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listId = useId()
  const q = useDebounced(text.trim(), 250)

  const { data, isFetching, isError } = useQuery({
    queryKey: ['search', q.toLowerCase()],
    queryFn: () => api.search(q),
    enabled: q.length >= 1,
    staleTime: 3_600_000,
  })
  const results = q ? (data ?? []) : []

  useEffect(() => setActive(0), [q])

  useEffect(() => {
    if (!shortcut) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) && !t.isContentEditable) {
        e.preventDefault()
        inputRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [shortcut])

  const pick = (r: SearchResult) => {
    onPick(r)
    setText('')
    setOpen(false)
  }

  const showList = open && q.length >= 1

  return (
    <div className={cx('relative', className)}>
      <div className="relative">
        <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" {...ICON} />
        <input
          ref={inputRef}
          value={text}
          autoFocus={autoFocus}
          onChange={(e) => {
            setText(e.target.value)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault()
              setActive((a) => Math.min(a + 1, results.length - 1))
            } else if (e.key === 'ArrowUp') {
              e.preventDefault()
              setActive((a) => Math.max(a - 1, 0))
            } else if (e.key === 'Enter' && results[active]) {
              e.preventDefault()
              pick(results[active])
            } else if (e.key === 'Escape') {
              setOpen(false)
              inputRef.current?.blur()
            }
          }}
          placeholder={placeholder}
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          className="h-9 w-full rounded-md border border-line-strong bg-bg-300 pl-9 pr-9 text-body text-ink placeholder:text-ink-faint outline-none focus:border-focus"
        />
        <span className="absolute right-3 top-1/2 -translate-y-1/2">
          {isFetching ? (
            <Loader2 size={14} className="animate-spin text-ink-faint" {...ICON} />
          ) : (
            shortcut && !text && <kbd className="num-xs rounded-sm border border-line px-1 text-ink-faint">/</kbd>
          )}
        </span>
      </div>
      {showList && (
        <ul id={listId} role="listbox" className="anim-fade absolute z-40 mt-1 max-h-80 w-full overflow-auto rounded-lg bg-bg-100 py-1 shadow-pop scrollbar-thin">
          {results.map((r, i) => {
            const has = existing.includes(r.symbol)
            return (
              <li
                key={r.symbol}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setActive(i)}
                onClick={() => pick(r)}
                className={cx('flex cursor-pointer items-center gap-3 px-3 py-2', i === active && 'bg-bg-200')}
              >
                <TickerLogo symbol={r.symbol} size={28} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-body text-ink">{r.name}</div>
                  <div className="num-xs text-ink-faint">
                    {r.symbol} · {r.exchange_name}
                    {r.type && r.type !== 'EQUITY' ? ` · ${r.type}` : ''}
                  </div>
                </div>
                {has ? <Check size={15} className="text-ink-faint" {...ICON} /> : <Plus size={15} className="text-ink-muted" {...ICON} />}
              </li>
            )
          })}
          {!isFetching && results.length === 0 && (
            <li className="px-3 py-4 text-center text-body text-ink-muted">
              {isError ? 'Recherche indisponible pour le moment.' : <>Aucun titre trouvé pour « {q} ». Essaie le ticker exact (ex. MC.PA).</>}
            </li>
          )}
        </ul>
      )}
    </div>
  )
}
