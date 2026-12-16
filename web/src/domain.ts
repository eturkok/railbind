import { ruleLabels } from './rules.generated.ts'
import { L, locale, words } from './i18n.ts'
export type Stage = 'input' | 'context' | 'output'
export type Verdict = 'allow' | 'block' | 'error'
export type Rule = { code: string; stage: Stage; action: 'block' | 'monitor' }
export type Instruction = {
  text: string
  stages: Stage[]
  action: Rule['action']
  allow_example?: string
  block_example?: string
}
export type PolicyContent = { name: string; category?: string; instruction?: Instruction; rules: Rule[] }
export type Policy = PolicyContent & { id: string; archived?: boolean; builtin?: boolean }
export type Guardrail = { id: string; name: string; policies: string[] }
export type McpEndpoint = {
  id: string
  name: string
  url: string
  protocol: '2026-07-28' | '2025-11-25'
  timeout: number
}
export type McpServer = McpEndpoint & {
  profile: 'local' | 'mcp'
  tools: { name: string; description: string; inputSchema: Record<string, unknown> }[]
}
export type Binding = { embedding?: string; tool_guardrails?: Record<string, string>; guardrail?: string; policies: string[]; guardian: string; guarded: string }
export type Target = {
  id: string
  builtin?: boolean
  name: string
  mode: string
  enabled?: boolean
  shadow?: {guardrail:string; percent:number} | null
  active: Binding
  history: Binding[]
}
export type Model = {
  id: string
  builtin?: boolean
  name: string
  role: string
  model: string
  profile: string
  url: string
  timeout: number
  threshold?: number
  thresholds?: Record<string, number>
  label_field?: string
  score_field?: string
  label_map?: Record<string, string>
}
export type Session = {
  site?: string
  tenant: string
  production: boolean
  files: boolean
  retention: number
  mode: string
}
export type Catalog = {
  revision: number
  targets: Target[]
  policies: Policy[]
  guardrails?: Guardrail[]
  models: Model[]
  mcp_servers?: McpServer[]
  changes: { ref: string; revision: number; at: number; kind: string; request_id?: string }[]
}
export type Step = { stage: Stage | 'model' | 'embedding' | 'tool'; decision: Verdict; ms: number; codes: string[] }
export type Entry = {
  site?: string
  trace_id: string
  at: number
  target: string
  origin: string
  decision: Verdict
  reason_codes: string[]
  policy_versions: string[]
  policy_hits?: string[]
  blocking_policies?: string[]
  shadow_guardrail?: string
  shadow_decision?: Verdict
  shadow_ms?: number
  shadow_codes?: string[]
  guardrail?: string
  steps: Step[]
  ms: number
  model_called: boolean
  tool_called?: boolean
  simulation?: boolean
  tool?: string
  tokens: number | null
  guardian: string
  guarded: string
  error?: string
  monitor_error?: boolean
  sources?: number[]
  request_id?: string
  policy_scope?: 'tool' | 'route'
  variant?: 'active' | 'candidate'
  comparison_id?: string
  revision?: number
}
export type Trial = {
  target: string
  text: string
  use_source: boolean
  candidate?: Binding
  tool?: string
  sample_result?: string
  document?: string
  file_type?: 'txt' | 'pdf'
  embedding?: string
}
export type Result = { answer: string | null; event: Entry }
export type Draft = PolicyContent & { family: string; version: number }
export type Change =
  | { kind: 'route_status'; target: string; enabled: boolean }
  | { kind: 'shadow'; target: string; guardrail: string | null; percent: number }
  | { kind: 'archive'; policy: string; archived: boolean }
  | { kind: 'refresh_mcp'; server_id: string; expected_sha256: string }
  | { kind: 'mcp'; server: McpEndpoint }
  | { kind: 'batch'; targets: string[]; binding: Binding }
  | { kind: 'bind'; binding: Binding; target: string }
  | { kind: 'target'; binding: Binding; target: string; mode: string; name: string }
  | (PolicyContent & { kind: 'policy'; draft_version?: number; family: string })
  | { kind: 'guardrail'; family: string; name: string; policies: string[] }
  | { kind: 'rollback'; target: string }
  | { kind: 'model'; model: Model }

