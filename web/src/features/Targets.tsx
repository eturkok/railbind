import { ArrowRight, ArrowUpRight, Plus, RotateCcw, SlidersHorizontal } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { RouteOperations } from '../components/RouteOperations.tsx'
import { TargetIcon } from '../components/Decisions.tsx'
import { mcpIssue, newMcpBinding } from '../mcp.ts'
import { chooseGuardrail, incompatibleGuardian, sameBinding } from '../policies.ts'
import { type Target, type Guardrail } from '../domain.ts'
import { L, modeName } from '../i18n.ts'
import { Empty, Head, Modal, Select, type Controls } from '../ui.tsx'
import { BindingEditor, BindingText, PolicyDetails } from '../components/Binding.tsx'
import { identity } from '../components/Identity.tsx'

export function TargetForm({ ui, t: initial, close, guardrail, mcp = false }: {
  ui: Controls
  t: Target | null
  close: () => void
  guardrail?: Guardrail
  mcp?: boolean
}) {
  const [t, selectTarget] = useState(initial)
  const [name, setName] = useState(''),
    [id, setId] = useState(''),
    [mode, setMode] = useState(initial?.mode ?? (mcp ? 'MCP' : guardrail ? 'AI Gateway' : 'Proxy'))
  function initialBinding(target: Target | null, kind = mode) {
    const base = target?.active ??
      (kind === 'MCP' ? newMcpBinding(ui.catalog) : ui.catalog.targets.find(item => item.mode !== 'MCP')?.active ?? {
        guardian: ui.catalog.models.find((m) => m.role === 'Guardian')?.id ?? '',
        guarded: ui.catalog.models.find((m) => m.role === 'Guarded')?.id ?? '',
        policies: ['base@1'],
      })
    return guardrail ? chooseGuardrail(ui.catalog, base, guardrail.id) : base
  }
  const [binding, change] = useState(() => initialBinding(initial))
  const [review, confirm] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!review) {
      confirm(true)
      return
    }
    if (
      await ui.save(
        t ? { kind: 'bind', binding, target: t.id } : { kind: 'target', binding, target: id, name, mode },
      )
    )
      close()
  }
  return (
    <Modal
      title={
        review
          ? L('Assignment preview', 'Atama önizlemesi')
          : guardrail && mcp ? L('Bind to MCP', 'MCP’ye bağla')
          : guardrail ? L('Bind to LLM', 'LLM’e bağla') : t
            ? t.name + L(' · Edit assignment', ' · Atamayı düzenle')
            : L('New target', 'Yeni hedef')
      }
      close={close}
    >
      <form onSubmit={submit}>
        {review ? (
          <>
            <p className="note">
              {L('Target · ', 'Bu işlem yalnızca ')}
              <strong>{t?.name ?? name}</strong>
              {L(' · Check the changes below.', ' hedefini değiştirir. Aşağıdaki atamayı kontrol edin.')}
            </p>
            {t && (
              <div>
                <h4>{L('Previous assignment', 'Önceki atama')}</h4>
                <BindingText c={ui.catalog} b={t.active} />
              </div>
            )}
            <div>
              <h4>{L('New assignment', 'Yeni atama')}</h4>
              <BindingText c={ui.catalog} b={binding} />
            </div>
            <PolicyDetails c={ui.catalog} ids={binding.policies} />
          </>
        ) : (
          <>
            {guardrail && <label>{L('Target route', 'Hedef rota')}
              <Select label={L('Target route', 'Hedef rota')} value={t?.id ?? ''} onChange={id => {
                const target = ui.catalog.targets.find(item => item.id === id) ?? null
                selectTarget(target)
                change(initialBinding(target))
              }}>
                <option value="">{L('Create new target', 'Yeni hedef oluştur')}</option>
                {ui.catalog.targets.filter(item => (item.mode === 'MCP') === mcp).map(item => <option key={item.id} value={item.id}>{item.name} · {item.id}</option>)}
              </Select>
            </label>}
            {!t && (
              <>
                {identity(name, id, setName, setId)}
                {!mcp && <label>
                  {L('Connection type', 'Bağlantı biçimi')}
                  <Select label={L('Connection type', 'Bağlantı biçimi')} value={mode} onChange={next => {
                    if ((next === 'MCP') !== (mode === 'MCP')) change(initialBinding(null, next))
                    setMode(next)
                  }}>
                    {['AI Gateway', 'Proxy', 'Karar API’si', ...(guardrail ? [] : ['MCP'])].map((v) => (
                      <option key={v} value={v}>
                        {modeName(v)}
                      </option>
                    ))}
                  </Select>
                </label>}
              </>
            )}
            {binding.tool_guardrails && <code>/v1/mcp/{t?.id || id || '…'}</code>}
            <BindingEditor catalog={ui.catalog} value={binding} change={change} details />
          </>
        )}
        <div className="foot">
          <button type="button" onClick={() => (review ? confirm(false) : close())}>
            {review ? L('Back', 'Geri') : L('Cancel', 'Vazgeç')}
          </button>
          <button
            className="primary"
            disabled={
              ui.busy ||
              incompatibleGuardian(ui.catalog, binding) || !!mcpIssue(ui.catalog, binding) ||
              !binding.guardian ||
              !binding.guarded ||
              !binding.policies.length ||
              (!!t && sameBinding(t.active, binding))
            }
          >
            {review
              ? L('Apply assignment', 'Atamayı uygula')
              : L('Preview', 'Önizle')}
            <ArrowRight />
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function Targets({ ui }: { ui: Controls }) {
  const { catalog: c } = ui
  const [batch, group] = useState(false)
  const [editor, set] = useState<Target | null | undefined>(),
    [back, roll] = useState<Target>()
  return (
    <>
      <Head
        title={L('Targets', 'Hedefler')}
        sub={L(
          'Manage LLM routes, MCP tools and guardrail versions.',
          'LLM rotalarını, MCP araçlarını ve guardrail sürümlerini yönetin.',
        )}
      >
        {c.targets.length > 1 && (
          <button onClick={() => group(true)}>{L('Bulk assignment', 'Toplu atama')}</button>
        )}
        <button className="primary" onClick={() => set(null)}>
          <Plus />
          {L('New target', 'Yeni hedef')}
        </button>
      </Head>
      {batch && <BatchForm ui={ui} close={() => group(false)} />}
      {!c.targets.length && (
        <section className="panel">
          <Empty title={L('No active targets', 'Etkin hedef yok')}>
            <p>
              {L(
                'Register a Guardian and an LLM or MCP server, then create a target.',
                'Önce Guardian ve bir LLM veya MCP sunucusu kaydedin, ardından hedef oluşturun.',
              )}
            </p>
          </Empty>
        </section>
      )}
      <div className="stack">
        {c.targets.map((t) => (
          <section className="panel target" key={t.id}>
            <div className="row">
              <TargetIcon t={t} />
              <div>
                <h3>{t.name}</h3>
                <p className="help">
                  {modeName(t.mode)} · <code>{t.mode === 'MCP' && '/v1/mcp/'}{t.id}</code>
                </p>
              </div>
            </div>
            <BindingText c={c} b={t.active} />
            <div className="row wrap">
              <RouteOperations ui={ui} target={t} />
              {!!t.history.length && (
                <button
                  className="icon"
                  title={L('Roll back', 'Geri al')}
                  aria-label={L('Roll back', 'Geri al')}
                  onClick={() => roll(t)}
                >
                  <RotateCcw />
                </button>
              )}
              <button onClick={() => ui.lab(t.id)}>
                {L('Test', 'Test et')}
                <ArrowUpRight />
              </button>
              <button onClick={() => set(t)}>
                <SlidersHorizontal />
                {L('Edit', 'Düzenle')}
              </button>
            </div>
          </section>
        ))}
      </div>
      {editor !== undefined && <TargetForm ui={ui} t={editor} close={() => set(undefined)} />}
      {back && (
        <Modal close={() => roll(undefined)} title={L('Restore previous assignment', 'Önceki atamaya dön')}>
          <p>
            {back.name}
            {L(
              ' will return to these policies and models.',
              ' için aşağıdaki politika ve modeller yeniden etkinleşecek.',
            )}
          </p>
          <BindingText c={c} b={back.history.at(-1)!} />
          <div className="foot">
            <button onClick={() => roll(undefined)}>{L('Cancel', 'Vazgeç')}</button>
            <button
              className="primary"
              disabled={ui.busy}
              onClick={async () => {
                if (await ui.save({ kind: 'rollback', target: back.id })) roll(undefined)
              }}
            >
              {L('Roll back', 'Geri al')}
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}

function BatchForm({ ui, close }: { ui: Controls; close: () => void }) {
  const c = ui.catalog
  const [selected, pick] = useState<string[]>([])
  const [binding, change] = useState(c.targets[0].active)
  const compatible = c.targets.filter(item => (item.mode === 'MCP') === !!binding.tool_guardrails)
  const [preview, show] = useState(false)
  return (
    <Modal title={L('Bulk assignment', 'Toplu atama')} close={close}>
      {preview ? (
        <>
          {selected.map((id) => {
            const target = c.targets.find((t) => t.id === id)!
            return (
              <div key={id} className="stack-sm">
                <h3>{target.name}</h3>
                <BindingText c={c} b={target.active} />
                <ArrowRight />
                <BindingText c={c} b={binding} />
                <PolicyDetails c={c} ids={binding.policies} />
              </div>
            )
          })}
        </>
      ) : (
        <>
          {compatible.length !== c.targets.length && <Select label={L('Target type','Hedef türü')}
            value={binding.tool_guardrails ? 'MCP' : 'LLM'} onChange={v => {
              pick([])
              change(c.targets.find(item => (item.mode === 'MCP') === (v === 'MCP'))!.active)
            }}>
            <option>LLM</option><option>MCP</option>
          </Select>}
          <div className="checks">
            {compatible.map((t) => (
              <div key={t.id}>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={selected.includes(t.id)}
                    onChange={() =>
                      pick(
                        selected.includes(t.id) ? selected.filter((k) => k !== t.id) : [...selected, t.id],
                      )
                    }
                  />
                  {t.name}
                </label>
              </div>
            ))}
          </div>
          <BindingEditor catalog={c} value={binding} change={change} />
        </>
      )}
      <div className="foot">
        <button onClick={() => (preview ? show(false) : close())}>
          {preview ? L('Back', 'Geri') : L('Cancel', 'Vazgeç')}
        </button>
        <button
          className="primary"
          disabled={!!mcpIssue(c, binding) || incompatibleGuardian(c, binding) || selected.length < 2 || !binding.policies.length || ui.busy}
          onClick={async () => {
            if (!preview) return show(true)
            if (await ui.save({ kind: 'batch', targets: selected, binding })) close()
          }}
        >
          {!preview
            ? L('Preview', 'Önizle')
            : L('Apply to selected', 'Seçilenlere uygula')}
        </button>
      </div>
    </Modal>
  )
}
