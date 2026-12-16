import { merge, type Binding, type Catalog } from './domain.ts'
import { chooseGuardrail } from './policies.ts'
import { L } from './i18n.ts'

export function protectedName(c: Catalog, b: Binding) {
  const items = b.tool_guardrails ? c.mcp_servers : c.models
  return items?.find(m => m.id === b.guarded)?.name ?? b.guarded
}

export function toolBinding(c: Catalog, b: Binding, tool?: string) {
  const overrides = b.tool_guardrails
  return tool && overrides && Object.hasOwn(overrides, tool)
    ? chooseGuardrail(c, b, overrides[tool]) : b
}

export function mcpIssue(c: Catalog, b: Binding): string {
  if (!b.tool_guardrails) return ''
  const server = c.mcp_servers?.find(s => s.id === b.guarded)
  if (!server) return 'UNKNOWN_MCP'
  const groups = [b.policies]
  for (const [tool, ref] of Object.entries(b.tool_guardrails)) {
    if (!server.tools.some(t => t.name === tool)) return 'UNKNOWN_TOOL'
    const chosen = c.guardrails?.find(g => g.id === ref)
    if (!chosen) return 'UNKNOWN_GUARDRAIL'
    groups.push(chosen.policies)
  }
  if (groups.some(ids => merge(c, ids).some(r => ['UNSUPPORTED_ANSWER', 'SOURCE_REQUIRED'].includes(r.code))))
    return 'MCP_DOCUMENT_RULE'
  return ''
}

export function newMcpBinding(c: Catalog): Binding {
  return {
    guardian: c.models.find(m => m.role === 'Guardian')?.id ?? '',
    guarded: c.mcp_servers?.[0]?.id ?? '',
    tool_guardrails: {},
    policies: ['base@1'],
  }
}

export function defaultArguments(name: string) {
  return name === 'search_documents' ? JSON.stringify({ query: L('Application status', 'Başvuru durumu') }, null, 2)
    : name === 'get_status' ? JSON.stringify({ reference: 'DEMO-42' }, null, 2) : '{}'
}

export function parseArguments(text: string) {
  try {
    const args = JSON.parse(text)
    if (args && typeof args === 'object' && !Array.isArray(args)) return args as Record<string, unknown>
  } catch { /* The editor keeps incomplete input intact while typing. */ }
  return null
}
