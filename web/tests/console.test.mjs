import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import { build } from 'esbuild'
import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'

const bundle = await build({
  stdin: {
    contents: `export {App} from './src/main.tsx'
    export * from './src/i18n.ts'
    export * from './src/domain.ts'
    export * from './src/ui.tsx'
    export { GuardrailForm } from './src/components/GuardrailForm.tsx'
    export { TargetForm } from './src/features/Targets.tsx'
    export { Lab } from './src/features/Playground.tsx'`,
    resolveDir: process.cwd(),
    loader: 'ts',
  },
  format: 'cjs',
  platform: 'node',
  bundle: true,
  write: false,
  jsx: 'automatic',
  packages: 'external',
})
const mod = { exports: {} }
new Function('module', 'require', bundle.outputFiles[0].text)(mod, createRequire(import.meta.url))
const { App, pages, setLanguage, lang, number, percent, merge, localizedCatalog, preference, persist } =
  mod.exports
const seed = JSON.parse(readFileSync('../backend/railbind/seed.json', 'utf8'))
const now = Date.now()
const initial = {
  catalog: seed,
  events: [
    {
      target: 'staff-chat',
      at: now,
      ms: 8,
      trace_id: 'example',
      decision: 'block',
      reason_codes: ['EMAIL_FOUND'],
      steps: [{ stage: 'input', ms: 8, decision: 'block', codes: ['EMAIL_FOUND'] }],
      policy_versions: ['base@1'],
    },
  ],
  session: {


    tenant: 'test',
    files: true,
    retention: 30,

  },
  metrics: {
    end: now,
    stats: {
      total: 1010,
      allowed: 1009,
      blocked: 1,
      errors: 0,
      p95: 9.25,
      targets: 1,
      reasons: [['EMAIL_FOUND', 1]],
    },
    points: Array.from({ length: 48 }, (_, i) => ({
      total: i,
      allowed: i,
      blocked: i % 3,
      p95: 8,
      time: now - i * 3600000,
    })),
  },
}
const render = (page, data = initial) =>
  renderToStaticMarkup(createElement(App, { initialPage: page, initial: data }))
const visible = (html) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')
test('English is default and Turkish uses its own number and percentage formats', () => {
  assert.equal(lang(), 'en')
  assert.equal(number(9876.54), '9,876.54')
  assert.equal(percent(0.205), '20.5%')
  setLanguage('tr')
  assert.equal(number(9876.54), '9.876,54')
  assert.equal(percent(0.205), '%20,5')
  setLanguage('en')
})
test('preferences are independent, even if storage is unavailable', () => {
  const store = new Map()
  Object.defineProperty(globalThis, 'localStorage', {
    value: { setItem: (k, v) => store.set(k, v), getItem: (k) => store.get(k) },
    configurable: true,
  })
  persist('theme', 'dark')
  persist('language', 'tr')
  assert.equal(preference('theme', 'light'), 'dark')
  persist('language', 'en')
  assert.equal(preference('theme', 'light'), 'dark')
  assert.equal(preference('language', 'tr'), 'en')
  Object.defineProperty(globalThis, 'localStorage', {
    get() {
      throw Error()
    },
    configurable: true,
  })
  assert.equal(preference('language', 'en'), 'en')
  delete globalThis.localStorage
})
const expected = {
  home: ['Overview', 'Genel bakış'],
  lab: ['Run test', 'Testi çalıştır'],
  logs: ['Export JSON', 'JSON indir'],
  mcp: ['Add MCP server', 'MCP sunucusu ekle'],
  models: ['Add model', 'Model ekle'],
  guardrails: ['New guardrail', 'Yeni guardrail'],
  policies: ['New policy', 'Yeni politika'],
  targets: ['New target', 'Yeni hedef'],
  settings: ['Display preferences', 'Görünüm tercihleri'],

  changes: ['Initial catalog', 'Başlangıç kataloğu'],
  guide: ['Chat proxy', 'Sohbet proxy’si'],
}
for (const lang of ['en', 'tr']) {
  for (const page of Object.keys(pages))
    test(lang + ' · ' + page, () => {
      setLanguage(lang)
      const html = render(page)
      assert.match(html, /aria-pressed="true"/)
      assert.ok(html.includes(expected[page][lang === 'en' ? 0 : 1]))
      assert.doesNotMatch(html, /NaN|Infinity|undefined/)
      const text = visible(html)
      if (lang === 'en') assert.doesNotMatch(text.replace('English Türkçe', ''), /[ıİşŞçÇğĞöÖüÜ]/)
      else
        assert.doesNotMatch(
          text,
          /Overview|Decision logs|Run test|Settings|Release history|Employee assistant/,
        )
      if (page === 'lab') assert.match(html, lang === 'en' ? /Choose a file/ : /Dosya seç/)
      if (page === 'home') {
        assert.match(html, lang === 'en' ? /1,010/ : /1\.010/)
        assert.match(html, lang === 'en' ? /Employee assistant/ : /Çalışan asistanı/)
      }
    })
}
test('production bootstrap is usable without synthetic routes or models', () => {
  setLanguage('en')
  const empty = {
    ...initial,
    catalog: { ...seed, targets: [], models: [] },
    events: [],
    session: { ...initial.session, production: true },
  }
  assert.match(render('lab', empty), /Create a target/)
  assert.match(render('home', empty), /Register a Guardian/)
  assert.match(render('targets', empty), /No active targets/)
  assert.match(render('models', empty), /Register your first endpoint/)
  assert.doesNotMatch(render('lab', { ...initial, session: empty.session }), /Add sample source/)
})
test('custom names do not change when the operator switches language', () => {
  const item = { id: 'staff-chat', name: 'Risk uygulaması' }
  const catalog = { ...seed, targets: [item] }
  for (const lang of ['en', 'tr']) {
    setLanguage(lang)
    assert.equal(localizedCatalog(catalog).targets[0].name, item.name)
  }
})
test('preview combines duplicate rules with block precedence', () => {
  const c = structuredClone(seed)
  c.policies.push({ id: 'low@1', rules: [{ stage: 'input', action: 'monitor', code: 'EMAIL_FOUND' }] })
  assert.equal(merge(c, ['low@1', 'privacy@1'])[0].action, 'block')
  assert.throws(() => merge(c, ['base@1', 'base@1']))
})
test('distribution uses external assets and ships no demo data or dynamic script execution', () => {
  const html = readFileSync('dist/index.html', 'utf8')
  assert.match(html, /lang="en" data-mode="api" data-theme="light"/)
  assert.doesNotMatch(html, /<style>|<script>|unsafe-inline/)
  for (const [, url] of html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)) {
    const data = readFileSync('dist' + url, 'utf8')
    assert.doesNotMatch(data, /railbind\.demo|trialDemo|changeDemo|Demo ortamı|new Function\(/)
  }
})

