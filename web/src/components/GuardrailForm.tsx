import { useState, type FormEvent } from 'react'
import { family, type Guardrail } from '../domain.ts'
import { L } from '../i18n.ts'
import { Modal, type Controls } from '../ui.tsx'
import { PolicyDetails } from './Binding.tsx'
import { identity } from './Identity.tsx'
import { PolicyPicker } from './PolicyPicker.tsx'

export function GuardrailForm({ ui, source, close, selectedPolicy }: {
  selectedPolicy?: string
  ui: Controls
  source: Guardrail | null
  close: () => void
}) {
  const c = ui.catalog
  const [name, setName] = useState(source?.name ?? '')
  const [id, setId] = useState(source ? family(source.id) : '')
  const [policies, select] = useState(source?.policies ?? (selectedPolicy ? [selectedPolicy] : []))
  const versions = c.guardrails?.filter(g => family(g.id) === id) ?? []
  const taken = !source && versions.length > 0
  async function save(e: FormEvent) {
    e.preventDefault()
    if (await ui.save({ kind: 'guardrail', family: id, name, policies })) close()
  }
  return (
    <Modal title={source ? source.name + ' · v' + (versions.length + 1) : L('New guardrail', 'Yeni guardrail')}
      close={close} wide>
      <form onSubmit={save}>
        {!source && identity(name, id, setName, setId)}
        {taken && <p className="danger">{L('Choose a different identifier.', 'Farklı bir kimlik girin.')}</p>}
        <PolicyPicker catalog={c} ids={policies} change={select} />
        {!!policies.length && <details>
          <summary>{L('Review selected checks', 'Seçili kontrolleri incele')}</summary>
          <PolicyDetails c={c} ids={policies} />
        </details>}
        <p className="note">{L(
          'Saving pins these policy versions. Bind the guardrail to a target when you are ready to activate it.',
          'Kaydettiğinizde seçtiğiniz politika sürümleri sabitlenir. Etkinleştirmek için guardrail’i bir hedefe bağlayın.',
        )}</p>
        <div className="foot">
          <button type="button" onClick={close}>{L('Cancel', 'Vazgeç')}</button>
          <button type="submit" disabled={!policies.length || taken || ui.busy} className="primary">
            v{versions.length + 1} · {L('Save guardrail', 'Guardrail’i kaydet')}
          </button>
        </div>
      </form>
    </Modal>
  )
}
