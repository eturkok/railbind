import { stages, type Instruction, type Stage } from '../domain.ts'
import { L } from '../i18n.ts'
import { Select } from '../ui.tsx'

export function InstructionEditor({ value, change }: {
  value: Instruction
  change: (next: Instruction) => void
}) {
  const update = (fields: Partial<Instruction>) => change({ ...value, ...fields })
  const conflict = value.allow_example?.trim() && value.allow_example.trim() === value.block_example?.trim()
  return (
    <div className="instruction-editor">
      <label>
        {L('Instruction for the Guardian', 'Guardian için talimat')}
        <textarea
          rows={4} required minLength={5} maxLength={2000} value={value.text}
          placeholder={L('Describe what to flag, then state the exceptions.',
            'Hangi durumun ihlal sayılacağını ve istisnaları yazın.')}
          onChange={e => update({ text: e.target.value })}
        />
      </label>
      <div className="between wrap">
        <div className="stack-sm">
          <h4>{L('Apply to', 'Kontrol aşaması')}</h4>
          <div className="row wrap">
            {(['input','context','output'] as Stage[]).map(stage =>
              <label className="check" key={stage}>
                <input type="checkbox" checked={value.stages.includes(stage)}
                  onChange={e => update({ stages: e.target.checked ? [...value.stages, stage] :
                    value.stages.filter(v => v !== stage) })} />
                {stages[stage]}
              </label>)}
          </div>
        </div>
        <label>{L('On violation', 'İhlal durumunda')}
          <Select value={value.action} label={L('On violation', 'İhlal durumunda')}
            onChange={action => update({ action: action as Instruction['action'] })}>
            <option value="block">{L('Block', 'Engelle')}</option>
            <option value="monitor">{L('Monitor only', 'Yalnızca izle')}</option>
          </Select>
        </label>
      </div>
      {!value.stages.length && <p className="danger">{L('Choose a stage.', 'Bir aşama seçin.')}</p>}
      <div className="pair">
        <label>{L('Allowed example (optional)', 'İzin verilen örnek (isteğe bağlı)')}
          <input value={value.allow_example ?? ''} maxLength={500}
            onChange={e => update({ allow_example: e.target.value })} />
        </label>
        <label>{L('Violation example (optional)', 'İhlal örneği (isteğe bağlı)')}
          <input value={value.block_example ?? ''} maxLength={500}
            onChange={e => update({ block_example: e.target.value })} />
        </label>
      </div>
      {conflict && <p className="danger">{L('Provide two different examples.', 'İki farklı örnek girin.')}</p>}
      <p className="help">{L(
        'Use fictional data. The Guardian receives the instruction and examples. Local mode only checks exact examples. Use Structured chat for free text.',
        'Kurgusal veri kullanın. Talimat ve örnekler Guardian’a iletilir. Yerel mod birebir örnekleri kontrol eder. Serbest metin için Yapılandırılmış sohbet seçin.',
      )}</p>
    </div>
  )
}

export function InstructionSummary({ value }: { value: Instruction }) {
  return (
    <div className="instruction-summary">
      <div className="row wrap">
        <strong>{value.stages.map(stage => stages[stage]).join(' · ')}</strong>
        <span className={'tag ' + (value.action === 'block' ? 'neutral' : 'purple')}>
          {value.action === 'block' ? L('Block', 'Engelle') : L('Monitor', 'İzle')}
        </span>
      </div>
      <p>{value.text}</p>
      {(value.allow_example || value.block_example) && <details>
        <summary>{L('Examples', 'Örnekler')}</summary>
        {value.allow_example && <p>{L('Allowed', 'Uygun')} · {value.allow_example}</p>}
        {value.block_example && <p>{L('Violation', 'İhlal')} · {value.block_example}</p>}
      </details>}
    </div>
  )
}