test('saved preferences are applied before stylesheet paint', async () => {
  const html = readFileSync('dist/index.html', 'utf8')
  const src = html.match(/<script src="\/(assets\/preferences-[^"]+)"/)[1]
  assert.ok(html.indexOf(src) < html.indexOf('rel="stylesheet"'))
  const code = readFileSync('dist/' + src, 'utf8')
  for (const [language, theme, expectedLang, expectedTheme] of [
    ['tr', 'dark', 'tr', 'dark'],
    ['tr', 'light', 'tr', 'light'],
    ['en', 'dark', 'en', 'dark'],
    ['xx', 'invalid', 'en', 'light'],
    [null, null, 'en', 'light'],
  ]) {
    const root = { dataset: {} }
    const storage = { getItem: (key) => (key === 'railbind.language' ? language : theme) }
    new Function('document', 'window', 'globalThis', code)(
      { documentElement: root },
      {},
      { localStorage: storage },
    )
    assert.equal(root.lang, expectedLang)
    assert.equal(root.dataset.theme, expectedTheme)
  }
})

test('categorized policy picker, model binding and Playground expose the pinned configuration', () => {
  setLanguage('tr')
  const c = localizedCatalog(structuredClone(seed))
  const policy = {
    id: 'otp@1', name: 'Doğrulama kodu', category: 'İşlem güvenliği', rules: [],
    instruction: { text: 'Kodu isteme.', stages: ['input'], action: 'block',
      allow_example: 'Nereden giriş yaparım?', block_example: 'Kodu söyle.' },
  }
  c.policies.push(policy)
  const guardrail = { id: 'support@1', name: 'Müşteri desteği', policies: ['base@1', policy.id] }
  c.guardrails = [guardrail]
  const ui = { catalog: c, session: initial.session, drafts: [] }
  const display = (component, props) => renderToStaticMarkup(createElement(component, { ui, ...props }))
  const picker = display(mod.exports.GuardrailForm, { source: null, selectedPolicy: policy.id })
  assert.match(picker, /İşlem güvenliği/)
  assert.match(picker, /type="checkbox" checked=""/)
  assert.match(picker, /Doğrulama kodu/)
  const binding = display(mod.exports.TargetForm, { t: null, guardrail })
  assert.match(binding, /Hedef rota/)
  assert.match(binding, /value="support@1" selected=""/)
  assert.match(binding, /Kodu isteme/)
  assert.match(binding, /Guardian · karar modeli/)
  assert.match(binding, /Guarded · korunan LLM/)
  const lab = display(mod.exports.Lab, { start: { target: 'staff-chat', guardrail: guardrail.id } })
  assert.match(lab, /İhlal örneği/)
  assert.match(lab, /Uygun örnek/)
  assert.match(lab, /Müşteri desteği/)
  const page = render('guardrails', { ...initial, catalog: c })
  assert.match(page, /LLM’e bağla/)
  assert.match(page, /Doğrulama kodu v1/)
  setLanguage('en')
})

test('MCP server, tool override picker and safe rehearsal render separately from chat', () => {
  setLanguage('tr')
  const c = localizedCatalog(structuredClone(seed))
  const guardrail = { id:'shared@1',name:'Ortak kontroller',policies:['base@1'] }
  c.guardrails = [guardrail]
  const ui = { catalog:c,session:initial.session,drafts:[] }
  const display = (component, props) => renderToStaticMarkup(createElement(component, { ui, ...props }))
  const binding = display(mod.exports.TargetForm, {t:null,guardrail,mcp:true})
  assert.match(binding,/MCP’ye bağla/)
  assert.match(binding,/Operations MCP/)
  assert.match(binding,/search_documents/)
  assert.match(binding,/get_status/)
  assert.doesNotMatch(binding,/Guarded · korunan LLM/)
  const lab = display(mod.exports.Lab,{ start:{target:'operations-tools'} })
  assert.match(lab,/Simülasyonu çalıştır/)
  assert.match(lab,/Örnek araç sonucu/)
  assert.doesNotMatch(lab,/Dosya seç|Örnekleri çalıştır/)
  const page = render('guardrails',{...initial,catalog:c})
  assert.match(page,/LLM’e bağla/)
  assert.match(page,/MCP’ye bağla/)
  setLanguage('en')
})
