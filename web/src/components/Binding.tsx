import {
  labels,
  merge,
  stages,
  title,
  type Binding,
  type Catalog,
  type Rule,
} from '../domain.ts'
import { InstructionSummary } from './Instruction.tsx'
import { ServerPicker, ToolPicker } from './ToolPicker.tsx'
import { protectedName } from '../mcp.ts'
import { PolicyPicker } from './PolicyPicker.tsx'
import { chooseGuardrail, incompatibleGuardian, writtenPolicies } from '../policies.ts'
import { L } from '../i18n.ts'
import { Select } from '../ui.tsx'

function ModelPicker({
  role,
  c,
  value,
  change,
}: {
  role: string
  c: Catalog
  value: string
  change: (m: string) => void
}) {
  return (
    <label>
      {role === 'Guardian' ? L('Guardian · judge', 'Guardian · karar modeli') :
        L('Guarded · protected LLM', 'Guarded · korunan LLM')}
      <Select label={role} value={value} onChange={change}>
        {c.models
          .filter((m) => m.role === role)
          .map((m) => (
            <option key={m.id} value={m.id}>
              {m.name} · {m.profile}
            </option>
          ))}
      </Select>
    </label>
  )
}

export function BindingEditor({
  catalog: c,
  value: b,
  change,
  details = false,
}: {
  catalog: Catalog
  value: Binding
  change: (b: Binding) => void
  details?: boolean
}) {
  const rules = merge(c, b.policies)
  const written = writtenPolicies(c, b.policies)
  const local = c.models.find(m => m.id === b.guardian)?.profile === 'local'
  const count = b.policies.reduce((n, id) => n + c.policies.find((p) => p.id === id)!.rules.length, 0)
  return (
    <>
      <div className="pair">
        <ModelPicker
          role="Guardian"
          c={c}
          value={b.guardian}
          change={(guardian) => change({ ...b, guardian })}
        />
        {b.tool_guardrails ? <ServerPicker c={c} b={b} change={change} /> : <ModelPicker
          role="Guarded"
          c={c}
          value={b.guarded}
          change={(guarded) => change({ ...b, guarded })}
        />}
      </div>
      {!b.tool_guardrails && (b.embedding || c.models.some(m => m.profile === 'embedding')) && <label>
        {L('Runtime document retrieval', 'Canlı belge sorgulama')}
        <Select label={L('Embedding model', 'Vektör modeli')} value={b.embedding ?? ''}
          onChange={id => change({...b, embedding: id || undefined})}>
          <option value="">{L('Disabled', 'Kapalı')}</option>
          {c.models.filter(m => m.profile === 'embedding').map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
        </Select>
        {b.embedding && <span className="help">{L('Requires a scanning worker and a blocking missing-source rule.',
          'Tarama servisi ve eksik kaynağı engelleyen bir kural gerekir.')}</span>}
      </label>}
      {!!c.guardrails?.length && <label>{b.tool_guardrails ? L('Default guardrail', 'Varsayılan guardrail') : 'Guardrail'}
        <Select label="Guardrail" value={b.guardrail ?? ''}
          onChange={id => change(chooseGuardrail(c, b, id))}>
          <option value="">{L('Custom selection', 'Özel seçim')}</option>
          {c.guardrails.map(g => <option key={g.id} value={g.id}>{g.name} · v{g.id.split('@')[1]}</option>)}
        </Select>
      </label>}
      {b.guardrail ? (
        <div className="row wrap">{b.policies.map(id =>
          <span key={id} className="tag blue">{title(c,id)}</span>)}</div>
      ) : <PolicyPicker catalog={c} ids={b.policies} change={policies => change({ ...b, policies })} />}
      {b.tool_guardrails && <ToolPicker c={c} b={b} change={change} />}
      {incompatibleGuardian(c, b) && <p className="danger">{L(
        'Choose a Structured chat Guardian for written policies.',
        'Yazılı politikalar için Yapılandırılmış sohbet destekli bir Guardian seçin.')}</p>}
      {!!written.length && local && <p className="note">{L(
        'Local mode checks exact examples only. Use Structured chat for free text.',
        'Yerel mod yalnızca birebir örnekleri kontrol eder. Serbest metin için Yapılandırılmış sohbet seçin.')}</p>}
      {!b.policies.length ? (
        <p className="danger">{L('Select at least one policy.', 'En az bir politika seçin.')}</p>
      ) : (
        <details open={details}>
          <summary>
            {rules.length + written.length}
            {L(' effective checks', ' etkin kontrol')}
            {count > rules.length
              ? ' · ' + (count - rules.length) + L(' duplicates merged', ' tekrar birleştirildi')
              : ''}
          </summary>
          <PolicyDetails c={c} ids={b.policies} />
          {count > rules.length && (
            <p className="help">
              {L(
                'Block takes precedence when rules overlap at the same stage.',
                'Aynı aşamadaki ortak kurallarda engelleme önceliklidir.',
              )}
            </p>
          )}
        </details>
      )}
    </>
  )
}

export function PolicyDetails({ c, ids }: { c: Catalog; ids: string[] }) {
  const rules = merge(c, ids)
  return (
    <div className="stack-sm">
      {writtenPolicies(c, ids).map(p => <div key={p.id}>
        <h4>{title(c,p.id)}</h4>
        <InstructionSummary value={p.instruction} />
      </div>)}
      {!!rules.length && <RuleList rules={rules} />}
    </div>
  )
}

export function RuleList({ rules }: { rules: Rule[] }) {
  return (
    <div className="rule-list">
      {rules.map((r) => (
        <div key={r.stage + r.code}>
          <span>{stages[r.stage]}</span>
          <strong>{labels[r.code]}</strong>
          <small className={'tag ' + (r.action === 'monitor' ? 'purple' : 'neutral')}>
            {r.action === 'block' ? L('Block', 'Engelle') : L('Monitor', 'İzle')}
          </small>
        </div>
      ))}
    </div>
  )
}

export function BindingText({ c, b }: { c: Catalog; b: Binding }) {
  return (
    <div className="stack-sm">
      {b.guardrail && <strong>{c.guardrails?.find(g => g.id === b.guardrail)?.name}
        {' · v'}{b.guardrail.split('@')[1]}</strong>}
      <div className="row wrap">
        {b.policies.map((id) => (
          <span className="tag blue" key={id}>
            {title(c, id)}
          </span>
        ))}
      </div>
      <p className="help">
        {c.models.find(m => m.id === b.guardian)?.name} → {b.tool_guardrails && 'MCP · '}{protectedName(c,b)}
      </p>
      {b.tool_guardrails && <div className="row wrap">
        <span className="help">{L('Default for all other tools', 'Diğer araçlarda varsayılan')}</span>
        {Object.entries(b.tool_guardrails).map(([name, ref]) =>
          <code key={name} className="tag neutral">{name} → {ref}</code>)}
      </div>}
    </div>
  )
}
