import {
  Activity,
  Target as Aim,
  ArrowRight,
  BookOpen,
  Boxes,
  Check,
  ChevronRight,
  CircleAlert,
  FlaskConical,
  Globe2,
  History,
  Layers,
  LayoutDashboard,
  Menu,
  Moon,
  PanelLeft,
  RefreshCw,
  Settings2,
  Cable,
  ShieldCheck,
  Sun,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { workspaceActions } from './actions.ts'
import { explanation, request } from './api.ts'
import { Trace } from './components/Decisions.tsx'
import { localizedCatalog, type Catalog, type Draft, type Entry, type Session } from './domain.ts'
import { Guide } from './features/Guide.tsx'
import { Logs } from './features/Logs.tsx'
import { McpServers } from './features/McpServers.tsx'
import { Models } from './features/Models.tsx'
import { Dashboard } from './features/Overview.tsx'
import { Lab } from './features/Playground.tsx'
import { Guardrails } from './features/Guardrails.tsx'
import { Policies } from './features/Policies.tsx'
import { Changes } from './features/Releases.tsx'
import { Targets } from './features/Targets.tsx'
import { L, lang, persist, preference, setLanguage, type Language, type Theme } from './i18n.ts'
import type { Metrics } from './metrics.ts'
import { Empty, Head, pages, Select, type Page } from './ui.tsx'

const navigation = (): [string, [Page, LucideIcon][]][] => [
  [
    L('Workspace', 'Çalışma alanı'),
    [
      ['home', LayoutDashboard],
      ['lab', FlaskConical],
      ['logs', Activity],
    ],
  ],
  [
    L('Management', 'Yönetim'),
    [
      ['policies', Layers],
      ['guardrails', ShieldCheck],
      ['targets', Aim],
      ['models', Boxes],
      ['mcp', Cable],
      ['changes', History],
    ],
  ],
]

type State = { catalog: Catalog; drafts: Draft[]; events: Entry[]; session: Session }
type Snapshot = State & { metrics?: Metrics }
function currentPage(): Page {
  const name = typeof location === 'undefined' ? 'home' : location.hash.slice(1)
  return Object.hasOwn(pages, name) ? (name as Page) : 'home'
}
function Logo() {
  return (
    <div className="brand">
      <svg width="36" height="38" viewBox="0 0 36 38" fill="none" aria-hidden>
        <path fill="#a5dcff" d="M2 9 17 1q1-.6 2 0l14 8-8 4.7-7-4L10 14v13.2L2 32z" />
        <path fill="#35b9ff" d="m13 15.8 8-4.3 4 2.2 8-4.7v9.2l-12.3 7.2L13 21z" />
        <path fill="#5389ff" d="m13 23.5 7.7 4.5 5-3 7.5 4.4-12.5 7.3-7.7-4.4z" />
        <path fill="#99caff" d="m25.7 25 7.5-4.3v8.7z" />
      </svg>
      RailBind
    </div>
  )
}

export function App({ initialPage, initial }: { initialPage?: Page; initial?: Snapshot } = {}) {
  const [page, setPage] = useState(initialPage ?? currentPage)
  const [language, pick] = useState(lang)
  const [theme, themeState] = useState<Theme>(() =>
    typeof window !== 'undefined' && preference('theme', 'light') === 'dark' ? 'dark' : 'light',
  )
  const [menu, toggleMenu] = useState(false),
    [compact, collapse] = useState(false)
  const [snapshot, setSnapshot] = useState(initial)
  const [hours, period] = useState(24),
    [target, setTarget] = useState('')
  const [trace, open] = useState<Entry>(),
    [busy, wait] = useState(false)
  const [offline, unavailable] = useState(false),
    [loading, setLoading] = useState(false)
  const [msg, say] = useState<{ text: string; error: boolean }>()
  const [start, setup] = useState<{ target: string; policy?: string; guardrail?: string }>({ target: '' })
  const [filter, select] = useState({ target: '', reason: '' })
  const sequence = useRef(0)
  const catalog = useMemo(
    () => (snapshot ? localizedCatalog(snapshot.catalog) : null),
    [snapshot, language],
  )
  const notice = (text: string, error = false) => say({ text, error })
  function switchTheme(next: Theme) {
    persist('theme', next)
    themeState(next)
  }
  function switchLanguage(next: Language) {
    setLanguage(next)
    pick(next)
    say(undefined)
  }
  function onError(error: unknown) {
    notice(explanation(error), true)
  }
  async function refresh() {
    const ticket = ++sequence.current
    setLoading(true)
    try {
      const [result, stats] = await Promise.allSettled([
        request<State>('state'),
        page === 'home'
          ? request<Metrics>('metrics?hours=' + hours + '&target=' + encodeURIComponent(target))
          : Promise.resolve(undefined),
      ])
      if (ticket !== sequence.current) return
      if (result.status === 'rejected') throw result.reason
      setSnapshot({ ...result.value, metrics: stats.status === 'fulfilled' ? stats.value : undefined })
      unavailable(false)
    } catch (error) {
      if (ticket === sequence.current) {
        unavailable(true)
        onError(error)
      }
    } finally {
      if (ticket === sequence.current) setLoading(false)
    }
  }
  useEffect(() => {
    if (!msg) return
    const id = setTimeout(() => say(undefined), 5500)
    return () => clearTimeout(id)
  }, [msg])
  useEffect(() => {
    const route = () => {
      setPage(currentPage())
      toggleMenu(false)
      open(undefined)
      window.scrollTo(0, 0)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') toggleMenu(false)
    }
    window.addEventListener('hashchange', route)
    window.addEventListener('keydown', escape)
    return () => {
      window.removeEventListener('hashchange', route)
      window.removeEventListener('keydown', escape)
    }
  }, [])
  useEffect(() => {
    void refresh()
  }, [hours, target, page])
  useEffect(() => {
    const id = setInterval(() => {
      if (!document.hidden && !busy && !loading && !document.querySelector('dialog[open]'))
        void refresh()
    }, 30000)
    return () => clearInterval(id)
  }, [busy, loading, hours, target, page])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  useEffect(() => {
    document.documentElement.lang = language
    document.title = pages[page] + ' · RailBind'
  }, [page, language])

  function go(p: Page) {
    // A srcdoc preview can inherit its parent's URL. Keep embedded navigation local.
    if (location.protocol === 'about:' || location.protocol === 'blob:') {
      setPage(p)
      open(undefined)
      window.scrollTo(0, 0)
    } else location.hash = p
  }
  function navigate(p: Page) {
    if (p === 'logs') select({ target: '', reason: '' })
    if (p === 'lab') setup({ target: '' })
    go(p)
    toggleMenu(false)
  }
  const session = snapshot?.session
  function nav(p: Page, Icon: LucideIcon) {
    return (
      <button
        key={p}
        title={pages[p]}
        aria-label={pages[p]}
        aria-current={p === page ? 'page' : undefined}
        className={p === page ? 'active' : ''}
        onClick={() => navigate(p)}
      >
        <Icon />
        <span>{pages[p]}</span>
      </button>
    )
  }
  function languages(full = false) {
    return (
      <Select
        label={L('Language', 'Dil')}
        icon={Globe2}
        className={full ? '' : 'language'}
        value={language}
        onChange={(value) => switchLanguage(value as Language)}
      >
        <option value="en" lang="en">
          {full ? 'English' : 'EN'}
        </option>
        <option value="tr" lang="tr">
          {full ? 'Türkçe' : 'TR'}
        </option>
      </Select>
    )
  }
  function themes(full = false) {
    return (
      <div role="group" aria-label={L('Theme', 'Tema')} className="theme-picker">
        {(['light', 'dark'] as const).map((value) => {
          const name = value === 'light' ? L('Light', 'Açık') : L('Dark', 'Koyu')
          return (
            <button
              key={value}
              aria-pressed={value === theme}
              aria-label={name}
              title={name}
              onClick={() => switchTheme(value)}
            >
              {value === 'light' ? <Sun /> : <Moon />}
              {full && name}
            </button>
          )
        })}
      </div>
    )
  }
  function body() {
    if (!session || !catalog || !snapshot)
      return (
        <section className="panel formpanel">
          <h2>
            {offline
              ? L('Cannot connect to the API', 'API bağlantısı kurulamadı')
              : L('Loading workspace…', 'Çalışma alanı yükleniyor…')}
          </h2>
          {offline && <button onClick={() => void refresh()}>{L('Try again', 'Tekrar dene')}</button>}
        </section>
      )
    const revision = catalog.revision
    const ui = workspaceActions({
      catalog, session, busy, notice, language, refresh, wait, onError, drafts: snapshot.drafts ?? [],
      replaceCatalog: (updated) => setSnapshot(prev => prev ? { ...prev, catalog: updated } : prev),
      lab: (target, policy, guardrail) => {
        setup({ target, policy, guardrail })
        go('lab')
      },
    })
    const { metrics, events } = snapshot
    const canTest = catalog.targets.length > 0
    const data = {
      catalog,
      events,
      now: metrics?.end ?? Date.now(),
      hours,
      period,
      open,
      target,
      setTarget,
      canTest,
    }
    switch (page) {
      case 'home':
        return !metrics ? (
          <section className="panel formpanel">
            <h1>{pages.home}</h1>
            <p>
              {loading
                ? L('Loading metrics…', 'Ölçümler yükleniyor…')
                : L(
                    'Traffic metrics are unavailable. Other tools are still accessible.',
                    'Trafik ölçümlerine ulaşılamıyor. Diğer araçları kullanabilirsiniz.',
                  )}
            </p>
            {!loading && <button onClick={() => void refresh()}>{L('Retry', 'Yeniden dene')}</button>}
          </section>
        ) : (
          <Dashboard
            data={{ ...data, metrics }}
            goLab={() => navigate('lab')}
            logs={(target, reason) => {
              select({ target, reason })
              go('logs')
            }}
          />
        )
      case 'lab':
        return data.canTest ? (
          <Lab ui={ui} start={start} />
        ) : (
          <section className="panel">
            <Empty
              title={L('Create a target before testing', 'Test için bir hedef ekleyin')}
            />
          </section>
        )
      case 'logs':
        return <Logs mode={session.production ? 'production' : session.mode} data={data} filter={filter} />
      case 'guardrails':
        return <Guardrails ui={ui} />
      case 'policies':
        return <Policies ui={ui} />
      case 'targets':
        return <Targets ui={ui} />
      case 'mcp':
        return <McpServers ui={ui} />
      case 'models':
        return <Models ui={ui} />
      case 'changes':
        return <Changes c={catalog} />
      case 'guide':
        return <Guide />
      case 'settings':
        return (
          <>
            <Head
              title={pages.settings}
              sub={L(
                'Display preferences are saved on this device.',
                'Görünüm tercihleri bu cihazda saklanır.',
              )}
            />
            <section className="panel settings">
              <div className="between">
                <h3>{L('Language', 'Dil')}</h3>
                {languages(true)}
              </div>
              <div className="between">
                <h3>{L('Theme', 'Tema')}</h3>
                {themes(true)}
              </div>
              <div className="between">
                <div>
                  <h3>{L('Access management', 'Erişim yönetimi')}</h3>
                  <p>{L('Authentication and authorization are handled by external gateways.',
                    'Kimlik doğrulama ve yetkilendirme dış gateway’lerde yürütülür.')}</p>
                </div>
              </div>
              <div className="between">
                <div>
                  <h3>{L('Workspace', 'Çalışma alanı')}</h3>
                  <p>
                    {session.tenant}{session.site && ` · ${session.site}`} · RailBind 0.10.0 · r{revision}
                  </p>
                </div>
                <button onClick={() => navigate('guide')}>
                  {pages.guide}
                  <ArrowRight />
                </button>
              </div>
              <div className="between">
                <h3>{L('Configuration changes', 'Yapılandırma değişiklikleri')}</h3>
                <p>{L('Apply after preview', 'Önizlemeden sonra uygula')}</p>
              </div>
              <div className="between">
                <h3>{L('Document processing', 'Belge işleme')}</h3>
                <p>
                  {session.mode === 'offline'
                    ? L('Local text search · TXT', 'Yerel metin araması · TXT')
                    : session.files
                    ? L('Configured', 'Yapılandırıldı')
                    : L('Not configured', 'Yapılandırılmadı')}
                </p>
              </div>
              <div className="between">
                <h3>{L('Decision log retention', 'Karar kaydı saklama süresi')}</h3>
                <p>
                  {session.mode === 'offline'
                    ? L('Until you reload or close this page', 'Sayfa yenilenene veya kapatılana kadar')
                    : session.retention + L(' days', ' gün') + (session.production
                      ? L(' minimum · unconfirmed events are held', ' asgari · onaysız kayıtlar korunur')
                      : '')}
                </p>
              </div>
            </section>
          </>
        )
    }
  }
  const groups = navigation()
  const status = offline
      ? L('Connection lost', 'Bağlantı yok')
      : !session
        ? L('Connecting', 'Bağlanıyor')
        : session.mode === 'offline'
          ? L('Offline demo', 'Çevrimdışı demo')
        : session.production
          ? L('Production', 'Üretim')
          : L('Development', 'Geliştirme')
  return (
    <div className={'shell' + (menu ? ' menu-open' : '') + (compact ? ' compact' : '')}>
      {menu && (
        <button
          className="scrim"
          aria-label={L('Close menu', 'Menüyü kapat')}
          onClick={() => toggleMenu(false)}
        />
      )}
      <aside>
        <div className="brand-wrap">
          <Logo />
          <span className="release">v0.10.0</span>
          <button
            className="icon mobile"
            aria-label={L('Close', 'Kapat')}
            onClick={() => toggleMenu(false)}
          >
            <X />
          </button>
        </div>
        <nav>
          {groups.map(([group, links]) => (
            <div key={group}>
              <h5>{group}</h5>
              {links.map(([p, I]) => nav(p, I))}
            </div>
          ))}
        </nav>
        <div className="side-end">
          <nav>
            {nav('guide', BookOpen)}
            {nav('settings', Settings2)}
          </nav>
          <button className="status" onClick={() => navigate('settings')} title={status}>
            <span className={'dot' + (offline ? ' red' : '')} />
            <span>{status}</span>
            <ChevronRight size={15} />
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header>
          <div className="row breadcrumb">
            <button
              className="icon desktop"
              aria-label={L('Toggle sidebar', 'Kenar çubuğunu değiştir')}
              onClick={() => collapse(!compact)}
            >
              <PanelLeft />
            </button>
            <button
              className="icon mobile"
              aria-label={L('Open menu', 'Menüyü aç')}
              onClick={() => toggleMenu(true)}
            >
              <Menu />
            </button>
            <span className="divider" />
            <span className="crumb">
              {groups.find(([, links]) => links.some(([k]) => k === page))?.[0] ?? 'RailBind'}
            </span>
            <ChevronRight className="crumb" size={14} />
            <strong>{pages[page]}</strong>
          </div>
          <div className="row toolbar">
            <button
              className="icon refresh"
              title={L('Refresh', 'Yenile')}
              aria-label={L('Refresh', 'Yenile')}
              disabled={loading || busy}
              onClick={() => void refresh()}
            >
              <RefreshCw size={17} />
            </button>
            {languages()}
            {themes()}
            <span className="divider" />
            <button className="avatar" aria-label={pages.settings} onClick={() => navigate('settings')}>
              {'RB'}
            </button>
          </div>
        </header>
        <main key={page}>
          {session?.mode === 'offline' && (
            <div className="sample-strip">
              <FlaskConical size={17}/>
              <strong>{L('Offline demo', 'Çevrimdışı demo')} · v0.10.0</strong>
              <span>{L('Sample traffic and models. Reload to reset.',
                'Trafik ve modeller örnektir. Yenileyince sıfırlanır.')}</span>
            </div>
          )}
          {offline && snapshot && (
            <p className="note" role="alert">
              {L(
                'The API is unreachable. Displaying the last successful update.',
                'API bağlantısı kesildi. Son başarılı güncelleme gösteriliyor.',
              )}
            </p>
          )}
          {body()}
        </main>
      </div>
      {trace && catalog && <Trace entry={trace} catalog={catalog} close={() => open(undefined)} />}
      {msg &&
        createPortal(
          <div role="status" className={'toast' + (msg.error ? ' error' : '')}>
            {msg.error ? <CircleAlert /> : <Check />}
            {msg.text}
          </div>,
          document.querySelector('dialog[open]') ?? document.body,
        )}
    </div>
  )
}
