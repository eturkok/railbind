import { useEffect, useState } from 'react'
import { request } from '../api.ts'
import { number } from '../domain.ts'
import { L } from '../i18n.ts'

type Status = {
  pending: number
  oldest_seconds: number
  retried: number
  unresolved: number
  traces: string[]
  hold: boolean
}
type Match = {
  record: { event: string; event_id: string; at: number; decision?: string; target?: string }
  ack_ms: number | null
  attempts: number
}
type Results = { matches: Match[]; more: boolean }

export function AuditDelivery({ mode }: { mode: string }) {
  const [status, setStatus] = useState<Status | null>()
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Results | null>()
  const production = mode === 'production'
  const id = key.trim().toLowerCase().replaceAll('-', '')
  useEffect(() => {
    const controller = new AbortController()
    const refresh = async () => {
      try {
        const data = await request<Status>('audit/status', undefined, controller.signal)
        if (!controller.signal.aborted) setStatus(data)
      } catch {
        if (!controller.signal.aborted) setStatus(null)
      }
    }
    void refresh()
    const timer = setInterval(refresh, 30000)
    return () => {
      controller.abort()
      clearInterval(timer)
    }
  }, [])

  async function lookup(identifier: string) {
    setKey(identifier)
    setBusy(true)
    setResult(undefined)
    try {
      setResult(await request<Results>('audit/lookup', { identifier }))
    } catch {
      setResult(null)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel audit-delivery">
      <h3>{production ? L('Audit delivery', 'Denetim kayıtlarının teslimi') :
        L('Local audit journal', 'Yerel denetim kayıtları')}</h3>
      {status === null && <p role="alert">{L('Status unavailable.', 'Durum bilgisi alınamadı.')}</p>}
      {status && production && (
        <dl>
          <div><dt>{L('Awaiting receipt', 'Teslim onayı bekleyen')}</dt>
            <dd>{number(status.pending)}{status.pending >= 10001 && '+'}</dd></div>
          <div><dt>{L('Oldest pending', 'En uzun bekleme')}</dt>
            <dd className={status.oldest_seconds > 300 ? 'late' : ''}>{number(status.oldest_seconds)} s</dd></div>
          <div><dt>{L('Retried in queue', 'Tekrar gönderilen')}</dt><dd>{number(status.retried)}</dd></div>
          <div><dt>{L('Missing MCP decisions', 'Eksik MCP kararları')}</dt>
            <dd className={status.unresolved ? 'late' : ''}>{number(status.unresolved)}{status.unresolved >= 101 && '+'}</dd></div>
        </dl>
      )}
      {status?.hold && <p>{L('Automatic deletion is paused.', 'Otomatik silme duraklatıldı.')}</p>}
      {!!status?.unresolved && (
        <div className="row wrap">
          <strong className="late">{L('Check tool outcomes before retrying.', 'Tekrar denemeden önce araç sonucunu kontrol edin.')}</strong>
          {status.traces.map(trace => <button key={trace} disabled={busy} onClick={() => lookup(trace)}>{trace}</button>)}
        </div>
      )}
      <form onSubmit={e => { e.preventDefault(); void lookup(id) }}>
        <input aria-label={L('Request or trace ID', 'İstek veya iz kimliği')}
          placeholder={L('Full request or trace ID', 'Tam istek veya iz kimliği')}
          value={key} disabled={busy} maxLength={36}
          onChange={e => { setKey(e.target.value); setResult(undefined) }} />
        <button disabled={busy || !/^[a-f0-9]{32}$/.test(id)}>
          {L('Find in journal', 'Denetim kayıtlarında ara')}
        </button>
      </form>
      <div aria-live="polite">
        {result === null && <p>{L('Lookup failed.', 'Arama başarısız oldu.')}</p>}
        {result?.matches.length === 0 && <p>{L('No matching records.', 'Eşleşen kayıt yok.')}</p>}
        {result?.more && <p>{L('Newest 50 matches', 'En yeni 50 eşleşme')}</p>}
        {result?.matches.map(({ record, ack_ms, attempts }) => (
          <details key={record.event_id}>
            <summary>
              {[new Date(record.at).toLocaleString(), record.event, record.target, record.decision,
                production && (ack_ms ? L('Delivered', 'Teslim edildi') : L('Pending', 'Bekliyor'))].filter(Boolean).join(' · ')}
            </summary>
            <pre>{JSON.stringify({ ...record, ack_ms, attempts }, null, 2)}</pre>
          </details>
        ))}
      </div>
    </section>
  )
}
