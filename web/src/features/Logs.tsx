import { ChevronLeft, ChevronRight, Clock3, Download, Filter, Search } from 'lucide-react'
import { useState } from 'react'
import { labels, number, verdicts } from '../domain.ts'
import { L } from '../i18n.ts'
import { HOUR } from '../metrics.ts'
import { Head, Select } from '../ui.tsx'
import { AuditDelivery } from '../components/AuditDelivery.tsx'
import { Period, Table } from '../components/Decisions.tsx'
import type { Data } from '../metrics.ts'

export function Logs({
  data,
  filter,
  mode,
}: {
  mode: string
  data: Omit<Data, 'metrics'>
  filter: { target: string; reason: string }
}) {
  const { events, catalog, now, hours, open } = data
  const [decision, pick] = useState(filter.reason ? 'block' : ''),
    [variant, pickVariant] = useState(''),
    [query, search] = useState(''),
    [reason, why] = useState(filter.reason),
    [target, choose] = useState(filter.target),
    [page, go] = useState(0)
  const reasons = { ...labels }
  for (const code of events.flatMap(e => e.reason_codes)) reasons[code] ??= code
  const rows = events.filter(
    (r) =>
      r.at >= now - hours * HOUR &&
      (!decision || decision === r.decision) &&
      (!variant || r.variant === variant || (variant === 'runtime' && ['proxy','evaluate','mcp'].includes(r.origin))) &&
      (!target || r.target === target) &&
      (!reason || r.reason_codes.includes(reason)) &&
      (!query ||
        r.request_id?.includes(query.trim().replaceAll('-', '').toLowerCase()) ||
        r.trace_id.includes(query.trim()) || r.comparison_id?.includes(query.trim()) ||
        r.reason_codes.some((c) => c.toUpperCase().includes(query.toUpperCase()))),
  )
  const max = Math.max(1, Math.ceil(rows.length / 15)),
    n = Math.min(page, max - 1)
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'railbind-decisions.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
  }
  return (
    <>
      <Head
        title={L('Decision logs', 'Karar kayıtları')}
        sub={L(
          'Inspect stages, rules and latency without storing request content.',
          'İçerik saklamadan adım, kural ve gecikme bilgilerini inceleyin.',
        )}
      >
        <Period {...data} />
        <button onClick={download} disabled={!rows.length}>
          <Download />
          {L('Export JSON', 'JSON indir')}
        </button>
      </Head>
      {mode !== 'offline' && <AuditDelivery mode={mode} />}
      {events.length >= 2000 && (
        <p className="note">
          {L(
            'Newest 2,000 records. Overview metrics cover the full period.',
            'En yeni 2.000 kayıt listelenir. Genel bakış tüm dönemi kapsar.',
          )}
        </p>
      )}
      <section className="panel results">
        <div className="filters row wrap" onChange={() => go(0)}>
          <label className="search">
            <Search size={16} />
            <input
              aria-label={L('Search records', 'Kayıt ara')}
              placeholder={L('Request, trace, comparison or rule', 'İstek, iz, karşılaştırma veya kural')}
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          <Select label={L('Target filter', 'Hedef seçimi')} value={target} onChange={choose}>
            <option value="">{L('All targets', 'Tüm hedefler')}</option>
            {catalog.targets.map((t) => (
              <option value={t.id} key={t.id}>
                {t.name}
              </option>
            ))}
          </Select>
          <Select
            label={L('Decision filter', 'Karar seçimi')}
            icon={Filter}
            value={decision}
            onChange={pick}
          >
            <option value="">{L('All decisions', 'Tüm kararlar')}</option>
            {Object.entries(verdicts).map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
          </Select>
          <Select label={L('Traffic filter', 'Trafik filtresi')} value={variant} onChange={pickVariant}>
            <option value="">{L('All traffic', 'Tüm trafik')}</option>
            <option value="active">{L('Playground · Active', 'Playground · Etkin')}</option>
            <option value="candidate">{L('Playground · Candidate', 'Playground · Aday')}</option>
            <option value="runtime">{L('Proxy and Decision API', 'Proxy ve Karar API’si')}</option>
          </Select>
          <Select label={L('Rule filter', 'Kural seçimi')} value={reason} onChange={why}>
            <option value="">{L('All rules', 'Tüm kurallar')}</option>
            {Object.entries(reasons).map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
          </Select>
        </div>
        <Table rows={rows.slice(n * 15, n * 15 + 15)} open={open} catalog={catalog} full />
        <div className="between pager">
          <span className="row">
            <Clock3 size={15} />
            {number(rows.length)}
            {L(' records', ' kayıt')}
          </span>
          <div className="row">
            <button aria-label={L('Previous page', 'Önceki sayfa')} disabled={!n} onClick={() => go(n - 1)}>
              <ChevronLeft />
            </button>
            {n + 1} / {max}
            <button
              aria-label={L('Next page', 'Sonraki sayfa')}
              disabled={n >= max - 1}
              onClick={() => go(n + 1)}
            >
              <ChevronRight />
            </button>
          </div>
        </div>
      </section>
    </>
  )
}
