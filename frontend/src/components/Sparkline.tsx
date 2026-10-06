import { useId } from 'react'
import { cx } from './ui'

interface Props {
  points: [number, number][] | undefined
  prevClose: number | null | undefined
  /** Dernier prix temps réel, ajouté en bout de courbe. */
  last?: number | null
  closed?: boolean
  width?: number
  height?: number
  className?: string
}

/** Mini-courbe du jour ; la couleur suit la variation contre la clôture précédente. */
export function Sparkline({ points, prevClose, last, closed, width = 72, height = 28, className }: Props) {
  const gid = useId()
  const values = (points ?? []).map((p) => p[1])
  if (last != null && values.length) values.push(last)
  if (values.length < 2) return <svg width={width} height={height} className={className} aria-hidden />

  const ref = prevClose ?? values[0]
  const all = [...values, ref]
  const min = Math.min(...all)
  const max = Math.max(...all)
  const span = max - min || 1
  const pad = 2
  const x = (i: number) => (i / (values.length - 1)) * width
  const y = (v: number) => pad + (1 - (v - min) / span) * (height - pad * 2)
  const d = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')
  const up = values[values.length - 1] >= ref
  const color = closed ? 'var(--ink-faint)' : up ? 'var(--up)' : 'var(--down)'

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className={cx('overflow-visible', className)} aria-hidden>
      <defs>
        <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity={0.18} />
          <stop offset="1" stopColor={color} stopOpacity={0} />
        </linearGradient>
      </defs>
      <line x1={0} x2={width} y1={y(ref)} y2={y(ref)} stroke="var(--ink-faint)" strokeWidth={1} strokeDasharray="2 2" opacity={0.7} />
      <path d={`${d}L${width},${height}L0,${height}Z`} fill={`url(#${gid})`} />
      <path d={d} fill="none" stroke={color} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}
