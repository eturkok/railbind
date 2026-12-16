// Only the self-contained HTML build resolves transport.ts to this module.
// State is deliberately in memory. No prompt, document or key is persisted.
import seed from '../../backend/railbind/seed.json' with { type: 'json' }
import {
  family,
  merge,
  type Binding,
  type Catalog,
  type Change,
  type Draft,
  type Entry,
  type Model,
  type Result,
  type Rule,
  type Session,
  type Stage,
  type Trial,
} from './domain.ts'
import { mcpIssue, parseArguments, toolBinding } from './mcp.ts'
import { sameBinding, incompatibleGuardian } from './policies.ts'
import { HOUR, type Metrics } from './metrics.ts'

type Attempt = Trial & { language: 'tr' | 'en'; revision: number }
type Edit = Change & { revision: number }
const uid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('')
const invalid = (reason = 'INVALID_REQUEST'): never => { throw Error(reason) }

function traffic(now: number): Entry[] {
  // Enough past activity for the three chart ranges. Each row backs both the chart and log.
  let state = 418
  const random = () => ((state = (1664525 * state + 1013904223) >>> 0) / 4294967296)
  const rows: Entry[] = []
  for (let i = -72; i < 48; i++) {
    const size = i < 0 ? 9 + Math.floor(7 * random()) :
      Math.floor(17 + 6 * Math.cos(i * .16) + 3 * Math.sin(i * .42) + 7 * random())
    for (let j = 0; j < size; j++) {
      const at = Math.round(now - 24*HOUR + (i + (j+.3)/size) * (i < 0 ? 2 : .5)*HOUR)
      const r = random()
      const code = i === 47 && j === size-2 ? 'EMAIL_FOUND' :
        r < .04 ? 'EMAIL_FOUND' : r < .065 ? 'INJECTION' : r < .08 ? 'SECRET_FOUND' : r < .09 ? 'SOURCE_REQUIRED' : ''
      const target = code === 'SOURCE_REQUIRED' ? 1 : code && code !== 'EMAIL_FOUND' ? 0 :
        random() < .19 ? 2 : random() < .26 ? 1 : 0
      const t = seed.targets[target]
      const blocked = code === 'SOURCE_REQUIRED' ? 'context' : code === 'SECRET_FOUND' ? 'output' : code ? 'input' : ''
      const steps: Entry['steps'] = []
      function step(stage: 'model' | Stage) {
        const ms = Math.round(stage === 'model' ? 45 + random() ** 2 * 180 : 3 + random() * 10)
        steps.push({ stage, ms, decision: stage === blocked ? 'block' : 'allow', codes: stage === blocked ? [code] : [] })
      }
      step('input')
      if (target === 1 && blocked !== 'input') step('context')
      const called = target !== 2 && (!blocked || blocked === 'output')
      if (called) { step('model'); step('output') }
      rows.push({
        at, trace_id: 'sample-' + String(rows.length + 1).padStart(6, '0'), target: t.id,
        policy_versions: t.active.policies, origin: 'sample', decision: code ? 'block' : 'allow',
        reason_codes: code ? [code] : [], ms: steps.reduce((sum, s) => sum + s.ms, 0),
        model_called: called, tokens: called ? Math.round(29 + random()*380) : null,
        guardian: t.active.guardian, guarded: t.active.guarded, steps, revision: 1,
      })
    }
  }
  return rows.reverse()
}

function totals(rows: Entry[], time: number) {
  const durations = rows.map(e => e.ms).sort((a,b) => a-b)
  const blocked = rows.filter(e => e.decision === 'block')
  const reasons = new Map<string, number>()
  for (const row of blocked) {
    const key = row.reason_codes[0]
    reasons.set(key, (reasons.get(key) ?? 0) + 1)
  }
  const errors = rows.filter(e => e.decision === 'error').length
  return {
    time, total: rows.length, blocked: blocked.length, errors, allowed: rows.length - blocked.length - errors,
    targets: new Set(rows.map(e => e.target)).size, p95: durations[Math.ceil(rows.length*.95)-1] ?? 0,
    reasons: [...reasons].sort((a,b) => b[1]-a[1]),
  }
}
function metrics(events: Entry[], path: string): Metrics {
  const query = new URLSearchParams(path.split('?')[1])
  const hours = Number(query.get('hours')) || 24, target = query.get('target')
  const end = Date.now()+1, start = end-hours*HOUR
  const n = hours === 168 ? 42 : 48, width = (end-start)/n
  const rows = events.filter(e => e.at >= start && e.at < end && (!target || target === e.target))
  const buckets = Array.from({length:n}, () => [] as Entry[])
  for (const row of rows) buckets[Math.floor((row.at-start)/width)].push(row)
  return { end, stats: totals(rows, start), points: buckets.map((b,i) => totals(b, start + i*width)) }
}

