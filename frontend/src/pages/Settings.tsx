import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, HardDriveDownload, KeyRound, LogOut, RefreshCw, Send, ShieldOff, Upload } from 'lucide-react'
import { api, downloadFile, setToken } from '../lib/api'
import * as f from '../lib/format'
import { useConfig, useSettings } from '../lib/hooks'
import { applyTheme } from '../lib/theme'
import type { Channel, Settings } from '../lib/types'
import { PushSetup } from '../components/PushSetup'
import { Button, Card, CHANNELS, ChannelChip, Field, ICON, Segmented, Skeleton, Switch, cx, inputClass } from '../components/ui'

type Patch = Record<string, unknown>

const TIMEZONES = ['Europe/Paris', 'Europe/Lisbon', 'Europe/London', 'Europe/Berlin', 'America/New_York', 'America/Montreal', 'Asia/Tokyo']

export function SettingsPage() {
  const qc = useQueryClient()
  const { data: s } = useSettings()
  const config = useConfig().data
  const save = useMutation({
    mutationFn: (patch: Patch) => api.updateSettings(patch),
    onSuccess: (data) => qc.setQueryData(['settings'], data),
  })
  const set = (patch: Patch) => {
    qc.setQueryData(['settings'], (old: Settings | undefined) => (old ? deepMerge(old, patch) : old))
    save.mutate(patch)
  }

  if (!s)
    return (
      <div className="mx-auto max-w-3xl space-y-4 p-4 lg:p-6">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-64 rounded-lg" />
      </div>
    )

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5 p-4 lg:p-6">
      <h1 className="text-title">Réglages</h1>

      <Section title="Notifications" description="Où recevoir tes alertes, même quand l'app est fermée.">
        <Row title="Push navigateur" description="Notification système sur ce téléphone ou cet ordinateur." action={<Switch label="Push" checked={s.push.enabled} onChange={(v) => set({ push: { enabled: v } })} />}>
          {s.push.enabled && (
            <div className="flex flex-wrap items-center gap-3">
              <PushSetup />
              <TestButton channel="push" />
            </div>
          )}
        </Row>
        <Row
          title="ntfy"
          description={
            <>
              Application{' '}
              <a href="https://ntfy.sh" target="_blank" rel="noreferrer" className="underline underline-offset-2">
                ntfy
              </a>{' '}
              sur ton téléphone : abonne-toi au même topic.
            </>
          }
          action={<Switch label="ntfy" checked={s.ntfy.enabled} onChange={(v) => set({ ntfy: { enabled: v } })} />}
        >
          {s.ntfy.enabled && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Topic" hint="Choisis un nom difficile à deviner.">
                <TextSetting value={s.ntfy.topic} placeholder="stockwatch-a8f3k2" onSave={(v) => set({ ntfy: { topic: v } })} />
              </Field>
              <Field label="Serveur">
                <TextSetting value={s.ntfy.server} onSave={(v) => set({ ntfy: { server: v || 'https://ntfy.sh' } })} />
              </Field>
              <Field label="Jeton d'accès (facultatif)">
                <TextSetting value={s.ntfy.token} type="password" placeholder="tk_…" onSave={(v) => set({ ntfy: { token: v } })} />
              </Field>
              <div className="flex items-end">
                <TestButton channel="ntfy" disabled={!s.ntfy.topic} />
              </div>
            </div>
          )}
        </Row>
        <Row title="Discord" description="Message dans un salon via un webhook (Paramètres du salon › Intégrations)." action={<Switch label="Discord" checked={s.discord.enabled} onChange={(v) => set({ discord: { enabled: v } })} />}>
          {s.discord.enabled && (
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
              <Field label="URL du webhook">
                <TextSetting value={s.discord.webhook_url} type="password" placeholder="https://discord.com/api/webhooks/…" onSave={(v) => set({ discord: { webhook_url: v } })} />
              </Field>
              <TestButton channel="discord" disabled={!s.discord.webhook_url} />
            </div>
          )}
        </Row>
        <Row title="Canaux par défaut" description="Pré-sélectionnés quand tu crées une alerte.">
          <div className="flex flex-wrap gap-1.5">
            {CHANNELS.map((c) => (
              <ChannelChip
                key={c.id}
                channel={c.id}
                active={s.default_channels.includes(c.id)}
                onClick={() => {
                  const next = s.default_channels.includes(c.id) ? s.default_channels.filter((x) => x !== c.id) : [...s.default_channels, c.id]
                  set({ default_channels: next })
                }}
              />
            ))}
          </div>
        </Row>
        <Row title="Ne pas déranger" description="Pendant cette plage, les alertes sont enregistrées mais rien n'est envoyé." action={<Switch label="Ne pas déranger" checked={s.dnd.enabled} onChange={(v) => set({ dnd: { enabled: v } })} />}>
          {s.dnd.enabled && (
            <div className="flex items-center gap-2 text-body text-ink-muted">
              de
              <input type="time" value={s.dnd.start} onChange={(e) => set({ dnd: { start: e.target.value } })} className={cx(inputClass, 'w-28 num-sm')} />
              à
              <input type="time" value={s.dnd.end} onChange={(e) => set({ dnd: { end: e.target.value } })} className={cx(inputClass, 'w-28 num-sm')} />
            </div>
          )}
        </Row>
      </Section>

      <Section title="Récap de clôture" description="Un résumé de ta watchlist et de ton portefeuille en fin de journée, sur tes canaux par défaut.">
        <RecapRows s={s} set={set} />
      </Section>

      <Section title="Actions à surveiller" description="Chaque matin de semaine, 5 titres hors de ta watchlist, repérés par des règles puis choisis par l'IA.">
        <Row
          title="Sélection quotidienne"
          description="Analyse les listes Yahoo (actions US) et les grandes valeurs européennes, du lundi au vendredi."
          action={<Switch label="Actions à surveiller" checked={s.picks.enabled} onChange={(v) => set({ picks: { enabled: v } })} />}
        >
          {s.picks.enabled && (
            <div className="flex flex-wrap items-center gap-3">
              <input type="time" value={s.picks.time} onChange={(e) => set({ picks: { time: e.target.value } })} className={cx(inputClass, 'w-28 num-sm')} />
              <label className="flex items-center gap-2 text-body text-ink-muted">
                <Switch label="Notification" checked={s.picks.notify} onChange={(v) => set({ picks: { notify: v } })} /> Me notifier de la sélection
              </label>
            </div>
          )}
        </Row>
      </Section>

      <Section title="Surveillance" description="Être prévenu si StockWatch tombe ou si les prix n'arrivent plus.">
        <MonitoringRows s={s} set={set} />
      </Section>

      <Section title="Sauvegardes">
        <BackupRows />
      </Section>

      <Section title="Sécurité">
        <SecurityRows />
      </Section>

      <Section title="IA locale (Ollama)" description="Analyses rédigées par une IA qui tourne sur la machine du serveur : rien ne sort de chez toi.">
        <AiSettingsRows s={s} set={set} />
      </Section>

      <Section title="Préférences">
        <Row title="Thème">
          <Segmented
            label="Thème"
            value={s.theme}
            onChange={(t) => {
              applyTheme(t)
              set({ theme: t })
            }}
            options={[
              { value: 'dark', label: 'Sombre' },
              { value: 'light', label: 'Clair' },
              { value: 'system', label: 'Système' },
            ]}
          />
        </Row>
        <Row title="Fuseau horaire" description="Utilisé pour le « ne pas déranger ». Les heures affichées suivent ton appareil.">
          <select value={s.timezone} onChange={(e) => set({ timezone: e.target.value })} className={cx(inputClass, 'w-auto')}>
            {[...new Set([s.timezone, ...TIMEZONES])].map((tz) => (
              <option key={tz}>{tz}</option>
            ))}
          </select>
        </Row>
        <Row title="Devise et langue" description="Les prix sont affichés dans la devise de cotation ; l'interface est en français. Conversion et anglais/portugais arrivent plus tard." />
      </Section>

      <Section title="Données">
        <DataRow />
      </Section>

      <Section title="Compte">
        {config?.auth_required ? (
          <Row
            title="Session"
            description="Instance personnelle protégée par mot de passe."
            action={
              <Button
                variant="secondary"
                icon={LogOut}
                onClick={() => {
                  setToken(null)
                  location.reload()
                }}
              >
                Se déconnecter
              </Button>
            }
          />
        ) : (
          <Row title="Session" description="Pas de mot de passe configuré (SW_PASSWORD) : n'expose pas ce serveur sur Internet tel quel." />
        )}
      </Section>

      <p className="pb-4 text-label font-normal text-ink-faint">
        StockWatch est un outil d'information, pas de conseil en investissement. Données : {config?.provider === 'demo' ? 'marché simulé (mode démo)' : 'Yahoo Finance'}, sans garantie
        d'exactitude ni de délai.
      </p>
    </div>
  )
}

