import type { Entry } from './domain.ts'

export function summarizeImpact(rows: Entry[]) {
  const byPolicy = new Map<string, {policy:string; guarded:string; bound:number; hits:number; blocks:number}>()
  let compared = 0, extra = 0, missed = 0, errors = 0
  for (const row of rows) {
    if (row.origin === 'playground' || row.origin === 'sample') continue
    if (row.shadow_decision === 'error') errors++
    else if (row.shadow_decision && row.decision !== 'error') {
      compared++
      if (row.decision === 'allow' && row.shadow_decision === 'block') extra++
      if (row.decision === 'block' && row.shadow_decision === 'allow') missed++
    }
    if (!row.policy_hits) continue
    for (const policy of row.policy_versions) {
      const k = policy + ':' + row.guarded
      const point = byPolicy.get(k) ?? {policy, guarded:row.guarded, bound:0, hits:0, blocks:0}
      point.bound++
      if (row.policy_hits.includes(policy)) point.hits++
      if (row.blocking_policies?.includes(policy)) point.blocks++
      byPolicy.set(k, point)
    }
  }
  return { compared, extra, missed, errors, policies:[...byPolicy.values()].sort((a,b) => b.hits-a.hits || b.bound-a.bound) }
}
