import { FlaskConical, Link2, Plus, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { PolicyDetails } from '../components/Binding.tsx'
import { GuardrailForm } from '../components/GuardrailForm.tsx'
import { protectedName } from '../mcp.ts'
import { title, type Guardrail } from '../domain.ts'
import { L } from '../i18n.ts'
import { Empty, Head, IconBox, type Controls } from '../ui.tsx'
import { TargetForm } from './Targets.tsx'

export function Guardrails({ ui }: { ui: Controls }) {
  const c = ui.catalog
  const [editor, edit] = useState<Guardrail | null>()
  const [binding, bind] = useState<{ guardrail: Guardrail; mcp: boolean }>()
  const mcpReady = !!c.mcp_servers?.length && c.models.some(m => m.role === 'Guardian')
  const ready = ['Guarded', 'Guardian'].every(role => c.models.some(m => m.role === role))
  return (
    <>
      <Head title={L('Guardrails', 'Guardrail’ler')} sub={L(
        'Combine policy versions by category. Reuse the same guardrail for LLMs and MCP tools.',
        'Kategorilere göre politika sürümlerini seçin. Aynı guardrail’i LLM’lere ve MCP araçlarına bağlayın.',
      )}>
        <button className="primary" onClick={() => edit(null)}>
          <Plus />{L('New guardrail', 'Yeni guardrail')}
        </button>
      </Head>
      {!ready && !mcpReady && <p className="note">{L(
        'Register a Guardian, then a Guarded LLM or an MCP server.',
        'Önce Guardian, ardından bir Guarded LLM veya MCP sunucusu ekleyin.',
      )}</p>}
      {!c.guardrails?.length && <section className="panel">
        <Empty title={L('Create your first guardrail', 'İlk guardrail’inizi oluşturun')}>
          <p>{L(
            'Choose New guardrail, give it a name and select policies. For example, combine Base protection and Data privacy for an employee assistant.',
            'Yeni guardrail’e tıklayın, ad verin ve politikaları seçin. Çalışan asistanı için Temel koruma ile Veri gizliliği politikalarını birleştirebilirsiniz.',
          )}</p>
        </Empty>
      </section>}
      <div className="card-grid">
        {[...(c.guardrails ?? [])].reverse().map(g => {
          const targets = c.targets.filter(t => t.active.guardrail === g.id ||
            Object.values(t.active.tool_guardrails ?? {}).includes(g.id))
          return (
            <section className="panel manage" key={g.id}>
              <div className="row">
                <IconBox icon={ShieldCheck} />
                <h3>{g.name}</h3>
                <span className="tag blue">v{g.id.split('@')[1]}</span>
              </div>
              <div className="row wrap">
                {g.policies.map(id => <span key={id} className="tag blue">{title(c,id)}</span>)}
              </div>
              <details>
                <summary>{L('Policy details', 'Politika ayrıntıları')}</summary>
                <PolicyDetails c={c} ids={g.policies} />
              </details>
              <div className="stack-sm">
                {!targets.length && <p className="help">{L('No active bindings', 'Henüz etkin atama yok')}</p>}
                {targets.map(t => <p className="help" key={t.id}>{t.name} → {protectedName(c,t.active)}
                  {t.active.tool_guardrails && ' · ' + (t.active.guardrail === g.id ?
                    L('Default', 'Varsayılan') : Object.entries(t.active.tool_guardrails)
                      .filter(([,ref]) => ref === g.id).map(([tool]) => tool).join(', '))}</p>)}
              </div>
              <div className="actions wrap">
                <button className="link" disabled={!c.targets.length}
                  onClick={() => ui.lab(targets[0]?.id ?? c.targets[0].id, undefined, g.id)}>
                  <FlaskConical />{L('Test', 'Test et')}
                </button>
                {ui.session.mode !== 'offline' && <a download={g.id+'.json'} href={'/api/bundles/'+g.id}>
                  {L('Export JSON', 'JSON indir')}
                </a>}
                <button onClick={() => edit(g)}>
                  <Plus />{L('New version', 'Yeni sürüm')}
                </button>
                <button className="primary" disabled={!ready} onClick={() => bind({ guardrail:g, mcp:false })}>
                  <Link2 />{L('Bind to LLM', 'LLM’e bağla')}
                </button>
                <button className="primary" disabled={!mcpReady}
                  onClick={() => bind({ guardrail:g, mcp:true })}>
                  <Link2 />{L('Bind to MCP', 'MCP’ye bağla')}
                </button>
              </div>
            </section>
          )
        })}
      </div>
      {editor !== undefined && <GuardrailForm ui={ui} source={editor} close={() => edit(undefined)} />}
      {binding && <TargetForm ui={ui} t={null} guardrail={binding.guardrail} mcp={binding.mcp} close={() => bind(undefined)} />}
    </>
  )
}
