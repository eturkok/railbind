import type { Entry } from '../domain.ts'
import { summarizeImpact } from '../impact.ts'
import { L } from '../i18n.ts'

export function Impact({ rows }: { rows: Entry[] }) {
  const report = summarizeImpact(rows)
  if (!report.policies.length && !report.compared && !report.errors) return null
  return <section className="panel results">
    <h2>{L('Policy impact', 'Politika etkisi')}</h2>
    <p className="help">{L('Runtime sample within the latest 2,000 decisions. Multiple policies can match one request.',
      'Son 2.000 karar içindeki canlı trafik örneği. Bir istek birden fazla politikayla eşleşebilir.')}</p>
    {(report.compared > 0 || report.errors > 0) && <div className="row wrap">
      <span className="tag blue">{L('Compared', 'Karşılaştırılan')} · {report.compared}</span>
      <span>{L('Additional blocks', 'Ek engel')} · {report.extra}</span>
      <span>{L('Blocks lifted', 'Kalkan engel')} · {report.missed}</span>
      <span>{L('Candidate errors', 'Aday hataları')} · {report.errors}</span>
    </div>}
    <div className="impact-table">
      <table>
        <thead><tr>
          <th>{L('Policy version', 'Politika sürümü')}</th><th>{L('Destination', 'Hedef')}</th>
          <th>{L('Bound requests', 'Bağlı istek')}</th><th>{L('Matches', 'Eşleşme')}</th><th>{L('Blocks', 'Engel')}</th>
        </tr></thead>
        <tbody>{report.policies.map(p => <tr key={p.policy+':'+p.guarded}>
          <td><code>{p.policy}</code></td><td>{p.guarded}</td><td>{p.bound}</td><td>{p.hits}</td><td>{p.blocks}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </section>
}