export const labels: Record<string, string> = words(ruleLabels)
export const stages = words({
  input: ['Input', 'Girdi'],
  context: ['Context', 'Bağlam'],
  tool: ['MCP tool', 'MCP aracı'],
  model: ['Model', 'Model'],
  output: ['Output', 'Çıktı'],
  embedding: ['Embedding', 'Vektörleştirme'],
})
export const verdicts = words({
  allow: ['Allowed', 'İzin verildi'],
  block: ['Blocked', 'Engellendi'],
  error: ['Error', 'Hata'],
})
export const sources: Record<string, string> = words({
  playground: ['Playground', 'Playground'],
  sample: ['Sample traffic', 'Örnek trafik'],
  mcp: ['MCP gateway', 'MCP geçidi'],
  proxy: ['Proxy', 'Proxy'],
  evaluate: ['Decision API', 'Karar API’si'],
})
export const actions: Record<string, string> = words({
  guardrail: ['Guardrail version saved', 'Guardrail sürümü kaydedildi'],
  policy: ['Policy version saved', 'Politika sürümü kaydedildi'],
  mcp: ['MCP server registered', 'MCP sunucusu eklendi'],
  model: ['Model registered', 'Model eklendi'],
  target: ['Target created', 'Hedef oluşturuldu'],
  bind: ['Assignment changed', 'Atama değişti'],
  batch: ['Assignments changed', 'Toplu atama değişti'],
  promote: ['Guardrail promoted', 'Guardrail aktarıldı'],
  shadow: ['Shadow comparison changed', 'Gölge karşılaştırması değişti'],
  archive: ['Policy archive changed', 'Politika arşivi değişti'],
  route_status: ['Route status changed', 'Rota durumu değişti'],
  refresh_mcp: ['MCP schema updated', 'MCP şeması güncellendi'],
  rollback: ['Assignment restored', 'Atama geri alındı'],
})
const builtins: Record<string, string> = words({
  'operations-tools': ['Operations tools', 'Operasyon araçları'],
  'staff-chat': ['Employee assistant', 'Çalışan asistanı'],
  'procedure-search': ['Procedure search', 'Prosedür arama'],
  'local-app': ['Local application', 'Yerel uygulama'],
  'assistant-demo': ['Local assistant', 'Yerel asistan'],
  'guardian-demo': ['Local guardian', 'Yerel karar modeli'],
  'embedding-demo': ['Local vector model', 'Yerel vektör modeli'],
  base: ['Base protection', 'Temel koruma'],
  document: ['Document assurance', 'Belge güvencesi'],
  privacy: ['Data privacy', 'Veri gizliliği'],
})
export function localizedCatalog(c: Catalog): Catalog {
  const display = <T extends { id: string; builtin?: boolean; name: string }>(v: T): T => {
    const id = family(v.id)
    return v.builtin && Object.hasOwn(builtins, id) ? { ...v, name: builtins[id] } : v
  }
  return {
    ...c,
    policies: c.policies.map(display),
    targets: c.targets.map(display),
    models: c.models.map(display),
  }
}
export const number = (n: number) => n.toLocaleString(locale(), { maximumFractionDigits: 2 })
export const clock = (at: number) => new Date(at).toLocaleTimeString(locale(), { hourCycle: 'h23' })
export const date = (at: number) =>
  new Date(at).toLocaleDateString(locale(), { day: '2-digit', month: 'short' })
export const title = (c: Catalog, id: string) =>
  (c.policies.find((p) => p.id === id)?.name ?? id) + ' v' + id.split('@')[1]
export const family = (id: string) => id.split('@')[0]
export const slug = (value: string) =>
  value
    .toLocaleLowerCase(locale())
    .replace(/ı/g, 'i')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48)
export function merge(c: Catalog, ids: string[]) {
  const out = new Map<string, Rule>(),
    seen = new Set<string>()
  for (const id of ids) {
    if (seen.has(family(id)))
      throw Error(L('Choose one version per policy.', 'Her politika için bir sürüm seçin.'))
    seen.add(family(id))
    const policy = c.policies.find((p) => p.id === id)
    if (!policy) throw Error(L('Unknown policy.', 'Politika bulunamadı.'))
    for (const r of policy.rules) {
      const key = r.stage + r.code
      if (!out.has(key) || r.action === 'block') out.set(key, r)
    }
  }
  return [...out.values()]
}
