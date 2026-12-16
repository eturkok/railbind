export type Language = 'en' | 'tr'
export type Theme = 'light' | 'dark'

export function preference(name: string, fallback: string) {
  try {
    return globalThis.localStorage?.getItem('railbind.' + name) ?? fallback
  } catch {
    return fallback
  }
}
export function persist(name: string, value: string) {
  try {
    localStorage.setItem('railbind.' + name, value)
  } catch {
    /* Private sessions stay in memory. */
  }
}
let current: Language = typeof window !== 'undefined' && preference('language', 'en') === 'tr' ? 'tr' : 'en'
export const lang = () => current
export const locale = () => (current === 'en' ? 'en-US' : 'tr-TR')
export function setLanguage(code: Language) {
  current = code
  if (typeof document !== 'undefined') {
    document.documentElement.lang = code
    persist('language', code)
  }
}
export function L(en: string, tr: string) {
  return current === 'tr' ? tr : en
}
export function words<T extends Record<string, [string, string]>>(pairs: T): { [K in keyof T]: string } {
  const map = {} as { [K in keyof T]: string }
  for (const key of Object.keys(pairs)) {
    Object.defineProperty(map, key, { enumerable: true, get: () => L(...pairs[key]) })
  }
  return map
}
export const modeName = (mode: string) => mode === 'MaaS' ? 'AI Gateway' : (mode === 'Karar API’si' ? L('Decision API', mode) : mode)
export const percent = (value: number) =>
  new Intl.NumberFormat(locale(), { style: 'percent', maximumFractionDigits: 1 }).format(value)