function deepMerge<T>(base: T, patch: Patch): T {
  const out = { ...(base as Record<string, unknown>) }
  for (const [k, v] of Object.entries(patch)) {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) ? deepMerge(out[k], v as Patch) : v
  }
  return out as T
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div>
        <h2 className="text-heading">{title}</h2>
        {description && <p className="text-body text-ink-muted">{description}</p>}
      </div>
      <Card className="divide-y divide-line">{children}</Card>
    </section>
  )
}

function Row({ title, description, action, children }: { title: string; description?: ReactNode; action?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 p-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-body font-medium text-ink">{title}</div>
          {description && <div className="text-label font-normal text-ink-muted">{description}</div>}
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
      {children}
    </div>
  )
}

/** Champ texte enregistré à la sortie du champ (ou Entrée). */
function TextSetting({ value, onSave, type = 'text', placeholder }: { value: string; onSave: (v: string) => void; type?: string; placeholder?: string }) {
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  const commit = () => v.trim() !== value && onSave(v.trim())
  return (
    <input
      type={type}
      value={v}
      placeholder={placeholder}
      onChange={(e) => setV(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
      autoComplete="off"
      className={inputClass}
    />
  )
}

function TestButton({ channel, disabled }: { channel: Channel; disabled?: boolean }) {
  const [status, setStatus] = useState<{ ok: boolean; msg: string } | null>(null)
  const test = useMutation({
    mutationFn: () => api.testChannel(channel),
    onSuccess: () => setStatus({ ok: true, msg: 'Envoyée.' }),
    onError: (e: Error) => setStatus({ ok: false, msg: e.message }),
  })
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="md" variant="secondary" icon={Send} loading={test.isPending} disabled={disabled} onClick={() => (setStatus(null), test.mutate())}>
        Envoyer une notif de test
      </Button>
      {status && <span className={cx('text-label', status.ok ? 'text-up' : 'text-down')}>{status.msg}</span>}
    </div>
  )
}

function DataRow() {
  const qc = useQueryClient()
  const fileRef = useRef<HTMLInputElement>(null)
  const [msg, setMsg] = useState<string | null>(null)
  return (
    <Row title="Export / import" description="Watchlist et alertes au format JSON.">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          icon={Download}
          onClick={async () => {
            const data = await api.exportData()
            const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
            const a = document.createElement('a')
            a.href = url
            a.download = `stockwatch-${new Date().toISOString().slice(0, 10)}.json`
            a.click()
            URL.revokeObjectURL(url)
          }}
        >
          Exporter
        </Button>
        <Button icon={Upload} onClick={() => fileRef.current?.click()}>
          Importer
        </Button>
        <input
          ref={fileRef}
          type="file"
          accept="application/json,.json"
          hidden
          onChange={async (e) => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (!file) return
            try {
              const r = await api.importData(JSON.parse(await file.text()))
              setMsg(`Importé : ${r.watchlist} titre(s), ${r.alerts} alerte(s).`)
              qc.invalidateQueries()
            } catch (err) {
              setMsg(`Import impossible : ${(err as Error).message}`)
            }
          }}
        />
        {msg && <span className="text-label text-ink-muted">{msg}</span>}
      </div>
      <p className="flex items-center gap-1 text-label font-normal text-ink-faint">
        <Upload size={12} {...ICON} /> L'import ajoute aux données existantes.
      </p>
    </Row>
  )
}

