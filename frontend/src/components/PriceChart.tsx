import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  TickMarkType,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesType,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import { BellPlus } from 'lucide-react'
import * as f from '../lib/format'
import { cssVar } from '../lib/theme'
import type { Alert, Bar, History, Quote } from '../lib/types'
import { ICON, Skeleton, cx } from './ui'

export type ChartType = 'area' | 'line' | 'candles'

interface Props {
  history: History | undefined
  quote: Quote | undefined
  alerts: Alert[]
  chartType: ChartType
  loading?: boolean
  error?: string | null
  /** Horodatage (s) à mettre en évidence : notification ouverte depuis l'historique. */
  markerTime?: number | null
  onCreateAlertAt?: (price: number) => void
  onMoveAlert?: (alert: Alert, price: number) => void
  height?: number
}

const GRAB_PX = 6 // zone de prise de 12 px autour d'une ligne de seuil
const DAY = 86400

function useThemeVersion(): number {
  const [v, setV] = useState(0)
  useEffect(() => {
    const bump = () => setV((x) => x + 1)
    const mo = new MutationObserver(bump)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    const mq = matchMedia('(prefers-color-scheme: light)')
    mq.addEventListener('change', bump)
    return () => {
      mo.disconnect()
      mq.removeEventListener('change', bump)
    }
  }, [])
  return v
}

function palette() {
  return {
    bg: cssVar('--bg-100'),
    line: cssVar('--line'),
    ink: cssVar('--ink'),
    muted: cssVar('--ink-muted'),
    faint: cssVar('--ink-faint'),
    up: cssVar('--up'),
    down: cssVar('--down'),
    upSoft: cssVar('--up-soft'),
    downSoft: cssVar('--down-soft'),
    accent: cssVar('--accent'),
    accentInk: cssVar('--accent-ink'),
    onAccent: cssVar('--on-accent'),
    bg300: cssVar('--bg-300'),
  }
}

const tickFmt = {
  year: new Intl.DateTimeFormat('fr-FR', { year: 'numeric' }),
  month: new Intl.DateTimeFormat('fr-FR', { month: 'short' }),
  day: new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' }),
  time: new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit' }),
}

