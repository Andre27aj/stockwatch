import { Suspense, lazy, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useMatch, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api, getToken, setToken, setUnauthorizedHandler } from './lib/api'
import { useConfig, useIsDesktop, useSettings, useWatchlist } from './lib/hooks'
import { startLive, stopLive } from './lib/live'
import { registerServiceWorker } from './lib/push'
import { applyTheme } from './lib/theme'
import { AlertEditorHost } from './components/AlertEditor'
import { Sidebar, TabBar } from './components/Nav'
import { Toaster } from './components/Toaster'
import { Skeleton } from './components/ui'
import { ErrorBoundary, clearChunkReloadFlag } from './components/ErrorBoundary'
import { Dashboard } from './pages/Dashboard'
import { WatchlistPanel } from './pages/Watchlist'
const StockView = lazy(() => import('./pages/Stock').then((m) => ({ default: m.StockView })))
const AlertsPage = lazy(() => import('./pages/Alerts').then((m) => ({ default: m.AlertsPage })))
const NotificationsPage = lazy(() => import('./pages/Notifications').then((m) => ({ default: m.NotificationsPage })))
const SettingsPage = lazy(() => import('./pages/Settings').then((m) => ({ default: m.SettingsPage })))
import { LoginPage } from './pages/Login'
const Onboarding = lazy(() => import('./pages/Onboarding').then((m) => ({ default: m.Onboarding })))

export function App() {
  const config = useConfig()
  const [authed, setAuthed] = useState<boolean | null>(null)

  useEffect(() => setUnauthorizedHandler(() => setAuthed(false)), [])

  useEffect(() => {
    if (!config.data) return
    if (!config.data.auth_required) return setAuthed(true)
    if (!getToken()) return setAuthed(false)
    api.me().then(() => setAuthed(true), () => setAuthed(false))
  }, [config.data])

  if (config.isError)
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
        <h1 className="text-heading">Serveur injoignable</h1>
        <p className="text-body text-ink-muted">Le backend StockWatch ne répond pas. Vérifie qu'il tourne puis recharge la page.</p>
      </div>
    )
  if (authed === null) return <div className="h-full bg-bg-000" />
  if (!authed)
    return (
      <LoginPage
        onLogin={(token) => {
          setToken(token)
          setAuthed(true)
        }}
      />
    )
  return <Shell />
}

function Shell() {
  const settings = useSettings()
  const watchlist = useWatchlist()
  const navigate = useNavigate()
  const location = useLocation()

  useEffect(() => {
    clearChunkReloadFlag()
    startLive()
    registerServiceWorker()
    return () => stopLive()
  }, [])

  useEffect(() => {
    if (settings.data) applyTheme(settings.data.theme)
  }, [settings.data?.theme]) // eslint-disable-line react-hooks/exhaustive-deps

  // Premier lancement : onboarding.
  useEffect(() => {
    if (settings.data && watchlist.data && !settings.data.onboarded && watchlist.data.items.length === 0 && location.pathname === '/')
      navigate('/onboarding', { replace: true })
  }, [settings.data, watchlist.data]) // eslint-disable-line react-hooks/exhaustive-deps

  if (location.pathname === '/onboarding')
    return (
      <ErrorBoundary resetKey={location.pathname}>
        <Suspense fallback={<PageFallback />}>
          <Onboarding />
        </Suspense>
      </ErrorBoundary>
    )

  return (
    <div className="flex min-h-dvh">
      <Sidebar />
      <main className="min-w-0 flex-1 pb-20 lg:pb-0">
        <ErrorBoundary resetKey={location.pathname}>
        <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/watchlist" element={<WatchlistLayout />} />
          <Route path="/stock/:symbol" element={<WatchlistLayout />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
        </ErrorBoundary>
      </main>
      <TabBar />
      <Toaster />
      <AlertEditorHost />
    </div>
  )
}

/** Desktop : watchlist ~400 px | fiche action. Mobile : l'un ou l'autre. */
function WatchlistLayout() {
  const desktop = useIsDesktop()
  const match = useMatch('/stock/:symbol')
  const symbol = match?.params.symbol ? decodeURIComponent(match.params.symbol) : undefined
  const { data: wl, isLoading } = useQuery({ queryKey: ['watchlist'], queryFn: api.watchlist })
  const selected = symbol ?? (desktop ? wl?.items[0]?.symbol : undefined)

  if (!desktop) return symbol ? <StockView symbol={symbol} /> : <WatchlistPanel />
  return (
    <div className="flex h-dvh">
      <div className="w-[400px] shrink-0 overflow-y-auto border-r border-line scrollbar-thin">
        <WatchlistPanel selected={selected} />
      </div>
      <div className="min-w-0 flex-1 overflow-y-auto scrollbar-thin">
        {selected ? (
          <StockView symbol={selected} />
        ) : isLoading ? (
          <div className="p-6">
            <Skeleton className="h-96 w-full rounded-lg" />
          </div>
        ) : (
          <div className="flex h-full items-center justify-center p-6 text-body text-ink-muted">Ajoute un titre pour voir sa fiche.</div>
        )}
      </div>
    </div>
  )
}

function PageFallback() {
  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 lg:p-6">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-72 w-full rounded-lg" />
    </div>
  )
}
