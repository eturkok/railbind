import { useState } from 'react'
import { explanation, request } from '../api.ts'
import type { McpServer } from '../domain.ts'
import { L } from '../i18n.ts'
import { Modal, type Controls } from '../ui.tsx'

type Snapshot = { tools: McpServer['tools']; revision: number; sha256: string }

export function SchemaRefresh({ server, ui }: { server: McpServer; ui: Controls }) {
  const [preview, set] = useState<Snapshot>()
  const [pending, wait] = useState(false)
  async function inspect() {
    wait(true)
    try {
      set(await request<Snapshot>('mcp/' + server.id + '/preview?revision=' + ui.catalog.revision, {}))
    } catch (e) {
      ui.notice(explanation(e), true)
    } finally {
      wait(false)
    }
  }
  const byName = (tools: Snapshot['tools']) => new Map(tools.map(t => [t.name,t]))
  const old = byName(server.tools)
  const next = byName(preview?.tools ?? [])
  const changed = [...new Set([...old.keys(),...next.keys()])].filter(k =>
    JSON.stringify(old.get(k)) !== JSON.stringify(next.get(k)))
  return <>
    <button disabled={pending || ui.busy} onClick={inspect}>
      {pending ? L('Checking…', 'Kontrol ediliyor…') : L('Check for changes', 'Değişiklikleri denetle')}
    </button>
    {preview && <Modal title={server.name + ' · ' + L('Tool changes', 'Araç değişiklikleri')} close={() => set(undefined)}>
      {!changed.length && <p>{L('All tool definitions match.', 'Tüm araç tanımları aynı.')}</p>}
      {changed.map(k => <details key={k}>
        <summary>{!old.has(k) ? L('Added', 'Eklenen') : !next.has(k) ? L('Removed', 'Kaldırılan') :
          L('Changed', 'Değişen')} · {k}</summary>
        {old.has(k) && <><strong>{L('Saved', 'Kayıtlı')}</strong><pre>{JSON.stringify(old.get(k), null, 2)}</pre></>}
        {next.has(k) && <><strong>{L('Discovered', 'Bulunan')}</strong><pre>{JSON.stringify(next.get(k), null, 2)}</pre></>}
      </details>)}
      <p className="help">{L('Check tool visibility at the MCP gateway before publishing.',
        'Yayımlamadan önce MCP gateway üzerindeki araç görünürlüğünü kontrol edin.')}</p>
      <div className="foot">
        <button onClick={() => set(undefined)}>{L('Close', 'Kapat')}</button>
        {!!changed.length && <button className="primary" disabled={ui.busy || preview.revision !== ui.catalog.revision}
          onClick={async () => {
            if (await ui.save({kind:'refresh_mcp', server_id:server.id, expected_sha256:preview.sha256})) set(undefined)
          }}>{L('Publish changes', 'Değişiklikleri yayımla')}</button>}
      </div>
    </Modal>}
  </>
}