export function PriceChart({ history, quote, alerts, chartType, loading, error, markerTime, onCreateAlertAt, onMoveAlert, height = 360 }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const seriesRef = useRef<ISeriesApi<SeriesType> | null>(null)
  const volRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const prevLineRef = useRef<IPriceLine | null>(null)
  const alertLinesRef = useRef(new Map<number, { line: IPriceLine; alert: Alert }>())
  const lastBarRef = useRef<Bar | null>(null)
  const dragRef = useRef<{ id: number; price: number; moved: boolean } | null>(null)
  const suppressClickRef = useRef(false)
  const themeV = useThemeVersion()

  const [hover, setHover] = useState<{ time: number; value: number } | null>(null)
  const [pending, setPending] = useState<{ price: number; y: number } | null>(null)

  const period = history?.period ?? '1D'
  const intraday = (history?.interval_s ?? DAY) < DAY
  const prevClose = period === '1D' ? (quote?.prev_close ?? history?.prev_close ?? null) : null
  const firstClose = history?.bars[0]?.close ?? null
  const reference = period === '1D' ? (prevClose ?? firstClose) : firstClose
  const lastValue = quote?.price ?? history?.bars.at(-1)?.close ?? null
  const isUp = reference != null && lastValue != null ? lastValue >= reference : true
  const frozen = period === '1D' && quote?.market.status !== undefined && quote.market.status !== 'open'
  const currency = quote?.currency

  // --- création du graphique ---------------------------------------------------------------
  useEffect(() => {
    const el = wrapRef.current!
    const chart = createChart(el, {
      autoSize: true,
      crosshair: { mode: CrosshairMode.Magnet },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.1, bottom: 0.22 } },
      timeScale: { borderVisible: false, rightOffset: 2, fixLeftEdge: true, fixRightEdge: true, lockVisibleTimeRangeOnResize: true },
      localization: {
        locale: 'fr-FR',
        priceFormatter: (p: number) => f.num(p),
        timeFormatter: (t: Time) => {
          const ts = (t as number) * 1000
          return new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(ts)
        },
      },
      handleScale: { axisPressedMouseMove: { time: true, price: false } },
    })
    chartRef.current = chart
    const vol = chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
    volRef.current = vol

    chart.subscribeCrosshairMove((param) => {
      const s = seriesRef.current
      if (!param.time || !s) return setHover(null)
      const d = param.seriesData.get(s) as { value?: number; close?: number } | undefined
      const v = d?.value ?? d?.close
      setHover(v != null ? { time: param.time as number, value: v } : null)
    })
    chart.subscribeClick((param) => {
      if (suppressClickRef.current) {
        suppressClickRef.current = false
        return
      }
      const s = seriesRef.current
      if (!param.point || !s) return setPending(null)
      const p = s.coordinateToPrice(param.point.y)
      setPending((cur) => (cur || p == null ? null : { price: p, y: param.point!.y }))
    })
    return () => {
      chart.remove()
      chartRef.current = null
      seriesRef.current = null
      alertLinesRef.current.clear()
      prevLineRef.current = null
      markersRef.current = null
    }
  }, [])

  // --- thème -------------------------------------------------------------------------------------
  useEffect(() => {
    const c = palette()
    chartRef.current?.applyOptions({
      layout: { background: { type: ColorType.Solid, color: c.bg }, textColor: c.faint, fontFamily: 'Geist Mono, ui-monospace, monospace', fontSize: 11, attributionLogo: false },
      grid: { vertLines: { color: 'transparent' }, horzLines: { color: c.line } },
      crosshair: {
        vertLine: { color: c.faint, labelBackgroundColor: c.bg300, style: LineStyle.Dashed, width: 1 },
        horzLine: { color: c.faint, labelBackgroundColor: c.bg300, style: LineStyle.Dashed, width: 1 },
      },
    })
    volRef.current?.applyOptions({ color: c.bg300 })
  }, [themeV])

  // Format des graduations selon la période.
  useEffect(() => {
    chartRef.current?.applyOptions({
      timeScale: {
        timeVisible: intraday,
        secondsVisible: false,
        tickMarkFormatter: (t: Time, type: TickMarkType) => {
          const ms = (t as number) * 1000
          if (type === TickMarkType.Year) return tickFmt.year.format(ms)
          if (type === TickMarkType.Month) return tickFmt.month.format(ms)
          if (type === TickMarkType.DayOfMonth) return tickFmt.day.format(ms)
          return tickFmt.time.format(ms)
        },
      },
    })
  }, [intraday])

  // --- série principale (recréée si le type change) ---------------------------------------------
  useEffect(() => {
    const chart = chartRef.current!
    const opts = { lastValueVisible: true, priceLineVisible: true, priceLineStyle: LineStyle.Dotted, priceLineWidth: 1 as const }
    const s: ISeriesApi<SeriesType> =
      chartType === 'candles'
        ? chart.addSeries(CandlestickSeries, opts)
        : chartType === 'line'
          ? chart.addSeries(LineSeries, { ...opts, lineWidth: 2 })
          : chart.addSeries(AreaSeries, { ...opts, lineWidth: 2 })
    seriesRef.current = s
    markersRef.current = createSeriesMarkers(s, [])
    return () => {
      alertLinesRef.current.clear()
      prevLineRef.current = null
      // En quittant la page, le graphique entier a déjà été détruit (effet de création, nettoyé en premier) :
      // retirer la série d'un graphique détruit lève une erreur qui effaçait toute l'app.
      if (chartRef.current === chart) {
        try {
          markersRef.current?.detach()
          chart.removeSeries(s)
        } catch {
          /* graphique déjà libéré */
        }
      }
      markersRef.current = null
      seriesRef.current = null
    }
  }, [chartType])

  // Couleurs de tendance.
  useEffect(() => {
    const s = seriesRef.current
    if (!s) return
    const c = palette()
    const col = frozen ? c.faint : isUp ? c.up : c.down
    const soft = frozen ? 'transparent' : isUp ? c.upSoft : c.downSoft
    if (chartType === 'candles') {
      s.applyOptions({ upColor: c.up, downColor: c.down, borderUpColor: c.up, borderDownColor: c.down, wickUpColor: c.up, wickDownColor: c.down, priceLineColor: col })
    } else if (chartType === 'line') {
      s.applyOptions({ color: col, lineWidth: 2, priceLineColor: col })
    } else {
      s.applyOptions({ lineColor: col, topColor: soft, bottomColor: 'transparent', lineWidth: 2, priceLineColor: col })
    }
  }, [chartType, isUp, frozen, themeV])

  // --- données ---------------------------------------------------------------------------------
  useEffect(() => {
    const s = seriesRef.current
    const vol = volRef.current
    if (!s || !vol) return
    const bars = history?.bars ?? []
    lastBarRef.current = bars.at(-1) ? { ...bars.at(-1)! } : null
    if (chartType === 'candles') {
      s.setData(bars.map((b) => ({ time: b.time as UTCTimestamp, open: b.open, high: b.high, low: b.low, close: b.close })))
    } else {
      s.setData(bars.map((b) => ({ time: b.time as UTCTimestamp, value: b.close })))
    }
    vol.setData(bars.map((b) => ({ time: b.time as UTCTimestamp, value: b.volume })))
    chartRef.current?.timeScale().fitContent()
    setPending(null)
  }, [history, chartType])

  // Clôture précédente (pointillé).
  useEffect(() => {
    const s = seriesRef.current
    if (!s) return
    if (prevLineRef.current) {
      s.removePriceLine(prevLineRef.current)
      prevLineRef.current = null
    }
    if (prevClose != null && history?.bars.length) {
      prevLineRef.current = s.createPriceLine({
        price: prevClose,
        color: palette().faint,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: 'Clôture préc.',
      })
    }
  }, [prevClose, history, chartType, themeV])

  // --- temps réel ------------------------------------------------------------------------------
  useEffect(() => {
    const s = seriesRef.current
    const last = lastBarRef.current
    if (!s || !last || !history || quote?.price == null || quote.ts == null) return
    if (quote.symbol !== history.symbol) return
    let bar: Bar
    if (intraday) {
      const bucket = Math.floor(quote.ts / history.interval_s) * history.interval_s
      if (bucket < last.time) return
      bar = bucket === last.time
        ? { ...last, close: quote.price, high: Math.max(last.high, quote.price), low: Math.min(last.low, quote.price) }
        : { time: bucket, open: quote.price, high: quote.price, low: quote.price, close: quote.price, volume: 0 }
    } else {
      bar = { ...last, close: quote.price, high: Math.max(last.high, quote.price), low: Math.min(last.low, quote.price) }
    }
    lastBarRef.current = bar
    try {
      if (chartType === 'candles') s.update({ time: bar.time as UTCTimestamp, open: bar.open, high: bar.high, low: bar.low, close: bar.close })
      else s.update({ time: bar.time as UTCTimestamp, value: bar.close })
    } catch {
      /* point plus ancien que le dernier : ignoré */
    }
  }, [quote?.price, quote?.ts, quote?.symbol, history, intraday, chartType])

  // --- seuils d'alerte -------------------------------------------------------------------------
  const priceAlerts = useMemo(() => alerts.filter((a) => a.enabled && a.type === 'price' && a.params.price != null), [alerts])

  useEffect(() => {
    const s = seriesRef.current
    if (!s) return
    const c = palette()
    const lines = alertLinesRef.current
    const keep = new Set(priceAlerts.map((a) => a.id))
    for (const [id, { line }] of lines) {
      if (!keep.has(id)) {
        s.removePriceLine(line)
        lines.delete(id)
      }
    }
    for (const a of priceAlerts) {
      if (dragRef.current?.id === a.id) continue
      const opts = {
        price: a.params.price!,
        color: c.accentInk,
        lineWidth: 1 as const,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        axisLabelColor: c.accent,
        axisLabelTextColor: c.onAccent,
        title: a.params.direction === 'above' ? '≥' : '≤',
      }
      const cur = lines.get(a.id)
      if (cur) {
        cur.line.applyOptions(opts)
        cur.alert = a
      } else lines.set(a.id, { line: s.createPriceLine(opts), alert: a })
    }
  }, [priceAlerts, chartType, themeV, history])

  // Glisser-déposer des lignes de seuil.
  useEffect(() => {
    const el = wrapRef.current!
    const near = (y: number) => {
      const s = seriesRef.current
      if (!s) return null
      for (const [id, { alert }] of alertLinesRef.current) {
        const yy = s.priceToCoordinate(alert.params.price!)
        if (yy != null && Math.abs(yy - y) <= GRAB_PX) return id
      }
      return null
    }
    const localY = (e: PointerEvent) => e.clientY - el.getBoundingClientRect().top
    const down = (e: PointerEvent) => {
      if (!onMoveAlert) return
      const id = near(localY(e))
      if (id == null) return
      e.preventDefault()
      e.stopPropagation()
      dragRef.current = { id, price: alertLinesRef.current.get(id)!.alert.params.price!, moved: false }
      chartRef.current?.applyOptions({ handleScroll: false, handleScale: false })
      el.setPointerCapture(e.pointerId)
    }
    const move = (e: PointerEvent) => {
      const drag = dragRef.current
      const y = localY(e)
      if (!drag) {
        if (onMoveAlert) el.style.cursor = near(y) != null ? 'ns-resize' : ''
        return
      }
      const p = seriesRef.current?.coordinateToPrice(y)
      if (p == null) return
      drag.price = p
      drag.moved = true
      alertLinesRef.current.get(drag.id)?.line.applyOptions({ price: p })
      e.stopPropagation()
    }
    const up = (e: PointerEvent) => {
      const drag = dragRef.current
      if (!drag) return
      dragRef.current = null
      el.releasePointerCapture(e.pointerId)
      chartRef.current?.applyOptions({ handleScroll: true, handleScale: true })
      suppressClickRef.current = true
      setTimeout(() => (suppressClickRef.current = false), 300)
      const entry = alertLinesRef.current.get(drag.id)
      if (drag.moved && entry) onMoveAlert?.(entry.alert, Number(drag.price.toFixed(f.decimalsFor(drag.price))))
    }
    el.addEventListener('pointerdown', down, true)
    el.addEventListener('pointermove', move, true)
    el.addEventListener('pointerup', up, true)
    el.addEventListener('pointercancel', up, true)
    return () => {
      el.removeEventListener('pointerdown', down, true)
      el.removeEventListener('pointermove', move, true)
      el.removeEventListener('pointerup', up, true)
      el.removeEventListener('pointercancel', up, true)
    }
  }, [onMoveAlert])

  // --- repère d'une notification ------------------------------------------------------------------
  useEffect(() => {
    const m = markersRef.current
    const bars = history?.bars
    if (!m) return
    if (!markerTime || !bars?.length) return m.setMarkers([])
    // Barre la plus proche du déclenchement.
    let best = bars[0]
    for (const b of bars) if (Math.abs(b.time - markerTime) < Math.abs(best.time - markerTime)) best = b
    m.setMarkers([{ time: best.time as UTCTimestamp, position: 'aboveBar', shape: 'arrowDown', color: palette().accent, text: f.time(markerTime) }])
    const idx = bars.indexOf(best)
    chartRef.current?.timeScale().setVisibleLogicalRange({ from: Math.max(0, idx - 60), to: Math.min(bars.length - 1, idx + 60) })
  }, [markerTime, history, chartType, themeV])

  // --- légende ------------------------------------------------------------------------------------
  const legend = hover ?? (lastValue != null ? { time: quote?.ts ?? history?.bars.at(-1)?.time ?? 0, value: lastValue } : null)
  const legendChange = legend && firstClose ? (legend.value / firstClose - 1) * 100 : null
  const pendingTop = pending ? Math.min(Math.max(pending.y - 16, 4), height - 40) : 0

  return (
    <div className="relative" style={{ height }}>
      <div ref={wrapRef} className="absolute inset-0" />
      {legend && history?.bars.length ? (
        <div className="pointer-events-none absolute left-0 top-0 z-10 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-1">
          <span className="num-xs text-ink-faint">{intraday ? f.dateTime(legend.time) : f.date(legend.time, true)}</span>
          <span className="num-sm text-ink">{f.price(legend.value, currency)}</span>
          <span className={cx('num-xs', f.trend(legendChange) === 'up' ? 'text-up' : f.trend(legendChange) === 'down' ? 'text-down' : 'text-ink-muted')}>
            {f.signedPct(legendChange)} <span className="text-ink-faint">sur la période</span>
          </span>
        </div>
      ) : null}
      {pending && onCreateAlertAt && (
        <button
          className="anim-fade absolute left-2 z-20 inline-flex h-8 items-center gap-1.5 rounded-md bg-accent px-3 text-label text-on-accent shadow-pop"
          style={{ top: pendingTop }}
          onClick={() => {
            onCreateAlertAt(Number(pending.price.toFixed(f.decimalsFor(pending.price))))
            setPending(null)
          }}
        >
          <BellPlus size={15} {...ICON} /> Créer une alerte à {f.price(pending.price, currency)}
        </button>
      )}
      {(loading || error || (history && !history.bars.length)) && (
        <div className="absolute inset-0 z-10 flex items-center justify-center bg-bg-100">
          {loading ? (
            <Skeleton className="h-full w-full rounded-md" />
          ) : (
            <p className="text-body text-ink-muted">{error ?? 'Pas de données pour cette période.'}</p>
          )}
        </div>
      )}
    </div>
  )
}
