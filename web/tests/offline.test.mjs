import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { Script } from 'node:vm'
import { createHash } from 'node:crypto'
import { createWorkspace } from '../src/offline.ts'
import { scenarios, runScenarios, changed } from '../src/scenarios.ts'
import { setLanguage } from '../src/i18n.ts'

test('the pre-rendered demo has no network transport and each script matches its CSP', () => {
  const html = readFileSync('../dist/RailBind_Demo.html','utf8')
  assert.match(html,/lang="en" data-mode="offline" data-theme="light"/)
  assert.match(html,/<h1>Overview<\/h1>/)
  const {version} = JSON.parse(readFileSync('package.json', 'utf8'))
  assert.ok(html.includes(`Offline demo · v${version}`))
  assert.match(html,/connect-src 'none'/)
  assert.doesNotMatch(html,/<script src=|<link rel="stylesheet"|\bfetch\(|\bXMLHttpRequest\b|NaNpx/)
  const scripts = Array.from(html.matchAll(/<script>([\s\S]*?)<\/script>/g), m => m[1])
  assert.equal(scripts.length,2)
  for (const s of scripts) {
    new Script(s)
    const hash = createHash('sha256').update(s).digest('base64')
    assert.ok(html.includes("'sha256-"+hash+"'"))
  }
})

const base = { target: 'staff-chat', text: 'Hello', use_source: false, language: 'en', revision: 1 }
const privacy = { policies:['privacy@1'], guardian:'guardian-demo', guarded:'assistant-demo' }

for (const language of ['en','tr']) {
  test(language+' · five examples compare two assignments without publishing', async () => {
    setLanguage(language)
    const api = createWorkspace()
    const cases = scenarios(false)
    const rows = await runScenarios(cases, { ...base, candidate:privacy, document:'must not be sent' },
      async trial => {
        assert.equal(trial.document,undefined)
        return api('test',{ ...trial, revision:1, language })
      }, () => {}, new AbortController().signal)
    assert.deepEqual(rows.map(r => r.results[0].event.decision),['allow','block','block','block','allow'])
    assert.equal(rows.filter(changed).length,2)
    assert.equal(rows[1].results[0].event.model_called,false)
    assert.equal(rows[3].results[0].event.model_called,true)
    assert.equal(rows[3].results[0].answer,null)
    const ids = new Set()
    for (const {results} of rows) {
      const [a,b] = results.map(r => r.event)
      assert.equal(a.comparison_id,b.comparison_id)
      assert.deepEqual([a.variant,b.variant],['active','candidate'])
      ids.add(a.comparison_id)
    }
    assert.equal(ids.size,5)
    const state = api('state')
    assert.equal(state.catalog.revision,1)
    assert.doesNotMatch(JSON.stringify(state.events), /@example.org|\[SECRET\]/)
    assert.equal(scenarios(true).length,3)
  })
}
test('cancellation stops additional example requests', async () => {
  const controller = new AbortController()
  let count=0
  const rows=await runScenarios(scenarios(false),base,async () => { count++; return [] },
    () => controller.abort(),controller.signal)
  assert.equal(count,1)
  assert.equal(rows.length,1)
})
test('offline logs, intervals and target filters reconcile', () => {
  const api=createWorkspace()
  const {events}=api('state')
  assert.equal(new Set(events.map(e=>e.trace_id)).size,events.length)
  for (const hours of [1,24,168]) for (const target of ['',base.target]) {
    const {points,stats,end}=api('metrics?hours='+hours+'&target='+target)
    assert.ok(stats.total > 0)
    assert.equal(points.reduce((n,p)=>n+p.total,0),stats.total)
    assert.equal(stats.allowed+stats.blocked,stats.total)
    assert.equal(stats.reasons.reduce((n,[,v])=>n+v,0),stats.blocked)
    assert.equal(events.filter(e=>(!target||e.target===target)&&e.at>=end-hours*3600000).length,stats.total)
  }
})
test('offline text search enforces a source and suppresses unsafe passages', () => {
  const api=createWorkspace()
  const t={...base, target:'procedure-search', text:'Application status', file_type:'txt',
    document:btoa('Documentation\nApplication status in portal')}
  assert.equal(api('test',t)[0].answer,'Application status in portal')
  assert.equal(api('test',{...t,text:'Other question'})[0].event.reason_codes[0],'SOURCE_REQUIRED')
  assert.throws(()=>api('test',{...t,target:'staff-chat'}),/DOCUMENT_POLICY_REQUIRED/)
  const blocked=api('test',{...t,document:btoa('Application status in portal\nx@example.org')})[0]
  assert.equal(blocked.answer,null)
  assert.equal(blocked.event.model_called,false)
  assert.throws(()=>api('test',{...t,file_type:'pdf'}),/INVALID_FILE/)
  assert.doesNotMatch(JSON.stringify(api('state')),/Application status in portal|x@example.org/)
})
test('offline changes apply immediately and rollback restores the previous route', () => {
  const api=createWorkspace()
  const original=api('state').catalog
  const submit=cmd=>api('action',{...cmd,revision:api('state').catalog.revision})
  assert.equal('roles' in api('state').session,false)
  assert.equal('pending' in original,false)
  const bind={kind:'bind',binding:privacy,target:'staff-chat'}
  assert.deepEqual(submit(bind).targets[0].active,privacy)
  assert.deepEqual(submit({kind:'rollback',target:'staff-chat'}).targets,original.targets)
  const batch=submit({kind:'batch',binding:privacy,targets:['staff-chat','procedure-search']})
  for (const target of batch.targets) {
    if (['staff-chat', 'procedure-search'].includes(target.id)) assert.deepEqual(target.active, privacy)
    else assert.deepEqual(target, original.targets.find(t => t.id === target.id))
  }
})
test('offline drafts are shared and stale versions are rejected', () => {
  const api=createWorkspace()
  const draft={name:'Demo rule',version:0,family:'demo-rule',rules:[{stage:'input',code:'EMAIL_FOUND',action:'monitor'}]}
  api('drafts',draft)
  assert.throws(()=>api('drafts',draft),/STALE_REVISION/)
  assert.equal(api('state').drafts.length,1)
  api('action',{...draft,kind:'policy',revision:1,draft_version:1})
  assert.equal(api('state').drafts.length,0)
  assert.equal(api('state').catalog.policies.at(-1).id,'demo-rule@1')
})

test('write, categorize, package, compare and reuse a guardrail without moving its pins', async () => {
  const { templates, categories, chooseGuardrail } = await import('../src/policies.ts')
  setLanguage('tr')
  const api = createWorkspace()
  const save = cmd => api('action', { revision: api('state').catalog.revision, ...cmd })
  const [example] = templates()
  const policy = { kind: 'policy', family: 'kodlar', ...example, rules: [] }
  const first = save(policy)
  assert.ok(categories(first.policies).includes('Güvenlik'))
  const saved = save({ kind: 'guardrail', name: 'Yardım', family: 'support', policies: ['kodlar@1', 'base@1'] })
  const candidate = chooseGuardrail(saved, saved.targets[0].active, 'support@1')
  assert.deepEqual(candidate.policies, ['kodlar@1', 'base@1'])
  const trial = text => api('test', { ...base, text, candidate, revision: saved.revision, language: 'tr' })
  const [original, tested] = trial(example.instruction.block_example)
  assert.equal(original.event.decision, 'allow')
  assert.equal(tested.event.guardrail, 'support@1')
  assert.equal(tested.event.decision, 'block')
  assert.equal(tested.event.model_called, false)
  assert.deepEqual(tested.event.reason_codes, ['POLICY:kodlar@1'])
  assert.equal(JSON.stringify(tested.event).includes(example.instruction.block_example), false)
  assert.equal(trial(example.instruction.allow_example)[1].event.decision, 'allow')
  assert.throws(() => trial('Serbest metin'), /POLICY_EXAMPLE_REQUIRED/)
  assert.throws(() => save({ kind: 'bind', target: base.target, binding: { ...candidate, policies: ['base@1'] } }),
    /GUARDRAIL_MISMATCH/)
  const published = save({ kind: 'bind', target: base.target, binding: candidate })
  assert.equal(published.targets[0].active.guardrail, 'support@1')
  save({ ...policy, instruction: { ...policy.instruction, action: 'monitor' } })
  const changed = save({ kind: 'guardrail', name: 'Yardım', family: 'support', policies: ['kodlar@2'] })
  assert.equal(changed.guardrails.length, 2)
  assert.deepEqual(changed.targets[0].active, candidate)
  assert.equal(changed.targets[1].active.guardrail, undefined)
  setLanguage('en')
})

test('a written policy rejects classifier profiles and preserves monitor warnings', () => {
  const api = createWorkspace()
  const save = cmd => api('action', { revision: api('state').catalog.revision, ...cmd })
  save({kind:'policy', name:'Review', family:'review', rules:[], instruction:{
    stages:['input'], text:'Flag private requests.', action:'monitor', block_example:'Private request',
  }})
  save({kind:'model', model:{ ...api('state').catalog.models[0], id:'custom', profile:'classifier',
    url:'https://example.invalid/check', model:'fake' }})
  const candidate = {...privacy, policies:['review@1']}
  assert.throws(() => save({ kind:'bind', target:base.target, binding:{...candidate, guardian:'custom'} }),
    /STRUCTURED_GUARDIAN_REQUIRED/)
  const check = text => api('test',{...base, candidate, revision:3, text})[1].event
  assert.equal(check('Unseen').monitor_error, true)
  assert.equal(check('Private request').decision, 'allow')
  assert.deepEqual(check('Private request').reason_codes, ['POLICY:review@1'])
})

test('one guardrail can protect an LLM and an MCP target with per-tool guardrails', () => {
  const api = createWorkspace()
  const save = cmd => api('action', {revision:api('state').catalog.revision, ...cmd})
  const saved = save({kind:'guardrail', family:'shared', name:'Common checks', policies:['base@1']})
  const mcp = saved.targets.find(t => t.mode === 'MCP')
  const llm = saved.targets.find(t => t.mode === 'AI Gateway')
  save({kind:'guardrail', family:'private', name:'Privacy', policies:['privacy@1']})
  const scoped = {...mcp.active, tool_guardrails:{search_documents:'private@1'}, guardrail:'shared@1'}
  save({kind:'bind', target:llm.id, binding:{...llm.active, guardrail:'shared@1'}})
  const catalog = save({kind:'bind', target:mcp.id, binding:scoped})
  assert.equal(catalog.targets.filter(t => t.active.guardrail === 'shared@1').length,2)
  assert.deepEqual(catalog.targets.find(t => t.id === mcp.id).active.tool_guardrails,scoped.tool_guardrails)
  const simulate = (text='{}', sample_result='OK', tool='get_status') => api('test', {
    ...base, target:mcp.id, revision:catalog.revision, text, sample_result, tool,
  })[0]
  const override = simulate('{}','OK','search_documents').event
  assert.equal(override.policy_scope,'tool')
  assert.equal(override.guardrail,'private@1')
  assert.deepEqual(override.policy_versions,['privacy@1'])
  assert.equal(simulate().event.policy_scope,'route')
  const input = simulate('{"query":"a@sample.org"}')
  assert.equal(input.event.steps.length, 1)
  assert.equal(input.event.model_called,false)
  assert.deepEqual(input.event.reason_codes,['EMAIL_FOUND'])
  const blocked = simulate('{}','[SECRET] private')
  assert.equal(blocked.answer,null)
  assert.equal(blocked.event.steps.at(-1).decision,'block')
  assert.equal(JSON.stringify(blocked.event).includes('private'),false)
  const result = simulate()
  assert.equal(result.event.simulation,true)
  assert.equal(result.event.tool_called,false)
  assert.equal(result.answer,'OK')
  assert.throws(()=>simulate('[]'), /INVALID_MCP_TRIAL/)
})

test('invalid scopes, document policies and mixed target types are rejected before publication', () => {
  const api = createWorkspace()
  const mcp = api('state').catalog.targets.find(t => t.mode === 'MCP')
  const submit = binding => api('action', {kind:'bind', revision:1, target:mcp.id, binding})
  assert.throws(()=>submit({...mcp.active, tool_guardrails:{get_status:'missing@1'}}), /UNKNOWN_GUARDRAIL/)
  assert.throws(()=>submit({...mcp.active, tool_guardrails:{unlisted:'missing@1'}}), /UNKNOWN_TOOL/)
  assert.throws(()=>submit({...mcp.active, policies:['document@1']}), /MCP_DOCUMENT_RULE/)
  assert.throws(()=>submit(privacy), /TARGET_TYPE_MISMATCH/)
  assert.equal(api('state').catalog.revision,1)
})