const ANALYSTS: [keyof Settings['ai']['models'], string][] = [
  ['technical', 'Analyste technique'],
  ['fundamental', 'Analyste fondamental'],
  ['news', 'Analyste actualités'],
  ['contrarian', 'Contradicteur'],
  ['synthesis', 'Synthèse'],
]

function AiSettingsRows({ s, set }: { s: Settings; set: (p: Patch) => void }) {
  const ai = s.ai
  const models = useQuery({ queryKey: ['ai-models', ai.url], queryFn: () => api.aiModels(ai.url), enabled: ai.enabled, staleTime: 30_000 })
  const list = models.data?.models ?? []
  const ModelSelect = ({ value, onChange, allowDefault }: { value: string; onChange: (v: string) => void; allowDefault?: boolean }) =>
    list.length ? (
      <select value={value} onChange={(e) => onChange(e.target.value)} className={cx(inputClass, 'w-auto min-w-48')}>
        {allowDefault && <option value="">Modèle par défaut</option>}
        {!allowDefault && !list.includes(value) && <option value={value}>{value} (absent)</option>}
        {list.map((m) => (
          <option key={m}>{m}</option>
        ))}
      </select>
    ) : (
      <TextSetting value={value} placeholder={allowDefault ? 'Modèle par défaut' : 'qwen2.5:7b'} onSave={onChange} />
    )

  return (
    <>
      <Row
        title="Analyses par IA"
        description="4 analystes (technique, fondamental, actualités, contradicteur) puis une synthèse. Les chiffres restent calculés par le code."
        action={<Switch label="IA locale" checked={ai.enabled} onChange={(v) => set({ ai: { enabled: v } })} />}
      />
      {ai.enabled && (
        <>
          <Row title="Connexion à Ollama" description="Adresse d'Ollama vue depuis le serveur StockWatch (le même PC en général).">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="flex-1">
                <TextSetting value={ai.url} onSave={(v) => set({ ai: { url: v || 'http://127.0.0.1:11434' } })} />
              </div>
              <Button icon={RefreshCw} loading={models.isFetching} onClick={() => models.refetch()}>
                Tester
              </Button>
            </div>
            {models.data &&
              (models.data.ok ? (
                <p className="text-label text-up">Connecté · {list.length} modèle(s) installé(s).</p>
              ) : (
                <p className="text-label text-down">
                  {models.data.error} Sur le PC, installe Ollama puis télécharge un modèle : <code className="num-xs">ollama pull qwen2.5:7b</code>
                </p>
              ))}
          </Row>
          <Row title="Modèle par défaut" description="Utilisé par tous les analystes, sauf réglage ci-dessous.">
            <ModelSelect value={ai.model} onChange={(v) => set({ ai: { model: v } })} />
          </Row>
          <Row title="Modèle par analyste" description="Facultatif : pour donner un modèle différent à un rôle.">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {ANALYSTS.map(([k, label]) => (
                <Field key={k} label={label}>
                  <ModelSelect allowDefault value={ai.models[k] ?? ''} onChange={(v) => set({ ai: { models: { [k]: v } } })} />
                </Field>
              ))}
            </div>
          </Row>
          <Row
            title="Analyse automatique du soir"
            description="Du lundi au vendredi, analyse toute la watchlist à l'heure choisie (après la clôture de New York à 22 h)."
            action={<Switch label="Analyse du soir" checked={ai.nightly} onChange={(v) => set({ ai: { nightly: v } })} />}
          >
            {ai.nightly && (
              <input type="time" value={ai.nightly_time} onChange={(e) => set({ ai: { nightly_time: e.target.value } })} className={cx(inputClass, 'w-28 num-sm')} />
            )}
          </Row>
        </>
      )}
    </>
  )
}

