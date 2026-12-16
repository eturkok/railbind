import { ruleStages, maxRules } from '../rules.generated.ts'
import { FlaskConical, Layers, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { GuardrailForm } from '../components/GuardrailForm.tsx'
import { InstructionEditor, InstructionSummary } from '../components/Instruction.tsx'
import { categories, categoryOf, templates } from '../policies.ts'
import { family, slug, type Instruction, labels, stages, type Draft, type Policy, type Rule } from '../domain.ts'
import { L, locale } from '../i18n.ts'
import { Head, IconBox, Modal, Select, type Controls } from '../ui.tsx'
import { RuleList } from '../components/Binding.tsx'
import { identity } from '../components/Identity.tsx'

function PolicyForm({
  ui,
  from,
  close,
  draft,
}: {
  ui: Controls
  from: Policy | null
  draft?: Draft
  close: () => void
}) {
  const [name, setName] = useState(draft?.name ?? ''),
    [id, setId] = useState(draft?.family ?? '')
  const source = draft ?? from
  const [category, setCategory] = useState(source?.category ?? (from ? categoryOf(from) : ''))
  const [instruction, write] = useState<Instruction>(source?.instruction ??
    { text: '', stages: ['input'], action: 'block' })
  const [written, enable] = useState(!source || !!source.instruction)
  const [rules, set] = useState<Rule[]>(source?.rules ?? [])
  const allowed = instruction.allow_example?.trim() || undefined
  const violation = instruction.block_example?.trim() || undefined
  const sourceId = from ? family(from.id) : id
  const next = ui.catalog.policies.filter((p) => family(p.id) === sourceId).length + 1
  const uniqueRules = new Set(rules.map(r => r.code + r.stage)).size === rules.length
  const valid = (written || rules.length > 0) && (!written || (
    instruction.text.trim().length >= 5 && instruction.stages.length > 0 && (!allowed || allowed !== violation)
  )) && uniqueRules &&
    (!category.trim() || category.trim().length >= 2)
  function edit(i: number, r: Rule) {
    set(rules.map((old, k) => (k === i ? r : old)))
  }
  async function save(e: FormEvent) {
    e.preventDefault()
    if (!from && next > 1)
      return ui.notice(
        L(
          'This ID is taken. Create a version from the existing policy.',
          'Bu kimlik kullanılıyor. Mevcut politikadan yeni sürüm oluşturun.',
        ),
        true,
      )
    const data = {
      name: from?.name ?? name, family: sourceId, rules, category: category.trim() || L('General', 'Genel'),
      instruction: written ? { ...instruction, text: instruction.text.trim(),
        allow_example: allowed, block_example: violation } : undefined,
    }
    if ((e.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'draft') {
      if (await ui.saveDraft({ ...data, version: draft?.version ?? 0 })) close()
    } else if (await ui.save({ kind: 'policy', ...data, draft_version: draft?.version })) close()
  }
  return (
    <Modal close={close} title={from ? from.name + ' · v' + next : L('New policy', 'Yeni politika')} wide>
      <form onSubmit={save}>
        {!from && !draft && !instruction.text && (
          <div className="row wrap">
            <strong>{L('Start from a template', 'Şablondan başla')}</strong>
            {templates().map(example => (
              <button type="button" key={example.name} onClick={() => {
                if (!name) { setName(example.name); setId(slug(example.name)) }
                if (!category) setCategory(example.category)
                enable(true)
                write(example.instruction)
              }}>{example.name}</button>
            ))}
          </div>
        )}
        {draft ? (
          <p className="note">
            {draft.name} · {L('Workspace draft', 'Ortak taslak')} #{draft.version}
          </p>
        ) : from ? (
          <p className="note">
            v{from.id.split('@')[1]}
            {L(
              ' is the starting version. Existing assignments stay unchanged.',
              ' üzerinden yeni bir sürüm oluşturuyorsunuz. Hedeflerin mevcut atamaları korunur.',
            )}
          </p>
        ) : (
          identity(name, id, setName, setId)
        )}
        <div className="pair">
          <label>{L('Category', 'Kategori')}
            <input list="category-options" maxLength={64} value={category}
              placeholder={L('Choose or type a new category', 'Seçin veya yeni kategori yazın')}
              onChange={e => setCategory(e.target.value)} />
            <datalist id="category-options">
              {categories(ui.catalog.policies).map(v => <option value={v} key={v} />)}
            </datalist>
          </label>
          <label className="check">
            <input type="checkbox" checked={written} onChange={e => enable(e.target.checked)} />
            {L('Natural language instruction', 'Doğal dilde talimat')}
          </label>
        </div>
        {category.trim().length === 1 && <p className="danger">
          {L('Use at least two characters for the category.', 'Kategori en az iki karakter olmalı.')}
        </p>}
        {written && <InstructionEditor value={instruction} change={write} />}
        <div className="between">
          <h3>{L('Built-in rules', 'Hazır kurallar')}</h3>
          <button
            type="button"
            className="link"
            disabled={rules.length >= maxRules}
            onClick={() => set([...rules, { code: 'INJECTION', stage: 'input', action: 'block' }])}
          >
            <Plus />
            {L('Add rule', 'Kural ekle')}
          </button>
        </div>
        <div className="rule-editor">
          {rules.map((r, i) => (
            <div className="rule-row" key={i}>
              <Select
                label={L('Rule ', 'Kural ') + (i + 1)}
                value={r.code}
                onChange={(code) =>
                  edit(i, {
                    ...r,
                    code,
                    stage: ruleStages[code].includes(r.stage) ? r.stage : ruleStages[code][0],
                  })
                }
              >
                {Object.entries(labels).map(([k, v]) => (
                  <option value={k} key={k}>
                    {v}
                  </option>
                ))}
              </Select>
              <Select
                label={L('Stage ', 'Aşama ') + (i + 1)}
                value={r.stage}
                onChange={(stage) => edit(i, { ...r, stage: stage as Rule['stage'] })}
              >
                {ruleStages[r.code].map((k) => (
                    <option value={k} key={k}>
                      {stages[k]}
                    </option>
                  ))}
              </Select>
              <Select
                label={L('Action ', 'Aksiyon ') + (i + 1)}
                value={r.action}
                onChange={(action) => edit(i, { ...r, action: action as Rule['action'] })}
              >
                <option value="block">{L('Block', 'Engelle')}</option>
                <option value="monitor">{L('Monitor', 'İzle')}</option>
              </Select>
              <button
                aria-label={L('Remove rule', 'Kuralı sil')}
                type="button"
                className="icon"
                onClick={() => set(rules.filter((_, k) => k !== i))}
              >
                <Trash2 size={16} />
              </button>
            </div>
          ))}
        </div>
        {((!written && !rules.length) || !uniqueRules) && (
          <p className="danger">
            {L(
              'Add an instruction or a rule. Use each rule only once per stage.',
              'Talimat veya kural ekleyin. Aynı kural bir aşamada yalnızca bir kez kullanılabilir.',
            )}
          </p>
        )}
        <div className="foot">
          <button type="button" onClick={close}>
            {L('Cancel', 'Vazgeç')}
          </button>
          <button value="draft" type="submit" disabled={!valid || ui.busy}>
            {L('Save draft', 'Taslağı kaydet')}
          </button>
          <button className="primary" type="submit" disabled={!valid || ui.busy}>
            v{next}
            {L(' · Save version', ' sürümünü kaydet')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function Policies({ ui }: { ui: Controls }) {
  const { catalog: c } = ui
  const [filter, selectCategory] = useState('')
  const [search, setSearch] = useState('')
  const policies = c.policies.filter(p => (!filter || categoryOf(p) === filter) &&
    [p.id, p.name, p.instruction?.text, categoryOf(p)].join(' ').toLocaleLowerCase(locale())
      .includes(search.trim().toLocaleLowerCase(locale())))
  const [editor, set] = useState<Policy | null | undefined>()
  const [selectedPolicy, compose] = useState<string>()
  const [draft, resume] = useState<Draft>()
  const [remove, confirm] = useState<Draft>()
  return (
    <>
      <Head
        title={L('Policies', 'Politikalar')}
        sub={L(
          'Write a policy in plain language, then combine it with other policies in Guardrails.',
          'Politikanızı doğal dilde yazın. Guardrail’ler sekmesinde diğer politikalarla birleştirin.',
        )}
      >
        <button className="primary" onClick={() => set(null)}>
          <Plus />
          {L('New policy', 'Yeni politika')}
        </button>
      </Head>
      {!!ui.drafts.length && (
        <section className="panel formpanel">
          <h2>{L('Workspace drafts', 'Ortak taslaklar')}</h2>
          {ui.drafts.map((d) => (
            <div className="between wrap" key={d.family}>
              <strong>
                {d.name} · #{d.version}
              </strong>
              <div className="row">
                <button
                  onClick={() => {
                    resume(d)
                    set(c.policies.find((p) => family(p.id) === d.family) ?? null)
                  }}
                >
                  {L('Continue editing', 'Düzenlemeye devam et')}
                </button>
                <button
                  className="icon"
                  aria-label={L('Delete draft', 'Taslağı sil')}
                  onClick={() => confirm(d)}
                >
                  <Trash2 />
                </button>
              </div>
            </div>
          ))}
        </section>
      )}
      {remove && (
        <Modal title={L('Delete this draft?', 'Taslak silinsin mi?')} close={() => confirm(undefined)}>
          <p>{remove.name}</p>
          <div className="foot">
            <button onClick={() => confirm(undefined)}>{L('Cancel', 'Vazgeç')}</button>
            <button
              disabled={ui.busy}
              onClick={async () => {
                if (await ui.saveDraft(remove, true)) confirm(undefined)
              }}
            >
              {L('Delete', 'Sil')}
            </button>
          </div>
        </Modal>
      )}
      <div className="policy-filters">
        <input type="search" aria-label={L('Search policies', 'Politika ara')}
          placeholder={L('Search policies and instructions', 'Politika ve talimatlarda ara')}
          value={search} onChange={e => setSearch(e.target.value)} />
        <Select value={filter} label={L('Category', 'Kategori')} onChange={selectCategory}>
          <option value="">{L('All categories', 'Tüm kategoriler')}</option>
          {categories(c.policies).map(v => <option key={v} value={v}>{v}</option>)}
        </Select>
        <button onClick={() => { setSearch(''); selectCategory('') }}>
          {L('Reset filters', 'Filtreleri temizle')}
        </button>
      </div>
      {!policies.length && <p>{L('No matching policies.', 'Eşleşen politika bulunamadı.')}</p>}
      <div className="card-grid">
        {[...policies]
          .reverse()
          .sort(
            (a, b) =>
              Number(b.id.split('@')[1]) - Number(a.id.split('@')[1]) ||
              a.name.localeCompare(b.name, locale()),
          )
          .map((p) => {
            const targets = c.targets.filter((t) => t.active.policies.includes(p.id))
            return (
              <section className="panel manage" key={p.id}>
                <div className="row">
                  <IconBox icon={Layers} />
                  <h3>{p.name}</h3>
                  <span className="tag blue">v{p.id.split('@')[1]}</span>
                </div>
                <p>
                  {p.archived && <span className="tag">{L('Archived', 'Arşivlendi')}</span>}
                  {categoryOf(p)} · 
                  {targets.length
                    ? targets.length +
                      L(targets.length === 1 ? ' active target' : ' active targets', ' hedefte etkin')
                    : L('Unassigned', 'Henüz atanmadı')}
                </p>
                {p.instruction && <InstructionSummary value={p.instruction} />}
                {!!p.rules.length && <RuleList rules={p.rules} />}
                <div className="actions wrap">
                  <button
                    className="link"
                    disabled={p.archived || !c.targets.length}
                    onClick={() => ui.lab(targets[0]?.id ?? c.targets[0].id, p.id)}
                  >
                    <FlaskConical />
                    {L('Test', 'Test et')}
                  </button>
                  {ui.session.mode !== 'offline' && <button disabled={ui.busy}
                    onClick={() => ui.save({kind:'archive', policy:p.id, archived:!p.archived})}>
                    {p.archived ? L('Restore', 'Geri yükle') : L('Archive', 'Arşivle')}
                  </button>}
                  <button disabled={p.archived} onClick={() => compose(p.id)}>
                    {L('Create guardrail', 'Guardrail oluştur')}
                  </button>
                  <button onClick={() => set(p)}>
                    <Plus />
                    {L('New version', 'Yeni sürüm')}
                  </button>
                </div>
              </section>
            )
          })}
      </div>
      {selectedPolicy && <GuardrailForm ui={ui} source={null} selectedPolicy={selectedPolicy}
        close={() => compose(undefined)} />}
      {editor !== undefined && (
        <PolicyForm
          ui={ui}
          from={editor}
          draft={draft}
          close={() => {
            set(undefined)
            resume(undefined)
          }}
        />
      )}
    </>
  )
}
