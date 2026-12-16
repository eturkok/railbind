import { L } from '../i18n.ts'
import { Select } from '../ui.tsx'
import type { Binding, Catalog } from '../domain.ts'
import { mcpIssue } from '../mcp.ts'
import { explanation } from '../api.ts'

type Editor = { c: Catalog; b: Binding; change: (b: Binding) => void }

export function ServerPicker({ c, b, change }: Editor) {
  return <label>{L('MCP server', 'MCP sunucusu')}
    <Select label={L('MCP server', 'MCP sunucusu')} value={b.guarded}
      onChange={guarded => change({ ...b, guarded, tool_guardrails: {} })}>
      {c.mcp_servers?.map(s => <option key={s.id} value={s.id}>{s.name} · {s.id}</option>)}
    </Select>
  </label>
}

export function ToolPicker({ c, b, change }: Editor) {
  const server = c.mcp_servers?.find(s => s.id === b.guarded)
  const selected = b.tool_guardrails ?? {}
  const issue = mcpIssue(c, b)
  function assign(tool: string, version: string) {
    const next = { ...selected, [tool]: version }
    if (!version) delete next[tool]
    change({ ...b, tool_guardrails: next })
  }
  return <div className="stack-sm">
    <div className="between wrap">
      <strong>{L('Guardrail by tool', 'Araca göre guardrail')}</strong>
      {!!Object.keys(selected).length && <button type="button" className="link"
        onClick={() => change({ ...b, tool_guardrails: {} })}>
        {L('Reset to route default', 'Rota varsayılanına dön')}
      </button>}
    </div>
    <p className="help">{L(
      'The MCP gateway controls access. Each tool uses the route default unless you choose another guardrail.',
      'Erişimi MCP gateway yönetir. Farklı bir guardrail seçmediğiniz araçlar rotanın varsayılan denetiminden geçer.',
    )}</p>
    {server && <div className="checks policy-picker">
      {server.tools.map(tool => <div className="pair tool-override" key={tool.name}>
        <code>{tool.name}</code>
        <Select label={tool.name + ' guardrail'} value={Object.hasOwn(selected, tool.name) ? selected[tool.name] : ''}
          onChange={value => assign(tool.name, value)}>
          <option value="">{L('Route default', 'Rota varsayılanı')}</option>
          {c.guardrails?.map(g => <option key={g.id} value={g.id}>{g.name} · v{g.id.split('@')[1]}</option>)}
        </Select>
      </div>)}
    </div>}
    {issue && <p className="danger">{explanation(Error(issue))}</p>}
  </div>
}
