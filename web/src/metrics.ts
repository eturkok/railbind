import type { Catalog, Entry } from './domain.ts'

export const HOUR = 3600000
export type Totals = {
  total: number
  allowed: number
  blocked: number
  errors: number
  p95: number
  targets: number
  time: number
}
export type Metrics = { stats: Totals & { reasons: [string, number][] }; points: Totals[]; end: number }

export type Data = {
  metrics: Metrics
  target: string
  setTarget: (id: string) => void
  canTest: boolean
  catalog: Catalog
  events: Entry[]
  now: number
  hours: number
  period: (n: number) => void
  open: (e: Entry) => void
}