function RecapRows({ s, set }: { s: Settings; set: (p: Patch) => void }) {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const test = useMutation({
    mutationFn: api.testRecap,
    onSuccess: (r) => setMsg({ ok: true, text: `Envoyé : « ${r.title} »` }),
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  })
  return (
    <Row
      title="Récap du soir"
      description="Du lundi au vendredi : variations du jour, alertes déclenchées, valeur du portefeuille."
      action={<Switch label="Récap du soir" checked={s.recap.enabled} onChange={(v) => set({ recap: { enabled: v } })} />}
    >
      {s.recap.enabled && (
        <div className="flex flex-wrap items-center gap-2">
          <input type="time" value={s.recap.time} onChange={(e) => set({ recap: { time: e.target.value } })} className={cx(inputClass, 'w-28 num-sm')} />
          <Button icon={Send} loading={test.isPending} onClick={() => (setMsg(null), test.mutate())}>
            Envoyer maintenant
          </Button>
          {msg && <span className={cx('text-label', msg.ok ? 'text-up' : 'text-down')}>{msg.text}</span>}
        </div>
      )}
    </Row>
  )
}

function MonitoringRows({ s, set }: { s: Settings; set: (p: Patch) => void }) {
  const sys = useQuery({ queryKey: ['system'], queryFn: api.system, refetchInterval: 30_000 })
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const test = useMutation({
    mutationFn: api.testHeartbeat,
    onSuccess: () => {
      setMsg({ ok: true, text: 'Signal reçu par le service.' })
      sys.refetch()
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  })
  const stream = sys.data?.stream
  return (
    <>
      <Row title="État du flux de prix">
        {stream ? (
          stream.ok ? (
            <p className="text-label text-up">Les prix arrivent normalement sur les places ouvertes.</p>
          ) : (
            <p className="text-label text-down">Aucun prix depuis 15 min : {stream.stale.join(', ')}.</p>
          )
        ) : (
          <Skeleton className="h-4 w-48" />
        )}
      </Row>
      <Row
        title="Alerte si le flux s'arrête"
        description="Notification sur tes canaux par défaut si une place ouverte ne reçoit plus de prix pendant 15 min, puis quand ça repart."
        action={<Switch label="Alerte flux" checked={s.monitoring.stream_alerts} onChange={(v) => set({ monitoring: { stream_alerts: v } })} />}
      />
      <Row
        title="Surveillance externe"
        description={
          <>
            Si le PC s'éteint ou plante, il ne peut plus te prévenir lui-même. Crée un « check » gratuit sur{' '}
            <a href="https://healthchecks.io" target="_blank" rel="noreferrer" className="underline underline-offset-2">
              healthchecks.io
            </a>{' '}
            (période 5 min, délai de grâce 10 min), relie-le à ntfy, Discord ou ton e-mail, et colle son URL de ping ici. StockWatch l'appelle toutes les 5 minutes ; sans nouvelles, le service
            te prévient.
          </>
        }
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <div className="flex-1">
            <TextSetting value={s.monitoring.heartbeat_url} placeholder="https://hc-ping.com/…" onSave={(v) => set({ monitoring: { heartbeat_url: v } })} />
          </div>
          <Button icon={Send} loading={test.isPending} disabled={!s.monitoring.heartbeat_url} onClick={() => (setMsg(null), test.mutate())}>
            Tester
          </Button>
        </div>
        {msg && <p className={cx('text-label', msg.ok ? 'text-up' : 'text-down')}>{msg.text}</p>}
        {sys.data?.heartbeat && (
          <p className="text-label font-normal text-ink-faint">
            Dernier signal {f.relative(sys.data.heartbeat.at)} : {sys.data.heartbeat.ok ? 'reçu' : 'échec'}.
          </p>
        )}
      </Row>
    </>
  )
}

function BackupRows() {
  const sys = useQuery({ queryKey: ['system'], queryFn: api.system })
  const now = useMutation({ mutationFn: api.backupNow, onSuccess: () => sys.refetch() })
  const d = sys.data
  return (
    <Row
      title="Sauvegarde automatique"
      description={
        <>
          Chaque nuit, copie complète de la base (watchlist, alertes, historique, portefeuille, réglages). Les 14 dernières sont gardées
          {d?.extra_backup_dir ? <>, avec une copie dans {d.extra_backup_dir}</> : ' sur ce PC (pense à en télécharger une de temps en temps)'}.
        </>
      }
      action={
        <Button icon={HardDriveDownload} loading={now.isPending} onClick={() => now.mutate()}>
          Sauvegarder
        </Button>
      }
    >
      {d?.backups.length ? (
        <ul className="divide-y divide-line rounded-md border border-line">
          {d.backups.map((b) => (
            <li key={b.name} className="flex items-center justify-between gap-2 px-3 py-2">
              <span className="num-xs text-ink-muted">
                {f.dateTime(b.at)} · {f.num(b.size / 1024, 0)}&nbsp;Ko
              </span>
              <Button size="sm" variant="ghost" icon={Download} onClick={() => downloadFile(`/system/backup/${b.name}`, b.name)}>
                Télécharger
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-label font-normal text-ink-faint">Aucune sauvegarde pour l'instant.</p>
      )}
    </Row>
  )
}

function SecurityRows() {
  const me = useQuery({ queryKey: ['me'], queryFn: api.me })
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const change = useMutation({
    mutationFn: () => api.changePassword(current, next),
    onSuccess: (r) => {
      setToken(r.token)
      setCurrent('')
      setNext('')
      setMsg({ ok: true, text: 'Mot de passe changé. Les autres appareils devront se reconnecter.' })
      me.refetch()
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  })
  const revoke = useMutation({
    mutationFn: api.revokeAll,
    onSuccess: (r) => {
      setToken(r.token)
      setMsg({ ok: true, text: 'Tous les autres appareils sont déconnectés.' })
    },
  })
  return (
    <>
      <Row
        title="Changer le mot de passe"
        description={
          me.data?.password_source === 'env'
            ? "Le mot de passe actuel vient du fichier .env du serveur. En le changeant ici, il est stocké (haché) dans la base et l'ancien ne marche plus."
            : '10 caractères minimum. Tous les autres appareils sont déconnectés.'
        }
      >
        <form
          className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault()
            setMsg(null)
            change.mutate()
          }}
        >
          <Field label="Mot de passe actuel">
            <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} className={inputClass} />
          </Field>
          <Field label="Nouveau mot de passe">
            <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className={inputClass} />
          </Field>
          <Button type="submit" icon={KeyRound} loading={change.isPending} disabled={!current || next.length < 10}>
            Changer
          </Button>
        </form>
      </Row>
      <Row
        title="Déconnecter les autres appareils"
        description="Utile si un appareil est perdu ou si le mot de passe a circulé."
        action={
          <Button variant="danger" icon={ShieldOff} loading={revoke.isPending} onClick={() => revoke.mutate()}>
            Déconnecter
          </Button>
        }
      />
      {msg && <p className={cx('px-4 pb-4 text-label', msg.ok ? 'text-up' : 'text-down')}>{msg.text}</p>}
    </>
  )
}