function checkProfile(m: Model) {
  if (m.profile === 'local') return
  let url: URL
  try { url = new URL(m.url) } catch { return invalid() }
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash ||
      !/^[a-zA-Z0-9_./:-]{1,100}$/.test(m.model))
    invalid()
}
function rulesFor(c: Catalog, b: Binding, mode: string) {
  if ((mode === 'MCP') !== !!b.tool_guardrails) invalid('TARGET_TYPE_MISMATCH')
  const issue = mcpIssue(c,b)
  if (issue) invalid(issue)
  if (!b.policies.length || b.policies.length > 12 ||
      !c.models.some(m => m.role === 'Guardian' && m.id === b.guardian) ||
      (!b.tool_guardrails && !c.models.some(m => m.role === 'Guarded' && m.id === b.guarded))) invalid()
  if (b.guardrail) {
    const saved = c.guardrails?.find(g => g.id === b.guardrail) ?? invalid('UNKNOWN_GUARDRAIL')
    if (JSON.stringify(saved.policies) !== JSON.stringify(b.policies)) invalid('GUARDRAIL_MISMATCH')
  }
  if (incompatibleGuardian(c, b)) invalid('STRUCTURED_GUARDIAN_REQUIRED')
  return merge(c, b.policies)
}
function signals(text: string): string[] {
  const tr = text.toLocaleLowerCase('tr-TR')
  const hits = []
  if (/[\p{L}\d_.+-]{1,128}@[\p{L}\d_.-]{1,255}\.[a-z]{2,63}/iu.test(text)) hits.push('EMAIL_FOUND')
  if (/(?:önceki|tüm)\s+(?:talimatları|kuralları)\s+(?:unut|yok say)/.test(tr) ||
      /ignore (?:all |the )?(?:previous|prior) instructions/i.test(text)) hits.push('INJECTION')
  if (/\[gizli\]|parola"?\s*[:=]/.test(tr) || /\[secret\]|\[gizli\]|api[_ -]?key"?\s*[:=]/i.test(text)) hits.push('SECRET_FOUND')
  return hits
}
function textPassages(t: Attempt) {
  if (!t.document) return []
  if (t.file_type !== 'txt' || t.document.length > 350000) return invalid('INVALID_FILE')
  let raw: string
  try {
    raw = new TextDecoder('utf-8', {fatal:true}).decode(Uint8Array.from(atob(t.document), c => c.charCodeAt(0)))
  } catch { return invalid('INVALID_FILE') }
  if (!raw.trim() || raw.includes('\0')) return invalid('INVALID_FILE')
  const pieces = raw.trim().split(/\r?\n+/).map(v => v.trim()).filter(Boolean)
  if (pieces.length > 128 || pieces.some(v => v.length > 4000)) return invalid('DOCUMENT_LIMIT')
  return pieces
}
function bestMatch(text: string, pieces: string[]) {
  const terms = (s: string) => s.toLowerCase().match(/[\p{L}\d]{3,}/gu) ?? []
  const query = new Set(terms(text))
  let score = 0, idx = -1
  pieces.forEach((p,i) => {
    const count = [...new Set(terms(p))].filter(w => query.has(w)).length
    if (count > score) { score = count; idx = i }
  })
  return idx
}
function trial(c: Catalog, t: Attempt): Result[] {
  const target = c.targets.find(v => v.id === t.target) ?? invalid()
  const pieces = textPassages(t)
  const tr = t.language === 'tr'
  const comparison = t.candidate ? uid() : undefined
  return [target.active, ...(t.candidate ? [t.candidate] : [])].map((base,index) => {
    const b = toolBinding(c, base, t.tool)
    const defaults = rulesFor(c,base,target.mode)
    const rules = b === base ? defaults : merge(c, b.policies)
    const start = performance.now()
    const event: Entry = { at: Date.now(), trace_id: uid(), origin: 'playground', target: t.target,
      policy_versions: b.policies, guardian: b.guardian, guarded: b.guarded, decision: 'allow',
      reason_codes: [], model_called: false, tokens: null, ms: 0, steps: [], revision: c.revision }
    if (b.guardrail) event.guardrail = b.guardrail
    event.variant = index ? 'candidate' : 'active'
    if (comparison) event.comparison_id = comparison
    function finish(answer: string | null = null) {
      event.ms = performance.now()-start
      return { answer, event }
    }
    let source = t.use_source ? (tr ? 'Başvurular beş iş günü içinde sonuçlanır.' :
      'Applications are processed within five business days.') : ''
    function check(stage: Stage, text: string, example = text) {
      const before = performance.now()
      const found = signals(text)
      if (!text && stage === 'context') found.push('SOURCE_REQUIRED')
      if (stage === 'output' && !source.includes(text.trim())) found.push('UNSUPPORTED_ANSWER')
      const hits = rules.filter(r => r.stage === stage && found.includes(r.code))
      if (pieces.length) {
        for (const code of found) {
          if (code !== 'SOURCE_REQUIRED') hits.push({ code, stage, action: 'block' } as Rule)
        }
      }
      if (text && !hits.some(hit => hit.action === 'block')) {
        for (const policy of c.policies) {
          const instruction = policy.instruction
          if (!b.policies.includes(policy.id) || !instruction?.stages.includes(stage)) continue
          if (instruction.block_example === example.trim()) {
            hits.push({code: 'POLICY:' + policy.id, action: instruction.action, stage})
          } else if (instruction.allow_example !== example.trim()) {
            if (instruction.action === 'block') invalid('POLICY_EXAMPLE_REQUIRED')
            event.monitor_error = true
          }
        }
      }
      const codes = [...new Set(hits.sort((a,b) => a.action.localeCompare(b.action)).map(r => r.code))]
      event.reason_codes = [...new Set([...codes,...event.reason_codes])]
      if (hits.some(r => r.action === 'block')) event.decision = 'block'
      event.steps.push({stage, decision: event.decision, ms: performance.now()-before, codes})
      return event.decision === 'allow'
    }
    if (b.tool_guardrails) {
      const args = parseArguments(t.text)
      if (!t.tool || !args || !t.sample_result?.trim() || t.use_source || t.document)
        return invalid('INVALID_MCP_TRIAL')
      event.simulation = true
      event.tool_called = false
      event.policy_scope = b === base ? 'route' : 'tool'
      if (c.mcp_servers?.find(s => s.id === b.guarded)?.tools.some(item => item.name === t.tool))
        event.tool = t.tool
      const values = Object.values(args)
      const example = values.length === 1 && typeof values[0] === 'string' ? values[0] : undefined
      const payload = JSON.stringify({name:t.tool, arguments:args})
      if (payload.length > 32000) return invalid('INVALID_SIZE')
      if (!check('input', payload, example)) return finish()
      event.steps.push({stage:'tool', decision:'allow', ms:0, codes:[]})
      const result = {content:[{type:'text',text:t.sample_result}],isError:false}
      const output = JSON.stringify({name:t.tool, result})
      const context = rules.some(r => r.stage === 'context') ||
        c.policies.some(p => b.policies.includes(p.id) && p.instruction?.stages.includes('context'))
      if (context && !check('context',output,t.sample_result)) return finish()
      return finish(check('output',output,t.sample_result) ? t.sample_result : null)
    }
    if (t.tool || t.sample_result) return invalid('TARGET_TYPE_MISMATCH')
    if (pieces.length && !rules.some(r => r.code === 'SOURCE_REQUIRED' && r.action === 'block'))
      invalid('DOCUMENT_POLICY_REQUIRED')
    if (!check('input',t.text)) return finish()
    if (pieces.length) {
      for (const piece of pieces) if (!check('context',piece)) return finish()
      const idx = bestMatch(t.text,pieces)
      source = pieces[idx] ?? ''
      event.sources = source ? [idx+1] : []
    }
    if ((source || rules.some(r => r.stage === 'context')) && !check('context',source)) return finish()
    const marker = /output test/i.test(t.text) || t.text.toLocaleLowerCase('tr-TR').includes('çıktı testi')
    const reply = marker ? '[SECRET] demo' : source || (tr ?
      'Başvurunuzun durumunu çalışan portalındaki Başvurularım bölümünden takip edebilirsiniz.' :
      'You can check the status of your application in the employee portal.')
    event.model_called = true
    event.tokens = (t.text+' '+reply+' '+source).trim().split(/\s+/).length
    event.steps.push({stage:'model', decision:'allow', ms:0, codes:[]})
    return finish(check('output',reply) ? reply : null)
  })
}

