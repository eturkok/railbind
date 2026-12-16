import { SchemaRefresh } from '../components/SchemaRefresh.tsx'
import { Cable, Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { identity } from '../components/Identity.tsx'
import { L } from '../i18n.ts'
import { Empty, Head, IconBox, Modal, Select, type Controls } from '../ui.tsx'
import type { McpEndpoint } from '../domain.ts'

function McpForm({ ui, close }: { ui: Controls; close: () => void }) {
  const [server, set] = useState<McpEndpoint>({
    id: '', name: '', protocol: '2026-07-28', url: '', timeout: 10000,
  })
  const edit = (changes: Partial<McpEndpoint>) => set(old => ({ ...old, ...changes }))
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (await ui.save({ kind: 'mcp', server })) close()
  }
  return <Modal title={L('Add MCP server', 'MCP sunucusu ekle')} close={close}>
    <form onSubmit={submit}>
      {identity(server.name, server.id, name => edit({ name }), id => edit({ id }))}
      <label>{L('Streamable HTTP endpoint', 'Streamable HTTP adresi')}
        <input type="url" pattern="https://.+" placeholder="https://tools.example.org/mcp"
          required maxLength={300} value={server.url} onChange={e => edit({ url: e.target.value })} />
      </label>
      <div className="pair">
        <label>{L('MCP version', 'MCP sürümü')}
          <Select label={L('MCP version','MCP sürümü')} value={server.protocol}
            onChange={value => edit({ protocol: value as McpEndpoint['protocol'] })}>
            <option>2026-07-28</option>
            <option>2025-11-25</option>
          </Select>
        </label>
        <label>{L('Timeout (ms)', 'Süre sınırı (ms)')}
          <input type="number" min={100} max={60000} required value={server.timeout || ''}
            onChange={e => edit({ timeout: Number(e.target.value) })} />
        </label>
      </div>
      <p className="note">{L(
        'RailBind reads the server catalog without executing tools. Tool access is managed by the gateway.',
        'Araçlar çalıştırılmadan katalog okunur. Araç erişimlerini gateway yönetir.',
      )}</p>
      <div className="foot">
        <button type="button" onClick={close}>{L('Cancel', 'Vazgeç')}</button>
        <button className="primary" disabled={ui.busy}>{L('Discover and save', 'Araçları bul ve kaydet')}</button>
      </div>
    </form>
  </Modal>
}

export function McpServers({ ui }: { ui: Controls }) {
  const [show, open] = useState(false)
  const offline = ui.session.mode === 'offline'
  const servers = ui.catalog.mcp_servers ?? []
  return <>
    <Head title={L('MCP servers', 'MCP sunucuları')} sub={L(
      'Inspect available tools. Use Guardrails to bind a version to a server and specific tools.',
      'Araçları inceleyin. Guardrail’ler sayfasından bir sürümü sunucuya ve seçtiğiniz araçlara bağlayın.',
    )}>
      <button className="primary" disabled={offline} onClick={() => open(true)}>
        <Plus />{L('Add MCP server', 'MCP sunucusu ekle')}
      </button>
    </Head>
    {offline && <p className="note">{L(
      'Offline demo uses Operations MCP. Connect real servers in the service edition.',
      'Demoda Operations MCP örnek sunucusunu kullanın. Gerçek sunucular API sürümünden eklenir.',
    )}</p>}
    {!servers.length && <section className="panel"><Empty title={L('No registered servers','Kayıtlı sunucu yok')}>
      <p>{L('Register a configured HTTPS endpoint.', 'Tanımlı bir HTTPS adresi ekleyin.')}</p>
    </Empty></section>}
    <div className="card-grid">
      {servers.map(server => <section key={server.id} className="panel manage">
        <div className="row"><IconBox icon={Cable} tone="teal" /><h3>{server.name}</h3>
          <span className="tag blue">{server.protocol}</span>
        </div>
        <p>{server.url || L('Local simulation', 'Yerel simülasyon')} · {server.id}</p>
        <strong>{L('Discovered tools', 'Bulunan araçlar')} · {server.tools.length}</strong>
        {server.profile === 'mcp' && !offline && <SchemaRefresh server={server} ui={ui} />}
        {server.tools.map(tool => <details key={tool.name}>
          <summary><code>{tool.name}</code></summary>
          <p>{tool.description}</p>
          <pre>{JSON.stringify(tool.inputSchema, null, 2)}</pre>
        </details>)}
        {ui.catalog.targets.filter(t => t.mode === 'MCP' && t.active.guarded === server.id).map(t =>
          <div className="between wrap" key={t.id}>
            <code>/v1/mcp/{t.id}</code>
            <button onClick={() => ui.lab(t.id)}>{L('Test', 'Test et')}</button>
          </div>)}
      </section>)}
    </div>
    {show && <McpForm ui={ui} close={() => open(false)} />}
  </>
}
