/**
 * Read design tokens (src/styles/tokens.css) for canvas charts, which cannot
 * resolve CSS variables themselves. The fallback is used when a token is not
 * available, for example outside a browser.
 */
export function designToken (name, fallback = '') {
  if (typeof window === 'undefined' || typeof document === 'undefined' || !document.body) return fallback
  return window.getComputedStyle(document.body).getPropertyValue(`--qd-${name}`).trim() || fallback
}

/** Neutral colours every chart needs: labels, grid lines, surfaces and tooltip. */
export function chartNeutrals (dark = false) {
  return {
    text: designToken('text-secondary', dark ? '#a3abb6' : '#5b6575'),
    strongText: designToken('text', dark ? '#e6e9ee' : '#1b2430'),
    muted: designToken('text-muted', dark ? '#8a94a4' : '#667085'),
    grid: designToken('border', dark ? '#2a2f37' : '#e4e7ec'),
    surface: designToken('surface', dark ? '#16191e' : '#ffffff'),
    surfaceSubtle: designToken('surface-subtle', dark ? '#1b1f25' : '#f7f8fa'),
    tooltip: designToken('surface-raised', dark ? '#1f242b' : '#ffffff')
  }
}
