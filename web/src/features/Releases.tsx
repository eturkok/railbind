import { History } from 'lucide-react'
import { actions, clock, date, type Catalog } from '../domain.ts'
import { L } from '../i18n.ts'
import { Head, IconBox } from '../ui.tsx'

export function Changes({ c }: { c: Catalog }) {
  return (
    <>
      <Head
        title={L('Release history', 'Sürüm geçmişi')}
        sub={L(
          'Review changes to models, MCP servers, policies and assignments.',
          'Model, MCP sunucusu, politika ve atama değişikliklerini inceleyin.',
        )}
      />
      <section className="panel">
        {[
          ...c.changes,
          {
            at: 0,
            revision: 1,
            kind: 'seed',
            request_id: undefined,
            ref: L('Initial catalog', 'Başlangıç kataloğu'),
          },
        ].map((a) => (
          <div className="history" key={a.revision}>
            <IconBox icon={History} />
            <div>
              <h3>{actions[a.kind] || a.ref}</h3>
              {a.at > 0 && <code>{a.ref}</code>}
              {a.request_id && <p className="help">{L('Request ID', 'İstek kimliği')} · {a.request_id}</p>}
            </div>
            <span className="sub">{a.at ? date(a.at) + ' · ' + clock(a.at) : ''}</span>
            <span className="tag neutral">r{a.revision}</span>
          </div>
        ))}
      </section>
    </>
  )
}
