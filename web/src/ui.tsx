import { Check, ChevronDown, CircleAlert, Copy, ShieldX, X, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  verdicts,
  type Catalog,
  type Change,
  type Draft,
  type Result,
  type Session,
  type Trial,
  type Verdict,
} from './domain.ts'
import { L, words } from './i18n.ts'

export const pages = words({
  home: ['Overview', 'Genel bakış'],
  lab: ['Playground', 'Playground'],
  logs: ['Decision logs', 'Karar kayıtları'],
  guardrails: ['Guardrails', 'Guardrail’ler'],
  policies: ['Policies', 'Politikalar'],
  targets: ['Targets', 'Hedefler'],
  mcp: ['MCP servers', 'MCP sunucuları'],
  models: ['Models', 'Modeller'],
  changes: ['Release history', 'Sürüm geçmişi'],
  guide: ['API guide', 'API rehberi'],
  settings: ['Settings', 'Ayarlar'],
})
export type Page = keyof typeof pages
export type Controls = {
  catalog: Catalog
  drafts: Draft[]
  saveDraft: (value: Draft, discard?: boolean) => Promise<boolean>
  session: Session
  busy: boolean
  save: (change: Change) => Promise<boolean>
  test: (t: Trial, signal?: AbortSignal) => Promise<Result[] | null>
  verify: (model: string) => Promise<void>
  lab: (target: string, policy?: string, guardrail?: string) => void
  notice: (msg: string, error?: boolean) => void
}
export function IconBox({ icon: Icon, tone = 'blue' }: { icon: LucideIcon; tone?: string }) {
  return (
    <span className={'iconbox ' + tone}>
      <Icon size={18} />
    </span>
  )
}
export function Head({ title, sub, children }: { title: string; sub: string; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      <div className="row wrap">{children}</div>
    </div>
  )
}
export function Select({
  value,
  onChange,
  children,
  label,
  icon: Icon,
  className = '',
}: {
  value: string
  onChange: (v: string) => void
  label: string
  children: ReactNode
  icon?: LucideIcon
  className?: string
}) {
  return (
    <div className={'select ' + className + (Icon ? ' with-icon' : '')}>
      {Icon && <Icon size={16} />}
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
      <ChevronDown size={15} />
    </div>
  )
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dial = ref.current!
    dial.showModal()
    return () => dial.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div>
        <div className="modal-head between">
          <h2>{title}</h2>
          <button aria-label={L('Close', 'Kapat')} className="icon" onClick={close}>
            <X />
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </dialog>
  )
}
export function Badge({ value }: { value: Verdict }) {
  const Icon = value === 'allow' ? Check : value === 'block' ? ShieldX : CircleAlert
  return (
    <span className={'badge ' + value}>
      <Icon size={13} />
      {verdicts[value]}
    </span>
  )
}
export function CopyButton({ value }: { value: string }) {
  const [copied, set] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      set(true)
      setTimeout(() => set(false), 1800)
    } catch {
      window.prompt(L('Select and copy the text', 'Metni seçip kopyalayın'), value)
    }
  }
  return (
    <button
      type="button"
      className="icon"
      aria-label={copied ? L('Copied', 'Kopyalandı') : L('Copy', 'Kopyala')}
      title={copied ? L('Copied', 'Kopyalandı') : L('Copy', 'Kopyala')}
      onClick={copy}
    >
      {copied ? <Check size={15} /> : <Copy size={15} />}
    </button>
  )
}
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children}
    </div>
  )
}
