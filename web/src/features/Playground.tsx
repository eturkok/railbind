import {
  ChevronRight,
  CircleHelp,
  Clock3,
  FlaskConical,
  Layers,
  Play,
  SlidersHorizontal,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { McpTrial } from '../components/McpTrial.tsx'
import { mcpIssue } from '../mcp.ts'
import { Steps } from '../components/Decisions.tsx'
import { chooseGuardrail, incompatibleGuardian, writtenPolicies } from '../policies.ts'
import { number, title, type Result, type Binding } from '../domain.ts'
import { L } from '../i18n.ts'
import { changed, runScenarios, scenarios, type Outcome } from '../scenarios.ts'
import { Badge, CopyButton, Empty, Head, Select, type Controls } from '../ui.tsx'
import { BindingEditor, BindingText } from '../components/Binding.tsx'

export function Lab({ ui, start }: { ui: Controls; start: { target: string; policy?: string; guardrail?: string } }) {
  const c = ui.catalog
  const offline = ui.session.mode === 'offline'
  const examples = scenarios(ui.session.production)
  const [id, setId] = useState(start.target)
  const t = c.targets.find((t) => t.id === id) ?? c.targets[0]
  const [text, write] = useState(''),
    [useSource, setUseSource] = useState(false),
    [compare, toggle] = useState(!!start.policy || !!start.guardrail)
  const [candidate, edit] = useState<Binding>(() => {
    if (start.guardrail) return chooseGuardrail(c, t.active, start.guardrail)
    if (start.policy) return { ...t.active, guardrail: undefined, policies: [start.policy] }
    return t.active
  })
  const invalidCandidate = compare && (!candidate.policies.length || incompatibleGuardian(c, candidate) || !!mcpIssue(c, candidate))
  const selectedPolicies = writtenPolicies(c, [...t.active.policies, ...(compare ? candidate.policies : [])])
  const inputExamples = selectedPolicies.filter(p => p.instruction.stages.includes('input'))
  const localExamples = offline || [t.active, ...(compare ? [candidate] : [])].some(b =>
    writtenPolicies(c, b.policies).length && c.models.some(m => m.id === b.guardian && m.profile === 'local'))
  const [results, show] = useState<Result[]>([])
  const [suite, setSuite] = useState<Outcome[]>([])
  const [running, setRunning] = useState(false)
  const [selected, select] = useState(0)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const [file, setFile] = useState<File | null>(null)
  const [embedding, choose] = useState(c.models.find((m) => m.profile === 'embedding')?.id ?? '')
  useEffect(() => {
    if (!file) return
    const timer = setTimeout(
      () => {
        setFile(null)
        show([])
      },
      30 * 60 * 1000,
    )
    return () => clearTimeout(timer)
  }, [file])
  function clear() {
    setSuite([])
    show([])
  }
  function inspect(row: Outcome, index: number) {
    select(index)
    write(row.scenario.text)
    setUseSource(!!row.scenario.source)
    show(row.results)
  }
  async function runAll() {
    clear()
    setRunning(true)
    const abort = new AbortController()
    controller.current = abort
    try {
      const rows = await runScenarios(examples, {target: t.id, candidate: compare ? candidate : undefined},
        ui.test, setSuite, abort.signal)
      if (rows.length) inspect(rows[0], 0)
    } finally {
      setRunning(false)
      controller.current = null
    }
  }
  async function run() {
    clear()
    let document: string | undefined
    if (file) {
      try {
        document = await encodeUpload(file)
      } catch {
        return ui.notice(L('Could not read the file.', 'Dosya okunamadı.'), true)
      }
    }
    const res = await ui.test({
      target: t.id,
      text,
      use_source: useSource,
      ...(compare ? { candidate } : {}),
      ...(file
        ? {
            document,
            embedding,
            file_type: file.name.toLowerCase().endsWith('.pdf') ? ('pdf' as const) : ('txt' as const),
          }
        : {}),
    })
    if (res) show(res)
  }
  return (
    <>
      <Head
        title="Playground"
        sub={L(
          'Compare the active and candidate configurations using the same prompt.',
          'Aynı istemi etkin ve aday atamalarda çalıştırıp kararları karşılaştırın.',
        )}
      />
      {running && <div className="between note" role="status">
        <span>{L('Testing examples', 'Örnekler deneniyor')} · {suite.length} / {examples.length}</span>
        <button onClick={() => controller.current?.abort()}>{L('Stop', 'Durdur')}</button>
      </div>}
      <div className="lab" inert={ui.busy || running}>
        <section className="panel formpanel">
          <h2 className="row">
            <SlidersHorizontal size={18} />
            {L('Test settings', 'Test ayarları')}
          </h2>
          <label>
            {L('Target', 'Hedef')}
            <Select
              label={L('Target', 'Hedef')}
              value={t.id}
              onChange={(v) => {
                setId(v)
                setFile(null)
                setUseSource(false)
                write('')
                const next = c.targets.find(item => item.id === v)!.active
                edit(compare ? { ...next, guardrail: candidate.guardrail, policies: candidate.policies } : next)
                clear()
              }}
            >
              {c.targets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          </label>
          <div>
            <h4>{L('Active assignment', 'Etkin atama')}</h4>
            <BindingText c={c} b={t.active} />
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={compare}
              onChange={() => {
                toggle(!compare)
                clear()
              }}
            />
            {L('Compare with a candidate', 'Aday atamayla karşılaştır')}
          </label>
          {compare && (
            <BindingEditor
              catalog={c}
              value={candidate}
              change={(b) => {
                edit(b)
                clear()
              }}
            />
          )}
          <p className="help row">
            <CircleHelp size={16} />
            {L('Testing leaves active assignments unchanged.', 'Testler etkin atamayı değiştirmez.')}
          </p>
        </section>
        <div className="stack">
          {t.mode === 'MCP' ? <McpTrial key={t.id} ui={ui} target={t} candidate={compare ? candidate : undefined}
            disabled={invalidCandidate} clear={clear} show={show} /> :
          <section className="panel formpanel">
            <div className="between">
              <h2>{L('Prompt', 'İstem')}</h2>
              <button
                className="link"
                onClick={() => {
                  write('')
                  setUseSource(false)
                  setFile(null)
                  clear()
                }}
              >
                {L('Clear', 'Temizle')}
              </button>
            </div>
            {!!selectedPolicies.length && localExamples && <p className="note">{L(
              'Local simulation compares exact examples. Each blocking instruction needs a matching example for the evaluated text.',
              'Yerel simülasyon örnekleri birebir karşılaştırır. Her engelleyici talimat için değerlendirilen metinle eşleşen örnek gerekir.',
            )}</p>}
            {inputExamples.map(p => <div key={p.id} className="row wrap examples">
              <strong>{p.name}</strong>
              {(['allow_example', 'block_example'] as const).map(key => {
                const sample = p.instruction[key]
                return sample && <button key={key} title={sample} onClick={() => {
                  clear()
                  write(sample)
                  setFile(null)
                  setUseSource(false)
                }}>{key === 'allow_example' ? L('Allowed example','Uygun örnek') :
                  L('Violation example','İhlal örneği')}</button>
              })}
            </div>)}
            <div className="row wrap examples">
              {examples.map((example, i) => (
                  <button
                    key={i}
                    onClick={() => {
                      write(example.text)
                      setUseSource(!!example.source)
                      setFile(null)
                      clear()
                    }}
                  >
                    {example.label}
                  </button>
                ))}
            </div>
            <textarea
              aria-label={L('Prompt', 'İstem')}
              value={text}
              maxLength={32000}
              placeholder={L('Enter a test prompt…', 'Bir test istemi girin…')}
              onChange={(e) => {
                write(e.target.value)
                clear()
              }}
            />
            {ui.session.files && (
              <div className="stack-sm">
                <label>
                  {offline
                    ? L('Local search · TXT up to 256 KB', 'Yerel arama · En fazla 256 KB TXT')
                    : L('Document · TXT or PDF, up to 5 MB', 'Belge · TXT veya PDF, en fazla 5 MB')}
                  {!file && (
                    <span className="upload-field">
                      {L('Choose a file', 'Dosya seç')}
                      <input
                        type="file"
                        accept={offline ? '.txt' : '.pdf,.txt'}
                        onChange={(e) => {
                          const f = e.target.files?.[0]
                          if (!f) return
                          if (offline && (!/\.txt$/i.test(f.name) || !f.size || f.size > 262144)) {
                            e.target.value = ''
                            return ui.notice(L('Choose a TXT file up to 256 KB.', 'En fazla 256 KB TXT seçin.'), true)
                          }
                          if (!/\.(pdf|txt)$/i.test(f.name) || !f.size || f.size > 5242880) {
                            e.target.value = ''
                            return ui.notice(
                              L(
                                'Select a TXT or PDF file up to 5 MB.',
                                'En fazla 5 MB TXT veya PDF seçin.',
                              ),
                              true,
                            )
                          }
                          setUseSource(false)
                          setFile(f)
                          clear()
                        }}
                      />
                    </span>
                  )}
                </label>
                {file && (
                  <>
                    <div className="between">
                      <span className="filename">{file.name}</span>
                      <button
                        onClick={() => {
                          setFile(null)
                          clear()
                        }}
                      >
                        {L('Remove', 'Kaldır')}
                      </button>
                    </div>
                    {!offline && <label>
                      {L('Embedding model', 'Embedding modeli')}
                      <Select
                        label="Embedding"
                        value={embedding}
                        onChange={(v) => {
                          choose(v)
                          clear()
                        }}
                      >
                        <option value="">
                          {L('Select a verified connection', 'Doğrulanmış bağlantı seçin')}
                        </option>
                        {c.models
                          .filter((m) => m.profile === 'embedding')
                          .map((m) => (
                            <option key={m.id} value={m.id}>
                              {m.name}
                            </option>
                          ))}
                      </Select>
                    </label>}
                    <p className="help">
                      {offline ? L(
                        'Choose Procedure search or a policy that blocks missing sources. Local search returns the line with the most matching words. Use sample text only.',
                        'Prosedür arama hedefini veya eksik kaynağı engelleyen bir politika seçin. En çok sözcüğü eşleşen satır getirilir. Yalnızca örnek metin kullanın.',
                      ) : L(
                        'Both assignments need a blocking Missing source rule. Files are discarded after processing.',
                        'Her iki atamada da Eksik kaynak kuralı engelleme modunda olmalı. Dosyalar işlem bitince silinir.',
                      )}
                    </p>
                  </>
                )}
              </div>
            )}
            <div className="between wrap">
              {!ui.session.production && !file && (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={useSource}
                    onChange={() => {
                      setUseSource(!useSource)
                      clear()
                    }}
                  />
                  {L('Add sample source', 'Örnek kaynağı ekle')}
                </label>
              )}
              {!file && <button className="suite-launch" onClick={runAll}
                disabled={ui.busy || running || invalidCandidate}>
                <Layers size={16}/>
                {L('Run examples', 'Örnekleri çalıştır')} ({examples.length})
              </button>}
              <button
                className="primary"
                disabled={
                  ui.busy ||
                  (!!file && !offline && !embedding) ||
                  !text.trim() ||
                  invalidCandidate
                }
                onClick={run}
              >
                <Play size={16} />
                {ui.busy ? L('Running…', 'Çalışıyor…') : L('Run test', 'Testi çalıştır')}
              </button>
            </div>
            {!file && !offline && <p className="help">
              {L('Running all examples sends only the built-in prompts to the selected configurations.',
                 'Tüm örnekleri çalıştırdığınızda seçilen yapılandırmalara yalnızca hazır istemler gönderilir.')}
            </p>}
            {useSource && (
              <p className="note">
                {L('Source #1 · ', 'Kaynak #1 · ')}
                {L(
                  'Applications are processed within five business days.',
                  'Başvurular beş iş günü içinde sonuçlanır.',
                )}
              </p>
            )}
          </section>}
          {!!suite.length && (
            <section className="panel scenario-report">
              <div className="between wrap">
                <h2>{L('Example results', 'Örnek sonuçları')}</h2>
                <span className="sub">{suite.length} / {examples.length}
                  {compare && (' · ' + suite.filter(changed).length + L(' decisions changed', ' karar değişti'))}
                </span>
              </div>
              <div className="scenario-row">
                <span>{L('Scenario', 'Senaryo')}</span>
                <span>{L('Active', 'Etkin')}</span>
                {compare && <span>{L('Candidate', 'Aday')}</span>}
              </div>
              {suite.map((row,i) => (
                <button key={i} className="scenario-row" aria-pressed={selected === i}
                  onClick={() => inspect(row, i)}>
                  <span>{examples[i].label}</span>
                  {row.results.map(r => <Badge key={r.event.trace_id} value={r.event.decision}/>)}
                </button>
              ))}
            </section>
          )}
          {!results.length ? (
            <section className="panel">
              <Empty title={L('Decision trace', 'Karar izi')}>
                <FlaskConical />
                <p>
                  {L(
                    'Run a test to see each check and its outcome.',
                    'Testi çalıştırdığınızda kontrol adımları burada görünür.',
                  )}
                </p>
              </Empty>
            </section>
          ) : (
            <div className={compare ? 'pair result-pair' : 'stack'}>
              {results.map(({ event: e, answer }, i) => (
                <section className="panel formpanel" key={e.trace_id}>
                  <div className="between wrap">
                    <h3>
                      {i ? L('Candidate', 'Aday') : L('Active', 'Etkin')}
                      {L(' assignment', ' atama')}
                    </h3>
                    <Badge value={e.decision} />
                  </div>
                  <div className="row wrap">
                    {e.policy_versions.map((ref) => (
                      <span className="tag neutral" key={ref}>
                        {title(c, ref)}
                      </span>
                    ))}
                  </div>
                  {e.sources && (
                    <p>
                      {L('Retrieved passages', 'Seçilen parçalar')} ·{' '}
                      {e.sources.map((n) => '#' + n).join(', ') || '—'}
                    </p>
                  )}
                  {e.guardrail && <p className="help">Guardrail · {e.guardrail}</p>}
                  {e.monitor_error && <p className="danger">{L(
                    'A monitoring check could not be evaluated.', 'Bir izleme kontrolü değerlendirilemedi.',
                  )}</p>}
                  <Steps entry={e} />
                  <p className="note">
                    {answer ??
                      (e.simulation ? L('Tool input or result blocked.', 'Araç girdisi veya sonucu engellendi.') :
                        e.model_called
                        ? L('The output was blocked.', 'Yanıt güvenlik denetiminde engellendi.')
                        : L(
                            'The request stopped before the model was called.',
                            'İstek yanıt modeline iletilmedi.',
                          ))}
                  </p>
                  <div className="row sub wrap">
                    <Clock3 size={14} />
                    {number(e.ms)} ms <ChevronRight size={14} />
                    {e.simulation ? L('Simulation', 'Simülasyon') : e.model_called ? e.guarded : L('Model not called', 'Model çağrılmadı')}
                  </div>
                  <div className="between">
                    <code>{e.trace_id}</code><CopyButton value={e.trace_id} />
                  </div>
                </section>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  )
}

function encodeUpload(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = reject
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.readAsDataURL(file)
  })
}
