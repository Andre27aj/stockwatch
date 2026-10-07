import { Fragment, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ChevronDown, Loader2, Sparkles } from 'lucide-react'
import { api } from '../lib/api'
import * as f from '../lib/format'
import type { AnalysisRecord, AnalysisStatus, ConeLevels, Quant, Signal } from '../lib/types'
import { Button, ICON, Skeleton, cx } from './ui'

const STEPS = ['technical', 'fundamental', 'news', 'contrarian', 'synthesis'] as const
const STEP_LABEL: Record<string, string> = {
  quant: 'calcul des indicateurs',
  technical: 'analyste technique',
  fundamental: 'analyste fondamental',
  news: 'analyste actualités',
  contrarian: 'contradicteur',
  synthesis: 'synthèse',
}

/** Bloc « Analyse » de la fiche action : chiffres calculés, fourchettes, modèles testés, analystes IA. */
export function AnalysisPanel({ symbol, currency }: { symbol: string; currency: string }) {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({
    queryKey: ['analysis', symbol],
    queryFn: () => api.analysis(symbol),
    staleTime: 60_000,
    refetchInterval: (q) => (['queued', 'running'].includes(q.state.data?.status?.state ?? '') ? 3000 : false),
  })
  const run = useMutation({
    mutationFn: () => api.runAnalysis(symbol),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['analysis', symbol] }),
  })

  if (isLoading)
    return (
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Skeleton className="h-40" />
        <Skeleton className="h-40" />
      </div>
    )
  if (error || !data) return <p className="text-body text-ink-muted">Analyse indisponible : {(error as Error)?.message}</p>

  const q = data.quant
  const busy = ['queued', 'running'].includes(data.status?.state ?? '') || run.isPending

  return (
    <div className="flex flex-col gap-6">
      {q.signal && <SignalCard sig={q.signal} symbol={symbol} />}
      <Indicators q={q} currency={currency} />
      {q.cone && <Cone cone={q.cone} currency={currency} />}
      {q.backtest && <Backtest bt={q.backtest} symbol={symbol} />}
      <Analysts latest={data.latest} status={data.status} busy={busy} onRun={() => run.mutate()} />
      <p className="text-label font-normal text-ink-faint">
        Analyse théorique produite automatiquement à partir de données publiques : ce n'est pas un conseil en investissement. Les chiffres sont calculés par le code ;
        les textes sont rédigés par une IA locale, qui peut se tromper.
      </p>
    </div>
  )
}

// --- Signal Achat / Neutre / Vente --------------------------------------------------------------------
const SIGNAL_UI = {
  achat: { word: 'Achat', arrow: '▲', text: 'text-up', bg: 'bg-up-soft' },
  neutre: { word: 'Neutre', arrow: '●', text: 'text-ink-muted', bg: 'bg-bg-200' },
  vente: { word: 'Vente', arrow: '▼', text: 'text-down', bg: 'bg-down-soft' },
}

