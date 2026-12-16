import { useState } from 'react'
import type { Target } from '../domain.ts'
import { L } from '../i18n.ts'
import { Modal, Select, type Controls } from '../ui.tsx'
import { PolicyDetails } from './Binding.tsx'

export function RouteOperations({ ui, target }: { ui: Controls; target: Target }) {
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [ref, setRef] = useState(target.shadow?.guardrail ?? '')
  const [rate, setRate] = useState(target.shadow?.percent ?? 10)
  const saved = ui.catalog.guardrails?.find(g => g.id === ref)
  const paused = target.enabled === false
  const changed = (target.shadow?.guardrail ?? '') !== ref || (!!ref && target.shadow?.percent !== rate)
  if (ui.session.mode === 'offline') return null

  function reset() {
    setRef(target.shadow?.guardrail ?? '')
    setRate(target.shadow?.percent ?? 10)
    setConfirm(false)
    setOpen(true)
  }

  return <>
    <button onClick={reset}>{paused ? L('Paused', 'Duraklatıldı') :
      target.shadow ? L('Shadow', 'Gölge') + ' · ' + target.shadow.percent + '%' : L('Traffic', 'Trafik')}</button>
    {open && <Modal title={target.name + ' · ' + L('Traffic', 'Trafik')} close={() => setOpen(false)}>
      {confirm ? <>
        <h3>{paused ? L('Resume this route?', 'Rota yeniden açılsın mı?') : L('Pause this route?', 'Rota duraklatılsın mı?')}</h3>
        <p className="note">{L('Drain the gateway first. Allow in-flight requests to finish and verify every replica before restoring traffic.',
          'Önce gateway üzerinden trafiği durdurun. Devam eden isteklerin bitmesini bekleyin ve trafiği açmadan her replikayı doğrulayın.')}</p>
        <div className="foot">
          <button onClick={() => setConfirm(false)}>{L('Back', 'Geri')}</button>
          <button className="primary" disabled={ui.busy} onClick={async () => {
            if (await ui.save({kind:'route_status', target: target.id, enabled: paused})) setOpen(false)
          }}>{paused ? L('Resume route', 'Rotayı aç') : L('Pause route', 'Rotayı duraklat')}</button>
        </div>
      </> : <>
        <div className="between wrap">
          <strong>{paused ? L('Route paused', 'Rota duraklatıldı') : L('Route active', 'Rota etkin')}</strong>
          <button onClick={() => setConfirm(true)}>{paused ? L('Resume…', 'Aç…') : L('Pause…', 'Duraklat…')}</button>
        </div>
        <h3>{L('Shadow comparison', 'Gölge karşılaştırması')}</h3>
        <p className="note">{L('Compare a candidate with the live decision using the same Guardian. Only observed stages are checked. The model response or MCP tool runs once.',
          'Aday sürümü aynı Guardian ile çalışan aşamalarda karşılaştırın. Canlı karar değişmez. Model yanıtı veya MCP çağrısı bir kez çalışır.')}</p>
        <label>{L('Candidate guardrail', 'Aday guardrail')}
          <Select label={L('Candidate guardrail', 'Aday guardrail')} value={ref} onChange={setRef}>
            <option value="">{L('Off', 'Kapalı')}</option>
            {ui.catalog.guardrails?.map(g => <option key={g.id} value={g.id}>{g.name} · {g.id}</option>)}
          </Select>
        </label>
        {!ui.catalog.guardrails?.length && <p className="help">{L('Create a guardrail version first.', 'Önce bir guardrail sürümü oluşturun.')}</p>}
        {saved && <>
          <label>{L('Sample rate (%)', 'Örnekleme oranı (%)')}
            <input type="number" min={1} max={100} step={1} value={rate || ''}
              onChange={e => setRate(Number(e.target.value))} />
          </label>
          <PolicyDetails c={ui.catalog} ids={saved.policies} />
        </>}
        <div className="foot">
          <button onClick={() => setOpen(false)}>{L('Cancel', 'Vazgeç')}</button>
          <button className="primary" disabled={ui.busy || !changed || (!!ref && (!Number.isInteger(rate) || rate < 1 || rate > 100))}
            onClick={async () => {
              if (await ui.save({ kind: 'shadow', target: target.id, guardrail: ref || null, percent: ref ? rate : 100 })) setOpen(false)
            }}>{L('Save comparison', 'Karşılaştırmayı kaydet')}</button>
        </div>
      </>}
    </Modal>}
  </>
}
