import { Component, type ErrorInfo, type ReactNode } from 'react'
import { RotateCw } from 'lucide-react'

const RELOAD_KEY = 'sw-chunk-reload'

/** Après une mise à jour du serveur, une page restée ouverte réclame d'anciens fichiers qui n'existent plus. */
function isChunkError(e: Error): boolean {
  return /dynamically imported module|Importing a module script failed|Loading chunk|error loading dynamically/i.test(e.message)
}

/** Filet de sécurité : une erreur affiche un message et un bouton au lieu d'une page blanche. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[StockWatch]', error, info.componentStack)
    if (isChunkError(error)) {
      // Une seule tentative de rechargement automatique, pour ne jamais boucler.
      try {
        if (!sessionStorage.getItem(RELOAD_KEY)) {
          sessionStorage.setItem(RELOAD_KEY, '1')
          location.reload()
        }
      } catch {
        /* stockage indisponible */
      }
    }
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    // Changer de page efface l'erreur : le reste de l'app reste utilisable.
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    const update = isChunkError(error)
    return (
      <div className="flex flex-col items-center gap-3 px-6 py-16 text-center">
        <h2 className="text-heading">{update ? 'Nouvelle version disponible' : "Cette page a rencontré un problème"}</h2>
        <p className="max-w-sm text-body text-ink-muted">
          {update ? "L'app a été mise à jour pendant qu'elle était ouverte. Recharge pour passer à la nouvelle version." : 'Recharge la page ; le reste de tes données n’est pas touché.'}
        </p>
        <button onClick={() => location.reload()} className="inline-flex h-9 items-center gap-1.5 rounded-md bg-accent px-3.5 text-[13px] font-medium text-on-accent">
          <RotateCw size={15} strokeWidth={1.75} /> Recharger
        </button>
        {!update && <p className="max-w-sm num-xs text-ink-faint">{error.message}</p>}
      </div>
    )
  }
}

/** À appeler une fois l'app chargée : autorise un futur rechargement automatique. */
export function clearChunkReloadFlag() {
  try {
    sessionStorage.removeItem(RELOAD_KEY)
  } catch {
    /* stockage indisponible */
  }
}