function SignalCard({ sig, symbol }: { sig: Signal; symbol: string }) {
  const ui = SIGNAL_UI[sig.label]
  const b = sig.backtest
  const pos = (v: number) => `${((v + 1) / 2) * 100}%`
  const beatHold = b.strategy_return > b.buyhold_return
  const saferDd = b.strategy_max_drawdown > b.buyhold_max_drawdown
  const verdict = beatHold
    ? `Sur ${f.num(b.years, 1)} ans, suivre ce signal a rapporté plus que garder ${symbol}.`
    : saferDd
      ? `Sur ${f.num(b.years, 1)} ans, garder ${symbol} a rapporté plus que suivre ce signal ; le signal a surtout limité les chutes.`
      : `Sur ${f.num(b.years, 1)} ans, garder ${symbol} a fait mieux que suivre ce signal, en gain comme en risque.`
  const maxAbs = Math.max(Math.abs(b.strategy_return), Math.abs(b.buyhold_return), 1)

  return (
    <section className={cx('rounded-lg border border-line p-4', ui.bg)}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="overline text-ink-faint">Signal du jour</p>
          <p className={cx('mt-1 flex items-center gap-2 text-[28px] font-semibold leading-8', ui.text)}>
            <span aria-hidden className="text-[18px]">{ui.arrow}</span>
            {ui.word}
            <span className="text-body font-medium text-ink-muted">· {sig.strength}</span>
          </p>
        </div>
        <div className="w-full max-w-64 sm:w-64">
          <div className="relative h-2 rounded-full bg-gradient-to-r from-down via-bg-300 to-up opacity-80">
            <div className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-bg-100 bg-ink" style={{ left: pos(Math.max(-1, Math.min(1, sig.score))) }} />
          </div>
          <div className="mt-1 flex justify-between num-xs text-ink-faint">
            <span>Vente</span>
            <span>score {f.signed(sig.score, 2)}</span>
            <span>Achat</span>
          </div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div>
          <p className="mb-2 text-label text-ink-muted">Ce qui compose le signal</p>
          <ul className="flex flex-col gap-2">
            {sig.components.map((c) => (
              <li key={c.key}>
                <div className="flex justify-between gap-2 text-label font-normal">
                  <span className="text-ink-muted">
                    {c.label} <span className="text-ink-faint">· poids {f.num(c.weight * 100, 0)}&nbsp;%</span>
                  </span>
                  <span className={cx('num-xs', c.value > 0.05 ? 'text-up' : c.value < -0.05 ? 'text-down' : 'text-ink-muted')}>{f.signed(c.value, 2)}</span>
                </div>
                <div className="relative mt-1 h-1.5 rounded-full bg-bg-300">
                  <div className="absolute inset-y-0 left-1/2 w-px bg-line-strong" />
                  <div
                    className={cx('absolute inset-y-0 rounded-full', c.value >= 0 ? 'bg-up' : 'bg-down')}
                    style={c.value >= 0 ? { left: '50%', width: `${c.value * 50}%` } : { right: '50%', width: `${-c.value * 50}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className="mb-2 text-label text-ink-muted">Bilan sur {f.num(b.years, 1)} ans, frais compris</p>
          {[
            ['Suivre le signal', b.strategy_return, b.strategy_max_drawdown],
            ['Garder l\'action', b.buyhold_return, b.buyhold_max_drawdown],
          ].map(([label, ret, dd]) => (
            <div key={label as string} className="mb-2">
              <div className="flex justify-between gap-2 text-label font-normal">
                <span className="text-ink-muted">{label}</span>
                <span className="num-xs">
                  <span className={(ret as number) >= 0 ? 'text-up' : 'text-down'}>{f.signedPct(ret as number, 0)}</span>
                  <span className="text-ink-faint"> · pire baisse {f.signedPct(dd as number, 0)}</span>
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-bg-300">
                <div className={cx('h-full rounded-full', (ret as number) >= 0 ? 'bg-up' : 'bg-down')} style={{ width: `${(Math.abs(ret as number) / maxAbs) * 100}%` }} />
              </div>
            </div>
          ))}
          <p className="text-label font-normal text-ink-faint">
            Investi {f.num(b.time_in_market, 0)}&nbsp;% du temps · {b.trades} changements de position · après un signal achat, hausse dans le mois{' '}
            {f.num(b.buy_hit_rate, 0)}&nbsp;% du temps.
          </p>
        </div>
      </div>

      <p className="mt-3 text-body text-ink">{verdict}</p>
      <p className="mt-1 text-label font-normal text-ink-faint">
        Signal automatique calculé par des règles fixes (tendance, élan sur 3 mois, RSI), sans l'IA ni les actualités. Ce n'est pas un conseil : les performances passées ne préjugent pas
        des performances futures.
      </p>
    </section>
  )
}

// --- Indicateurs -----------------------------------------------------------------------------------
function Sub({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-3">
      <h3 className="text-heading">{children}</h3>
      {hint && <p className="text-label font-normal text-ink-faint">{hint}</p>}
    </div>
  )
}

function Tone({ v, children }: { v: number | null | undefined; children: ReactNode }) {
  const t = f.trend(v)
  return <span className={cx(t === 'up' && 'text-up', t === 'down' && 'text-down')}>{children}</span>
}

function Indicators({ q, currency }: { q: Quant; currency: string }) {
  const i = q.indicators
  if (!i.enough_data) return <p className="text-body text-ink-muted">Historique trop court pour calculer les indicateurs.</p>
  const rsiNote = i.rsi14 == null ? '' : i.rsi14 >= 70 ? 'suracheté' : i.rsi14 <= 30 ? 'survendu' : 'neutre'
  const rows: [string, ReactNode][] = [
    ['Tendance', <span className={cx('capitalize', i.trend === 'haussière' && 'text-up', i.trend === 'baissière' && 'text-down')}>{i.trend}</span>],
    ['RSI 14', <>{f.num(i.rsi14, 0)} <span className="text-ink-faint">· {rsiNote}</span></>],
    ['Écart / MM50', <Tone v={i.dist_sma50}>{f.signedPct(i.dist_sma50, 1)}</Tone>],
    ['Écart / MM200', <Tone v={i.dist_sma200}>{f.signedPct(i.dist_sma200, 1)}</Tone>],
    ['Volatilité 1 an', `${f.num(i.vol1y, 1)} %`],
    ['Volatilité 20 j', `${f.num(i.vol20, 1)} %`],
    ['Perf. 1 mois', <Tone v={i.perf_1m}>{f.signedPct(i.perf_1m, 1)}</Tone>],
    ['Perf. 3 mois', <Tone v={i.perf_3m}>{f.signedPct(i.perf_3m, 1)}</Tone>],
    ['Perf. 1 an', <Tone v={i.perf_1y}>{f.signedPct(i.perf_1y, 1)}</Tone>],
    ['Depuis le + haut 52 s.', <Tone v={i.from_high_52w}>{f.signedPct(i.from_high_52w, 1)}</Tone>],
    ['Pire baisse 1 an', <Tone v={i.max_drawdown_1y}>{f.signedPct(i.max_drawdown_1y, 1)}</Tone>],
    ['Volume / moy. 20 j', i.volume_ratio != null ? `${f.num(i.volume_ratio, 2)}×` : '—'],
  ]
  return (
    <section>
      <Sub hint={`Calculés sur ${q.data_points} séances (${currency}).`}>Indicateurs</Sub>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-2 border-b border-line pb-1.5">
            <dt className="text-label font-normal text-ink-muted">{k}</dt>
            <dd className="num-sm text-ink">{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

// --- Cône de probabilité ---------------------------------------------------------------------------
const HORIZONS: [string, string][] = [
  ['5', '1 semaine'],
  ['21', '1 mois'],
  ['63', '3 mois'],
]

function Cone({ cone, currency }: { cone: NonNullable<Quant['cone']>; currency: string }) {
  const widest = cone.horizons['63']
  const lo = widest.p05
  const hi = widest.p95
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100
  return (
    <section>
      <Sub hint="Si le titre garde sa volatilité d'un an, sans tendance. C'est une mesure du risque, pas une prévision de direction.">
        Fourchettes probables
      </Sub>
      <div className="flex flex-col gap-3">
        {HORIZONS.map(([h, label]) => {
          const c: ConeLevels = cone.horizons[h]
          return (
            <div key={h} className="grid grid-cols-[72px_1fr] items-center gap-3">
              <span className="text-label text-ink-muted">{label}</span>
              <div>
                <div className="relative h-5">
                  <div className="absolute inset-y-1.5 rounded-sm bg-bg-300" style={{ left: `${x(c.p05)}%`, width: `${x(c.p95) - x(c.p05)}%` }} />
                  <div className="absolute inset-y-1 rounded-sm bg-line-strong/60" style={{ left: `${x(c.p16)}%`, width: `${x(c.p84) - x(c.p16)}%` }} />
                  <div className="absolute inset-y-0 w-0.5 bg-ink" style={{ left: `${x(cone.price)}%` }} />
                </div>
                <div className="mt-0.5 flex justify-between num-xs text-ink-faint">
                  <span>{f.price(c.p05, currency)}</span>
                  <span className="text-ink-muted">
                    {f.price(c.p16, currency)} – {f.price(c.p84, currency)}
                  </span>
                  <span>{f.price(c.p95, currency)}</span>
                </div>
              </div>
            </div>
          )
        })}
      </div>
      <p className="mt-2 text-label font-normal text-ink-faint">
        Zone foncée : 68 % de chances · zone claire : 90 % · trait : cours actuel ({f.price(cone.price, currency)}).
      </p>
    </section>
  )
}

// --- Backtest -----------------------------------------------------------------------------------------
function Backtest({ bt, symbol }: { bt: NonNullable<Quant['backtest']>; symbol: string }) {
  const base = bt.models.always_up?.hit_rate ?? null
  return (
    <section>
      <Sub hint={`Chaque modèle prévoit la direction à ${bt.horizon_days} séances (environ 1 mois). Score mesuré sur ${f.num(bt.years, 1)} ans d'historique, sans regarder le futur.`}>
        Modèles de direction, testés sur le passé
      </Sub>
      <div className="overflow-hidden rounded-md border border-line">
        <table className="w-full text-left">
          <thead className="bg-bg-200 text-label text-ink-muted">
            <tr>
              <th className="px-3 py-2 font-medium">Modèle</th>
              <th className="px-3 py-2 font-medium">Prévoit</th>
              <th className="px-3 py-2 text-right font-medium">Réussite passée</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {Object.entries(bt.models).map(([k, m]) => {
              const beats = base != null && m.hit_rate != null && k !== 'always_up' && m.hit_rate > base
              return (
                <tr key={k} className={k === 'always_up' ? 'text-ink-muted' : undefined}>
                  <td className="px-3 py-2 text-label font-normal">{m.label}</td>
                  <td className="px-3 py-2 num-sm">
                    {m.prediction === 'hausse' ? <span className="text-up">▲ hausse</span> : m.prediction === 'baisse' ? <span className="text-down">▼ baisse</span> : '—'}
                  </td>
                  <td className="px-3 py-2 text-right num-sm">
                    {f.num(m.hit_rate, 0)}&nbsp;%{beats && <span className="ml-1 text-up" title="Fait mieux que la référence naïve">✓</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-label font-normal text-ink-faint">
        {symbol} a monté {f.num(bt.up_share, 0)}&nbsp;% du temps sur cet horizon. Un modèle n'apporte quelque chose que s'il fait mieux que la référence naïve ; autour de 50&nbsp;%, c'est du
        hasard.
      </p>
    </section>
  )
}

// --- Analystes IA -------------------------------------------------------------------------------------
function Analysts({ latest, status, busy, onRun }: { latest: AnalysisRecord | null; status: AnalysisStatus | null; busy: boolean; onRun: () => void }) {
  const [open, setOpen] = useState<string | null>(null)
  const reports = latest?.reports ?? {}
  const synthesis = reports.synthesis
  const others = STEPS.filter((s) => s !== 'synthesis' && reports[s])
  const stepIdx = status?.step ? STEPS.indexOf(status.step as (typeof STEPS)[number]) : -1
  const err = latest?.error

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-heading">Analystes IA</h3>
          <p className="text-label font-normal text-ink-faint">
            {latest
              ? `${latest.trigger === 'nightly' ? 'Analyse du soir' : 'Analyse'} du ${f.dateTime(latest.created_at)}`
              : '4 analystes (technique, fondamental, actualités, contradicteur) puis une synthèse, sur ton PC.'}
          </p>
        </div>
        <Button size="sm" variant="secondary" icon={Sparkles} loading={busy} onClick={onRun}>
          {latest ? 'Relancer' : "Lancer l'analyse"}
        </Button>
      </div>

      {busy && (
        <div className="mb-3 flex items-center gap-2 rounded-md bg-bg-200 px-3 py-2 text-label text-ink-muted">
          <Loader2 size={14} className="animate-spin" {...ICON} />
          {status?.state === 'queued'
            ? "En file d'attente…"
            : `En cours : ${STEP_LABEL[status?.step ?? 'quant'] ?? '…'}${stepIdx >= 0 ? ` (${stepIdx + 1}/${STEPS.length})` : ''} · environ 1 à 2 min`}
        </div>
      )}

      {err && (
        <p className="mb-3 rounded-md bg-accent-soft px-3 py-2 text-label text-accent-ink">
          {err}{' '}
          {err.includes('Réglages') && (
            <Link to="/settings" className="underline underline-offset-2">
              Ouvrir les réglages
            </Link>
          )}
        </p>
      )}

      {synthesis && (
        <div className="rounded-md border border-line bg-bg-000/40 p-4">
          <Markdown text={synthesis.text} />
          <p className="mt-2 num-xs text-ink-faint">
            {synthesis.model} · {f.num(synthesis.seconds, 0)} s
          </p>
        </div>
      )}

      {others.length > 0 && (
        <div className="mt-3 divide-y divide-line rounded-md border border-line">
          {others.map((k) => {
            const r = reports[k]
            const isOpen = open === k
            return (
              <div key={k}>
                <button onClick={() => setOpen(isOpen ? null : k)} aria-expanded={isOpen} className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left hover:bg-bg-200">
                  <span className="text-body font-medium text-ink">{r.label}</span>
                  <span className="flex items-center gap-2 num-xs text-ink-faint">
                    {r.model} · {f.num(r.seconds, 0)} s
                    <ChevronDown size={15} className={cx('transition-transform duration-150', isOpen && 'rotate-180')} {...ICON} />
                  </span>
                </button>
                {isOpen && (
                  <div className="px-3 pb-3">
                    <Markdown text={r.text} />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {!latest && !busy && <p className="text-body text-ink-muted">Aucune analyse IA pour ce titre. Lance-la, ou attends l'analyse automatique du soir.</p>}
    </section>
  )
}

/** Rendu minimal : titres en gras sur leur propre ligne, puces, **gras** en ligne. */
function Markdown({ text }: { text: string }) {
  const inline = (s: string) =>
    s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith('**') && part.endsWith('**') ? (
        <strong key={i} className="font-semibold text-ink">
          {part.slice(2, -2)}
        </strong>
      ) : (
        <Fragment key={i}>{part}</Fragment>
      ),
    )
  const blocks: ReactNode[] = []
  let list: string[] = []
  const flush = () => {
    if (list.length)
      blocks.push(
        <ul key={blocks.length} className="ml-4 list-disc space-y-1 marker:text-ink-faint">
          {list.map((l, i) => (
            <li key={i}>{inline(l)}</li>
          ))}
        </ul>,
      )
    list = []
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (!line) continue
    const bullet = line.match(/^([-*•]|\d+[.)])\s+(.*)$/)
    if (bullet) {
      list.push(bullet[2])
      continue
    }
    flush()
    const heading = line.match(/^(#{1,4}\s+(.+)|\*\*([^*]+)\*\*\s*:?)$/)
    if (heading) blocks.push(<h4 key={blocks.length} className="mt-2 text-body font-semibold text-ink first:mt-0">{heading[2] ?? heading[3]}</h4>)
    else blocks.push(<p key={blocks.length}>{inline(line)}</p>)
  }
  flush()
  return <div className="flex flex-col gap-1.5 text-body text-ink-muted">{blocks}</div>
}