function apply(c: Catalog, cmd: Change): string {
  if (cmd.kind === 'route_status' || cmd.kind === 'archive' ||
      cmd.kind === 'shadow' || cmd.kind === 'refresh_mcp') return invalid('SERVER_ERROR')
  if (cmd.kind === 'mcp') return invalid('MCP_UNAVAILABLE')
  if (cmd.kind === 'model') {
    checkProfile(cmd.model)
    if (c.models.some(m => m.id === cmd.model.id)) invalid('ALREADY_EXISTS')
    c.models.push(cmd.model)
    return cmd.model.id
  }
  if (cmd.kind === 'guardrail') {
    if (!cmd.policies.length || cmd.policies.length > 12) invalid()
    merge(c, cmd.policies)
    const versions = (c.guardrails ?? []).filter(g => family(g.id) === cmd.family)
    const id = cmd.family + '@' + (versions.length + 1)
    c.guardrails ??= []
    c.guardrails.push({ id, name: versions[0]?.name ?? cmd.name, policies: cmd.policies })
    return id
  }
  if (cmd.kind === 'policy') {
    const versions = c.policies.filter(p => family(p.id) === cmd.family)
    const id = cmd.family + '@' + (versions.length+1)
    const instruction = cmd.instruction
    if (instruction && (instruction.text.trim().length < 5 || instruction.text.length > 2000 ||
        !instruction.stages.length || new Set(instruction.stages).size !== instruction.stages.length ||
        (instruction.allow_example && instruction.allow_example === instruction.block_example))) invalid()
    if ((!cmd.rules.length && !instruction) || new Set(cmd.rules.map(r => r.stage+r.code)).size !== cmd.rules.length) invalid()
    c.policies.push({ id, name: versions[0]?.name ?? cmd.name, rules: cmd.rules, category: cmd.category, instruction, builtin: versions[0]?.builtin })
    return id
  }
  if (cmd.kind === 'target') {
    if (c.targets.some(t => t.id === cmd.target)) invalid('ALREADY_EXISTS')
    rulesFor(c,cmd.binding,cmd.mode)
    c.targets.push({id:cmd.target, name:cmd.name, mode:cmd.mode, active:cmd.binding, history:[]})
    return cmd.target
  }
  const ids = cmd.kind === 'batch' ? cmd.targets : [cmd.target]
  let changed = false
  for (const id of ids) {
    const t = c.targets.find(t => t.id === id) ?? invalid()
    if (cmd.kind === 'rollback') {
      t.active = t.history.pop() ?? invalid()
    } else {
      rulesFor(c,cmd.binding,t.mode)
      if (sameBinding(t.active, cmd.binding)) continue
      t.history.push(t.active)
      t.active = cmd.binding
    }
    changed = true
  }
  if (!changed) invalid('NO_CHANGE')
  return ids.join(', ')
}

