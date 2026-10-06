export type Theme = 'dark' | 'light' | 'system'

export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t
  try {
    localStorage.setItem('sw-theme', t)
  } catch {
    /* stockage indisponible */
  }
  const dark = t === 'dark' || (t === 'system' && !matchMedia('(prefers-color-scheme: light)').matches)
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#0b0d10' : '#f5f6f8')
}

/** Lit une variable CSS du thème courant (pour le graphique, qui ne comprend pas var()). */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}
