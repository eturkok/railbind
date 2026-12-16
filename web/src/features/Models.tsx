import { Box, Check, Plus, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { labels, number, type Model } from '../domain.ts'
import { L } from '../i18n.ts'
import { Empty, Head, IconBox, Modal, Select, type Controls } from '../ui.tsx'
import { identity } from '../components/Identity.tsx'

const protocols = (): Record<string, string> => ({
  local: L('Local fixture', 'Yerel örnek'),
  classifier: L('JSON classifier', 'JSON sınıflandırıcı'),
  'json-chat': L('Structured chat', 'Yapılandırılmış sohbet'),
  chat: L('OpenAI-compatible chat', 'OpenAI uyumlu sohbet'),
  embedding: L('OpenAI-compatible embeddings', 'OpenAI uyumlu embedding'),
})

function ModelForm({ ui, close }: { ui: Controls; close: () => void }) {
  const offline = ui.session.mode === 'offline'
  const [m, set] = useState<Model>({
    id: '',
    name: '',
    role: 'Guardian',
    profile: 'json-chat',
    model: '',
    url: '',
    timeout: 3000,
    threshold: 0.5,
  })
  const [mapping, setMapping] = useState('')
  const [thresholds, setThresholds] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      const profile = { ...m }
      if (m.profile === 'classifier' && mapping.trim()) profile.label_map = JSON.parse(mapping)
      if (m.role === 'Guardian' && thresholds.trim()) profile.thresholds = JSON.parse(thresholds)
      if (m.profile !== 'classifier') {
        delete profile.label_field
        delete profile.score_field
      }
      if (await ui.save({ kind: 'model', model: profile })) close()
    } catch {
      ui.notice(L('Check the JSON syntax.', 'JSON biçimini kontrol edin.'), true)
    }
  }
  const update = (fields: Partial<Model>) => set((v) => ({ ...v, ...fields }))
  const profiles: Record<string, string[]> = {
    Guardian: ['json-chat', 'classifier'],
    Guarded: ['chat'],
    Embedding: ['embedding'],
  }
  return (
    <Modal close={close} title={L('Register a model', 'Model bağlantısı ekle')}>
      <form onSubmit={submit}>
        {identity(
          m.name,
          m.id,
          (name) => update({ name }),
          (id) => update({ id }),
        )}
        <div className="pair">
          <label>
            {L('Role', 'Rol')}
            <Select
              label={L('Role', 'Rol')}
              value={m.role}
              onChange={(role) => update({ role, profile: profiles[role][0] })}
            >
              {Object.keys(profiles).map((k) => (
                <option key={k}>{k}</option>
              ))}
            </Select>
          </label>
          <label>
            {L('Profile', 'Profil')}
            <Select
              label={L('Profile', 'Profil')}
              value={m.profile}
              onChange={(profile) => update({ profile })}
            >
              {profiles[m.role].map((p) => (
                <option key={p} value={p}>
                  {protocols()[p]}
                </option>
              ))}
            </Select>
          </label>
        </div>
        {m.role === 'Guardian' && <p className="note">{L(
          'Structured chat evaluates written policies and built-in rules. JSON classifier supports built-in rules only.',
          'Yapılandırılmış sohbet yazılı politikaları ve hazır kuralları değerlendirir. JSON sınıflandırıcı yalnızca hazır kuralları destekler.',
        )}</p>}
        <label>
          {L('Endpoint URL', 'Uç adresi')}
          <input
            type="url"
            required
            placeholder="https://model.example.org/predict"
            value={m.url}
            onChange={(e) => update({ url: e.target.value })}
          />
        </label>
        <label>
          {L('Model ID', 'Model kimliği')}
          <input required value={m.model} onChange={(e) => update({ model: e.target.value })} />
        </label>
        <div className="pair">
          <label>
            {L('Timeout (ms)', 'Zaman aşımı (ms)')}
            <input
              type="number"
              min={100}
              max={60000}
              required
              value={m.timeout || ''}
              onChange={(e) => update({ timeout: +e.target.value })}
            />
          </label>
          {m.role !== 'Guarded' && (
            <label>
              {L('Score threshold', 'Skor eşiği')}
              <input
                required
                type="number"
                min={0}
                max={1}
                step=".01"
                value={m.threshold ?? ''}
                onChange={(e) => update({ threshold: e.target.value === '' ? undefined : +e.target.value })}
              />
            </label>
          )}
        </div>
        {m.role === 'Guardian' && (
          <details>
            <summary>{L('Decision mapping and thresholds', 'Karar eşlemeleri ve eşikler')}</summary>
            <div className="stack">
              {m.profile === 'classifier' && (
                <>
                  <div className="pair">
                    <label>
                      {L('Label field', 'Etiket alanı')}
                      <input
                        required
                        value={m.label_field ?? 'label'}
                        onChange={(e) => update({ label_field: e.target.value })}
                      />
                    </label>
                    <label>
                      {L('Score field', 'Skor alanı')}
                      <input
                        required
                        value={m.score_field ?? 'score'}
                        onChange={(e) => update({ score_field: e.target.value })}
                      />
                    </label>
                  </div>
                  <label>
                    {L('Custom labels (JSON)', 'Özel etiketler (JSON)')}
                    <textarea
                      className="mapping"
                      placeholder='{"ok":"SAFE","pii":"EMAIL_FOUND"}'
                      value={mapping}
                      onChange={(e) => setMapping(e.target.value)}
                    />
                  </label>
                  <p className="help">
                    {L(
                      'A custom map replaces all default labels. Unknown labels stop mandatory checks.',
                      'Özel eşleme varsayılan etiketlerin yerini alır. Bilinmeyen etiketlerde zorunlu kontrol durur.',
                    )}
                  </p>
                </>
              )}
              <label>
                {L('Rule thresholds (JSON)', 'Kural eşikleri (JSON)')}
                <textarea
                  className="mapping"
                  placeholder='{"INJECTION":0.80,"EMAIL_FOUND":0.45}'
                  value={thresholds}
                  onChange={(e) => setThresholds(e.target.value)}
                />
              </label>
              <code>SAFE · {Object.keys(labels).join(' · ')}</code>
            </div>
          </details>
        )}
        <p className="note">
          {offline ? L(
            'Use example addresses only. This page checks the format locally and simulates model responses.',
            'Yalnızca örnek adres girin. Biçim yerel olarak denetlenir ve model yanıtları simüle edilir.',
          ) : L(
            'Use the configured internal HTTPS endpoint. Gateways handle credentials.',
            'Tanımlı iç HTTPS adresini kullanın. Kimlik bilgilerini gateway yönetir.',
          )}
        </p>
        <div className="foot">
          <button type="button" onClick={close}>
            {L('Close', 'Kapat')}
          </button>
          <button className="primary" disabled={ui.busy}>
            {offline ? L('Save example', 'Örneği kaydet') : L('Verify and save', 'Doğrula ve kaydet')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function Models({ ui }: { ui: Controls }) {
  const [show, set] = useState(false)
  return (
    <>
      <Head
        title={L('Models', 'Modeller')}
        sub={L(
          'Manage decision, chat and embedding connections.',
          'Karar, yanıt ve embedding modellerinin bağlantı profilleri.',
        )}
      >
        <button className="primary" onClick={() => set(true)}>
          <Plus />
          {L('Add model', 'Model ekle')}
        </button>
      </Head>
      {!ui.catalog.models.length && (
        <section className="panel">
          <Empty title={L('Register your first endpoint', 'İlk model bağlantınızı ekleyin')}>
            <p>
              {L(
                'Start with a Guardian and a Guarded model.',
                'Guardian ve Guarded modelleri ile başlayın.',
              )}
            </p>
          </Empty>
        </section>
      )}
      <div className="card-grid">
        {ui.catalog.models.map((m) => (
          <section className="panel manage" key={m.id}>
            <div className="row">
              <IconBox
                icon={m.role === 'Guardian' ? ShieldCheck : Box}
                tone={m.role === 'Guardian' ? 'blue' : m.role === 'Embedding' ? 'teal' : 'purple'}
              />
              <h3>{m.name}</h3>
            </div>
            <p>
              {m.role} · {protocols()[m.profile]}
            </p>
            <dl>
              <div>
                <dt>Model</dt>
                <dd>
                  <code>{m.model}</code>
                </dd>
              </div>
              <div>
                <dt>{L('Endpoint', 'Adres')}</dt>
                <dd>{m.url || L('Local', 'Yerel')}</dd>
              </div>
              <div>
                <dt>{L('Timeout', 'Süre sınırı')}</dt>
                <dd>{number(m.timeout)} ms</dd>
              </div>
            </dl>
            <button
              disabled={ui.busy}
              onClick={() => ui.verify(m.id)}
            >
              <Check />
              {m.profile === 'local' || ui.session.mode === 'offline'
                ? L('Check profile', 'Profili kontrol et')
                : L('Verify connection', 'Bağlantıyı doğrula')}
            </button>
          </section>
        ))}
      </div>
      {show && <ModelForm ui={ui} close={() => set(false)} />}
    </>
  )
}
