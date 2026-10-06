import { useState } from 'react'
import { api } from '../lib/api'
import { Wordmark } from '../components/Nav'
import { Button, Field, inputClass } from '../components/ui'

export function LoginPage({ onLogin }: { onLogin: (token: string) => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  return (
    <div className="flex min-h-dvh items-center justify-center p-4">
      <form
        className="flex w-full max-w-sm flex-col gap-5 rounded-lg border border-line bg-bg-100 p-6"
        onSubmit={async (e) => {
          e.preventDefault()
          setLoading(true)
          setError(null)
          try {
            onLogin((await api.login(password)).token)
          } catch (err) {
            setError((err as Error).message)
          } finally {
            setLoading(false)
          }
        }}
      >
        <div className="flex flex-col gap-1">
          <Wordmark />
          <p className="text-body text-ink-muted">Connecte-toi pour retrouver ta watchlist et tes alertes.</p>
        </div>
        <Field label="Mot de passe">
          <input type="password" autoFocus autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
        </Field>
        {error && (
          <p role="alert" className="text-body text-down">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" loading={loading} disabled={!password}>
          Se connecter
        </Button>
      </form>
    </div>
  )
}