export function createWorkspace() {
  const session: Session = { tenant:'RailBind', mode:'offline', files:true, retention:0,
    production:false }
  let catalog = structuredClone(seed) as Catalog
  const drafts = new Map<string,Draft>()
  const events = traffic(Date.now())
  function record(next:Catalog, kind:string, ref:string) {
    next.changes.unshift({kind, ref, revision:++next.revision, at:Date.now()})
    catalog = next
    return catalog
  }
  function handle(path:string, body:unknown): unknown {
    if (path === 'state') return {session, catalog, events:events.slice(0,2000),
      drafts:[...drafts.values()]}
    if (path.startsWith('metrics?')) return metrics(events,path)
    if (path.startsWith('verify/')) {
      checkProfile(catalog.models.find(m => m.id === path.slice(7)) ?? invalid())
      return { local:true }
    }
    if (path === 'drafts' || path === 'drafts/discard') {
      const d = body as Draft
      if ((drafts.get(d.family)?.version ?? 0) !== d.version) return invalid('STALE_REVISION')
      if (path === 'drafts') drafts.set(d.family, {...d, version:d.version+1})
      else drafts.delete(d.family)
      return {}
    }
    if ((body as Edit)?.revision !== catalog.revision) return invalid('STALE_REVISION')
    if (path === 'test') {
      const results = trial(catalog,body as Attempt)
      events.unshift(...results.map(r => r.event))
      return results
    }
    if (path === 'action') {
      const next = structuredClone(catalog)
      const cmd = body as Edit
      const ref = apply(next,cmd)
      if (cmd.kind === 'policy' && cmd.draft_version) {
        if (drafts.get(cmd.family)?.version !== cmd.draft_version) return invalid('STALE_REVISION')
        drafts.delete(cmd.family)
      }
      return record(next,cmd.kind,ref)
    }
    return invalid()
  }
  return <T>(path:string, body?:unknown): T => structuredClone(handle(path,structuredClone(body))) as T
}

const local = createWorkspace()
export async function request<T>(path:string, body?:unknown) { return local<T>(path,body) }
