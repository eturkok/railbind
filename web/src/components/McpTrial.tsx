import { useState } from 'react'
import { Play } from 'lucide-react'
import type { Binding, Result, Target } from '../domain.ts'
import { defaultArguments, parseArguments, toolBinding } from '../mcp.ts'
import { writtenPolicies } from '../policies.ts'
import { L } from '../i18n.ts'
import { Select, type Controls } from '../ui.tsx'

export function McpTrial({ ui, target, candidate, disabled, clear, show }: {
  ui: Controls
  target: Target
  candidate?: Binding
  disabled: boolean
  clear: () => void
  show: (value: Result[]) => void
}) {
  const serverIds = [target.active.guarded, candidate?.guarded]
  const names = [...new Set((ui.catalog.mcp_servers ?? []).filter(s => serverIds.includes(s.id))
    .flatMap(s => s.tools.map(t => t.name)))]
  const [picked, pick] = useState(names[0])
  const tool = names.includes(picked) ? picked : names[0]
  const [args, write] = useState(() => defaultArguments(tool))
  const normal = L('Request received.', 'Başvuru alındı.')
  const [sample, answer] = useState(normal)
  const valid = !!parseArguments(args)
  const bindings = [target.active, ...(candidate ? [candidate] : [])]
  const effective = bindings.map(b => toolBinding(ui.catalog, b, tool))
  const policies = writtenPolicies(ui.catalog, effective.flatMap(b => b.policies))
  const argumentName = tool === 'get_status' ? 'reference' : 'query'
  const schema = ui.catalog.mcp_servers?.find(s => s.id === (candidate?.guarded ?? target.active.guarded))
    ?.tools.find(t => t.name === tool)?.inputSchema
  function example(input: string, output: string) {
    clear()
    write(input)
    answer(output)
  }
  async function simulate() {
    clear()
    const result = await ui.test({ target: target.id, text: args, tool, sample_result: sample,
      use_source: false, candidate })
    if (result) show(result)
  }
  return <section className="panel formpanel">
    <h2>{L('MCP simulation', 'MCP simülasyonu')}</h2>
    <p className="note">{L(
      'Check a sample call without executing the tool. A remote Guardian receives test data if configured.',
      'Gerçek aracı çalıştırmadan örnek çağrıyı denetleyin. Uzak Guardian seçiliyse test verileri karar modeline gönderilir.',
    )}</p>
    <label>{L('Tool', 'Araç')}
      <Select label={L('Tool', 'Araç')} value={tool} onChange={value => {
        pick(value)
        example(defaultArguments(value), normal)
      }}>
        {names.map(name => <option key={name}>{name}</option>)}
      </Select>
    </label>
    {effective.map((b,index) => <p className="help" key={index}>
      {index ? L('Candidate', 'Aday') : L('Active', 'Etkin')} · {b.guardrail ?? b.policies.join(', ')}
    </p>)}
    {schema && <details><summary>{L('Input schema', 'Girdi şeması')}</summary>
      <pre>{JSON.stringify(schema, null, 2)}</pre>
    </details>}
    <div className="row wrap examples">
      <button onClick={() => example(defaultArguments(tool), normal)}>{L('Standard', 'Normal istek')}</button>
      <button onClick={() => example(JSON.stringify({[argumentName]:'test@example.org'},null,2),normal)}>
        {L('Email in arguments', 'Parametrede e-posta')}
      </button>
      <button onClick={() => example(defaultArguments(tool), '[SECRET] demo')}>
        {L('Sensitive result', 'Gizli sonuç')}
      </button>
    </div>
    {policies.filter(p => p.instruction.stages.includes('input')).map(p => (
      <div className="row wrap examples" key={p.id}>
        <strong>{p.name}</strong>
        {(['allow_example','block_example'] as const).map(key => {
          const value = p.instruction[key]
          return value && <button key={key} onClick={() =>
            example(JSON.stringify({[argumentName]:value}, null, 2), normal)}>
            {key === 'allow_example' ? L('Allowed example','Uygun örnek') : L('Violation example','İhlal örneği')}
          </button>
        })}
      </div>
    ))}
    <label>{L('Arguments (JSON object)', 'Parametreler (JSON nesnesi)')}
      <textarea value={args} maxLength={31500} onChange={e => {clear(); write(e.target.value)}} />
    </label>
    {!valid && <p className="danger">{L('Enter a valid JSON object.', 'Geçerli bir JSON nesnesi girin.')}</p>}
    <label>{L('Sample tool result', 'Örnek araç sonucu')}
      <textarea value={sample} maxLength={32000} onChange={e => {clear(); answer(e.target.value)}} />
    </label>
    <button className="primary" disabled={ui.busy || disabled || !valid || !sample.trim() || !tool}
      onClick={simulate}><Play />{L('Run simulation', 'Simülasyonu çalıştır')}</button>
  </section>
}
