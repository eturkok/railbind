import { Bot, Cable, Box, CalendarDays, ChevronRight, FileSearch, ShieldCheck, ShieldX } from 'lucide-react'
import {
  clock,
  date,
  labels,
  number,
  sources,
  stages,
  title,
  type Catalog,
  type Entry,
  type Target,
} from '../domain.ts'
import { L } from '../i18n.ts'
import { Badge, CopyButton, Empty, IconBox, Modal, Select } from '../ui.tsx'

import type { Data } from '../metrics.ts'

export function TargetIcon({ t }: { t: Target }) {
  if (t.mode === 'MCP') return <IconBox icon={Cable} tone="teal" />
  return t.mode === 'MaaS' ? (
    <IconBox icon={Bot} />
  ) : t.mode === 'Proxy' ? (
    <IconBox icon={FileSearch} tone="purple" />
  ) : (
    <IconBox icon={Box} tone="teal" />
  )
}
export function Period({ hours, period }: Pick<Data, 'hours' | 'period'>) {
  const periods = [
    { hours: 1, name: L('Last hour', 'Son 1 saat') },
    { hours: 24, name: L('Last 24 hours', 'Son 24 saat') },
    { hours: 168, name: L('Last 7 days', 'Son 7 gün') },
  ]
  return (
    <Select
      label={L('Time range', 'Zaman aralığı')}
      icon={CalendarDays}
      value={String(hours)}
      onChange={(v) => period(+v)}
    >
      {periods.map((p) => (
        <option key={p.hours} value={p.hours}>
          {p.name}
        </option>
      ))}
    </Select>
  )
}
export function Table({
  catalog,
  rows,
  open,
  full = false,
}: {
  catalog: Catalog
  rows: Entry[]
  open: Data['open']
  full?: boolean
}) {
  if (!rows.length)
    return (
      <Empty title={L('No matching records', 'Kayıt bulunamadı')}>
        <p>
          {L(
            'Adjust filters or run a test in the Playground.',
            'Filtreyi değiştirin veya Playground’da bir test çalıştırın.',
          )}
        </p>
      </Empty>
    )
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>{L('Time', 'Zaman')}</th>
            <th>{L('Target', 'Hedef')}</th>
            <th>{L('Decision', 'Karar')}</th>
            <th>{L('Stage', 'Aşama')}</th>
            <th>{L('Rule', 'Kural')}</th>
            <th>{L('Latency', 'Gecikme')}</th>
            <th aria-label={L('Details', 'Ayrıntı')} />
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => {
            const t = catalog.targets.find((t) => t.id === e.target)
            const stage = e.steps.at(-1)?.stage
            return (
              <tr key={e.trace_id} onClick={() => open(e)}>
                <td>
                  <span className="time">
                    {full && date(e.at) + ' '}
                    {clock(e.at)}
                  </span>
                </td>
                <td>
                  <div className="row target-cell">
                    {t && <TargetIcon t={t} />}
                    <strong>{t?.name ?? e.target}</strong>
                  </div>
                </td>
                <td>
                  <Badge value={e.decision} />
                </td>
                <td>{stage ? stages[stage] : '—'}</td>
                <td>
                  {e.reason_codes.length ? (
                    labels[e.reason_codes[0]] || e.reason_codes[0]
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td className="time">{number(e.ms)} ms</td>
                <td>
                  <button
                    className="icon"
                    aria-label={clock(e.at) + L(' decision details', ' kayıt ayrıntısı')}
                  >
                    <ChevronRight size={16} />
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
export function Trace({
  entry: e,
  catalog: c,
  close,
}: {
  entry: Entry
  catalog: Catalog
  close: () => void
}) {
  return (
    <Modal title={L('Decision details', 'Karar ayrıntısı')} close={close}>
      <div className="between">
        <h3>{c.targets.find((t) => t.id === e.target)?.name}</h3>
        <Badge value={e.decision} />
      </div>
      <dl>
        {[
          [
            L('Trace ID', 'İz kimliği'),
            <div className="row">
              <code>{e.trace_id}</code>
              <CopyButton value={e.trace_id} />
            </div>,
          ],
          [L('Source', 'Kaynak'), sources[e.origin]],
          ...(e.variant ? [[L('Assignment', 'Atama'), e.variant === 'candidate'
            ? L('Candidate', 'Aday') : L('Active', 'Etkin')]] : []),
          ...(e.comparison_id ? [[L('Comparison ID', 'Karşılaştırma kimliği'),
            <div className="row"><code>{e.comparison_id}</code><CopyButton value={e.comparison_id} /></div>]] : []),
          [L('Time', 'Zaman'), date(e.at) + ' · ' + clock(e.at)],
          ...(e.guardrail ? [['Guardrail', e.guardrail]] : []),
          [L('Versions', 'Sürümler'), e.policy_versions.map((p) => title(c, p)).join(', ')],
          ...(e.site ? [[L('Data center', 'Veri merkezi'), e.site]] : []),
          ...(e.revision ? [[L('Revision', 'Revizyon'), 'r' + e.revision]] : []),
          ...(e.request_id ? [[L('Request ID', 'İstek kimliği'), e.request_id]] : []),
          ...(e.policy_scope ? [[L('Policy scope', 'Politika kapsamı'), e.policy_scope === 'tool' ?
            L('Tool override', 'Araca özel') : L('Route default', 'Rota varsayılanı')]] : []),
          ['Guardian', e.guardian],
          ...(e.tool_called !== undefined ? [
            ['MCP', e.guarded], [L('Tool', 'Araç'), e.tool ?? '—'],
            [L('Execution', 'Çalıştırma'), e.simulation ? L('Simulation', 'Simülasyon') :
              e.tool_called ? L('Called', 'Çağrıldı') : L('Not called', 'Çağrılmadı')],
          ] : [['Guarded', e.model_called ? e.guarded : L('Not called', 'Çağrılmadı')]]),
          [L('Tokens', 'Token'), e.tokens ?? '—'],
          [L('Total duration', 'Toplam süre'), number(e.ms) + ' ms'],
        ].map(([k, v]) => (
          <div key={String(k)}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {e.error && <p className="danger">{e.error}</p>}
      {e.shadow_guardrail && <p className="note">
        {L('Shadow', 'Gölge')} · {e.shadow_guardrail} · {e.shadow_decision ?? '—'} · {e.shadow_ms ?? 0} ms
        {!!e.shadow_codes?.length && ' · ' + e.shadow_codes.join(', ')}
      </p>}
      {e.monitor_error && (
        <p className="danger">
          {L(
            'A monitoring check could not be evaluated.',
            'Bir izleme kontrolü değerlendirilemedi.',
          )}
        </p>
      )}
      {e.sources && (
        <p>
          {L('Retrieved passages', 'Kaynak parçaları')} · {e.sources.map((i) => '#' + i).join(', ') || '—'}
        </p>
      )}
      <Steps entry={e} />
    </Modal>
  )
}
export function Steps({ entry }: { entry: Entry }) {
  return (
    <div className="steps">
      {entry.steps.map((s, i) => (
        <div className="step" key={i}>
          <span className={'step-icon ' + s.decision}>
            {s.decision === 'allow' ? <ShieldCheck size={16} /> : <ShieldX size={16} />}
          </span>
          <div>
            <strong>{stages[s.stage]}</strong>
            <p>
              {s.codes.map((c) => labels[c] ?? c).join(', ') ||
                (s.stage === 'tool' ? (entry.simulation ? L('Sample result', 'Örnek sonuç') : entry.tool) :
                  s.stage === 'embedding'
                  ? L('Retrieved passages', 'Kaynaklar getirildi')
                  : s.stage === 'model'
                    ? L('Response generated', 'Yanıt üretildi')
                    : L('No violations detected', 'İhlal bulunmadı'))}
            </p>
          </div>
          <span className="sub">{number(s.ms)} ms</span>
        </div>
      ))}
    </div>
  )
}

