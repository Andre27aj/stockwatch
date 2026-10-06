import { useEffect, useState } from 'react'
import { BellOff, Check, Share, SquarePlus } from 'lucide-react'
import { useConfig } from '../lib/hooks'
import { disablePush, enablePush, hasPushSubscription, pushState, type PushState } from '../lib/push'
import { Button, ICON } from './ui'

/** Activation du push navigateur, avec les cas « refusé » et « iPhone sans PWA installée ». */
export function PushSetup({ compact }: { compact?: boolean }) {
  const config = useConfig().data
  const [state, setState] = useState<PushState>(() => pushState())
  const [subscribed, setSubscribed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    hasPushSubscription().then(setSubscribed)
  }, [])

  if (state === 'needs-install')
    return (
      <div className="rounded-md border border-line bg-bg-000/40 p-3 text-body text-ink-muted">
        <p className="font-medium text-ink">Sur iPhone, installe d'abord l'app</p>
        <p className="mt-1">Les notifications web ne fonctionnent que depuis l'écran d'accueil :</p>
        <ol className="mt-2 flex flex-col gap-1.5">
          <li className="flex items-center gap-2">
            1. Touche <Share size={15} className="text-ink" {...ICON} /> <span className="text-ink">Partager</span> dans Safari
          </li>
          <li className="flex items-center gap-2">
            2. Choisis <SquarePlus size={15} className="text-ink" {...ICON} /> <span className="text-ink">Sur l'écran d'accueil</span>
          </li>
          <li>3. Ouvre StockWatch depuis l'icône, puis reviens ici.</li>
        </ol>
      </div>
    )
  if (state === 'unsupported') return <p className="text-body text-ink-muted">Ce navigateur ne gère pas les notifications push. Utilise ntfy ou Discord à la place.</p>
  if (state === 'denied')
    return (
      <div className="flex items-start gap-2 text-body text-ink-muted">
        <BellOff size={16} className="mt-0.5 shrink-0 text-down" {...ICON} />
        <p>
          Les notifications sont bloquées pour ce site. Autorise-les dans les réglages du navigateur (icône à gauche de l'adresse), puis recharge la page.
        </p>
      </div>
    )

  const active = state === 'granted' && subscribed
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        {active ? (
          <>
            <span className="inline-flex items-center gap-1.5 text-body text-ink">
              <Check size={16} className="text-up" {...ICON} /> Activé sur cet appareil
            </span>
            {!compact && (
              <Button
                size="sm"
                variant="ghost"
                onClick={async () => {
                  await disablePush()
                  setSubscribed(false)
                }}
              >
                Désactiver
              </Button>
            )}
          </>
        ) : (
          <Button
            variant={compact ? 'primary' : 'secondary'}
            loading={busy}
            disabled={!config}
            onClick={async () => {
              setBusy(true)
              setError(null)
              try {
                const s = await enablePush(config!.vapid_public_key)
                setState(s)
                setSubscribed(s === 'granted')
              } catch (e) {
                setError((e as Error).message)
              } finally {
                setBusy(false)
              }
            }}
          >
            Activer les notifications sur cet appareil
          </Button>
        )}
      </div>
      {error && <p className="text-label text-down">{error}</p>}
    </div>
  )
}
