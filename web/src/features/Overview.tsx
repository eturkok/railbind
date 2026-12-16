import {
  Activity,
  ArrowRight,
  FlaskConical,
  ShieldCheck,
  ShieldX,
  Timer,
  type LucideIcon,
} from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { clock, date, labels, number } from '../domain.ts'
import { L, percent } from '../i18n.ts'
import { HOUR, type Metrics } from '../metrics.ts'
import { Empty, Head, IconBox, Select } from '../ui.tsx'
import { Impact } from '../components/Impact.tsx'
import { Period, Table } from '../components/Decisions.tsx'
import type { Data } from '../metrics.ts'

type Series = Metrics['points']
const inks = Array.from({ length: 5 }, (_, i) => 'var(--ink' + (i + 1) + ')')
const prettyTime = (t: number, hours: number) => (hours > 24 ? date(t) : clock(t).slice(0, 5))
const pct = (x: number, y: number) => percent(y ? x / y : 0)

function line(values: number[], w: number, h: number, max: number, floor = 0) {
  const step = w / (values.length - 1)
  const ys = values.map((val) => h - ((val - floor) / (max - floor || 1)) * h)
  let path = 'M0 ' + ys[0]
  for (let i = 1; i < ys.length; i++) {
    const x = step * i,
      y = ys[i],
      prev = ys[i - 1]
    const slope = (idx: number) => {
      const a = ys[idx] - ys[idx - 1],
        b = ys[idx + 1] - ys[idx]
      return a * b > 0 ? Math.sign(a) * Math.min(Math.abs(a), Math.abs(b)) * 0.38 : 0
    }
    path +=
      ' C' +
      (x - step * 0.62) +
      ' ' +
      (prev + slope(i - 1)) +
      ' ' +
      (x - step * 0.38) +
      ' ' +
      (y - slope(i)) +
      ' ' +
      x +
      ' ' +
      y
  }
  return path
}
function Spark({ values, id }: { values: number[]; id: string }) {
  const hi = Math.max(...values),
    lo = Math.min(...values)
  if (!hi) return null
  const path = line(values, 120, 35, hi, lo * 0.85)
  return (
    <svg className="spark" viewBox="0 -3 120 44" preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".21" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".01" />
        </linearGradient>
      </defs>
      <path d={path + ' L120 41 L0 41 Z'} fill={'url(#' + id + ')'} />
      <path
        d={path}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        vectorEffect="non-scaling-stroke"
        strokeLinecap="round"
      />
    </svg>
  )
}
function Kpi({
  name,
  value,
  detail,
  icon,
  color,
  data,
  unit,
}: {
  name: string
  value: number
  detail: ReactNode
  icon: LucideIcon
  color: string
  data: number[]
  unit?: string
}) {
  return (
    <section className={'panel kpi ' + color}>
      <div className="row">
        <IconBox icon={icon} tone={color} />
        <span>{name}</span>
      </div>
      <div className="kpi-num">
        {number(value)}
        {unit && <small> {unit}</small>}
      </div>
      <div className="kpi-detail">{detail}</div>
      <Spark id={color} values={data} />
    </section>
  )
}
function Traffic({
  points,
  hours,
  now,
  selector,
}: {
  points: Series
  hours: number
  now: number
  selector: ReactNode
}) {
  const [hover, set] = useState<number | null>(null)
  const high = Math.max(...points.map((p) => p.total), 4)
  const base = 10 ** Math.floor(Math.log10(high / 4))
  const max = Math.ceil(high / (4 * base)) * base * 4
  const pos = hover === null ? null : points[hover]
  const x = ((hover ?? 0) / (points.length - 1)) * 100
  return (
    <section className="panel traffic">
      <div className="between">
        <h2>{L('Request traffic', 'İstek trafiği')}</h2>
        {selector}
      </div>
      <div className="legend">
        <span>
          <i />
          {L('Total requests', 'Toplam istek')}
        </span>
        <span>
          <i />
          {L('Blocked', 'Engellenen')}
        </span>
      </div>
      <div className="plotwrap">
        {!points.some((p) => p.total) && (
          <span className="plot-empty">{L('No traffic for this period', 'Bu dönemde trafik yok')}</span>
        )}
        <div
          className="plot"
          tabIndex={0}
          role="group"
          aria-label={L(
            'Request history. Use arrow keys to explore.',
            'Zaman grafiği. Ok tuşlarıyla inceleyin.',
          )}
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            set(
              Math.max(
                0,
                Math.min(
                  points.length - 1,
                  Math.round(((e.clientX - r.left) / r.width) * (points.length - 1)),
                ),
              ),
            )
          }}
          onPointerLeave={() => set(null)}
          onBlur={() => set(null)}
          onFocus={() => set(points.length - 1)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowRight') set(Math.min(points.length - 1, (hover ?? 0) + 1))
            if (e.key === 'ArrowLeft') set(Math.max(0, (hover ?? 1) - 1))
          }}
        >
          {[0, 1, 2, 3, 4].map((i) => (
            <div className="gridline" key={i} style={{ top: i * 25 + '%' }}>
              <span>{number((max * (4 - i)) / 4)}</span>
            </div>
          ))}
          <svg viewBox="0 0 680 200" preserveAspectRatio="none" aria-hidden>
            <defs>
              <linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
                <stop stopColor="#4077ff" stopOpacity=".23" />
                <stop offset="1" stopColor="#4077ff" stopOpacity=".015" />
              </linearGradient>
            </defs>
            {(['total', 'blocked'] as const).map((key, i) => {
              const d = line(
                points.map((p) => p[key]),
                680,
                200,
                max,
              )
              if (!points.some((p) => p[key])) return null
              return (
                <g key={key}>
                  {i === 0 && <path fill="url(#area)" d={d + ' L680 200 L0 200 Z'} />}
                  <path
                    d={d}
                    fill="none"
                    stroke={i === 0 ? 'var(--primary)' : 'var(--red)'}
                    strokeWidth={i === 0 ? 2.5 : 2}
                    strokeLinecap="round"
                    vectorEffect="non-scaling-stroke"
                  />
                </g>
              )
            })}
          </svg>
          {pos && (
            <>
              <div className="marker" style={{ left: x + '%' }}>
                <i style={{ bottom: (pos.total / max) * 100 + '%' }} />
                <i style={{ bottom: (pos.blocked / max) * 100 + '%' }} />
              </div>
              <div
                className="tip"
                aria-live="polite"
                style={x > 55 ? { right: 100 - x + 1 + '%' } : { left: x + 1 + '%' }}
              >
                <strong>
                  {date(pos.time)} · {clock(pos.time).slice(0, 5)}
                </strong>
                <p>
                  {L('Total ', 'Toplam ')}
                  <b>{number(pos.total)}</b>
                </p>
                <p>
                  {L('Blocked ', 'Engel ')}
                  <b>{number(pos.blocked)}</b>
                </p>
              </div>
            </>
          )}
        </div>
        <div className="axis">
          {Array.from({ length: 7 }, (_, i) => (
            <span key={i}>{prettyTime(now - ((6 - i) * hours * HOUR) / 6, hours)}</span>
          ))}
        </div>
      </div>
    </section>
  )
}
function Donut({ stats, filter }: { stats: Metrics['stats']; filter: (v: string) => void }) {
  let offset = 0
  const [hover, set] = useState<number | null>(null)
  return (
    <section className="panel donut">
      <h2>{L('Block reasons', 'Engelleme nedenleri')}</h2>
      {stats.blocked ? (
        <div className="donut-body">
          <div className="wheel">
            <svg viewBox="0 0 120 120" aria-label={number(stats.blocked) + L(' blocks', ' engel')}>
              {stats.reasons.map(([key, n], i) => {
                const len = (n / stats.blocked) * 100,
                  at = offset
                offset += len
                const gap = stats.reasons.length === 1 ? 0 : Math.min(len * 0.15, 0.65)
                return (
                  <circle
                    key={key}
                    cx="60"
                    cy="60"
                    r="51"
                    pathLength="100"
                    fill="none"
                    stroke={inks[i % inks.length]}
                    strokeWidth={hover === i ? 15 : 12}
                    strokeDasharray={String(len - gap) + ' ' + (100 - len + gap)}
                    strokeDashoffset={-at}
                    transform="rotate(-90 60 60)"
                    onMouseEnter={() => set(i)}
                    onMouseLeave={() => set(null)}
                    onClick={() => filter(key)}
                  />
                )
              })}
            </svg>
            <div>
              <strong>
                {number(hover !== null ? (stats.reasons[hover]?.[1] ?? stats.blocked) : stats.blocked)}
              </strong>
              <span>{hover === null ? L('Total blocked', 'Toplam engel') : L('Records', 'Kayıt')}</span>
            </div>
          </div>
          <div className="reasons">
            {stats.reasons.map(([key, n], i) => (
              <button
                className="reason"
                key={key}
                onMouseEnter={() => set(i)}
                onMouseLeave={() => set(null)}
                onClick={() => filter(key)}
              >
                <i style={{ background: inks[i % inks.length] }} />
                <span>{labels[key] ?? key.replace(/^POLICY:/, '')}</span>
                <b>{pct(n, stats.blocked)}</b>
              </button>
            ))}
          </div>
        </div>
      ) : (
        <Empty title={L('No blocked requests', 'Engellenen istek yok')}>
          <p>{L('No blocks were recorded for this period.', 'Bu aralıkta bir engel kaydedilmedi.')}</p>
        </Empty>
      )}
    </section>
  )
}
export function Dashboard({
  data,
  goLab,
  logs,
}: {
  data: Data
  goLab: () => void
  logs: (target: string, reason: string) => void
}) {
  const { events, catalog, now, hours, open } = data
  const {
    target,
    setTarget: set,
    metrics: { stats, points },
  } = data
  const rows = useMemo(
    () => events.filter((e) => (!target || e.target === target) && e.at >= now - hours * HOUR),
    [events, target, now, hours],
  )
  const mini = points
  return (
    <>
      <Head
        title={L('Overview', 'Genel bakış')}
        sub={L(
          'Monitor model traffic and policy decisions.',
          'Model trafiğini ve politika kararlarını izleyin.',
        )}
      >
        <Period {...data} />
        <button className="primary" disabled={!data.canTest} onClick={goLab}>
          <FlaskConical />
          {L('Open Playground', 'Playground’u aç')}
        </button>
      </Head>
      {!catalog.targets.length && (
        <p className="note">
          {L(
            'Register a Guardian and a Guarded model, then create a target to start inspecting requests.',
            'İstekleri denetlemek için önce Guardian ve Guarded modellerini kaydedin, ardından bir hedef oluşturun.',
          )}
        </p>
      )}
      <div className="kpis">
        <Kpi
          name={L('Total requests', 'Toplam istek')}
          icon={Activity}
          value={stats.total}
          color="blue"
          data={mini.map((p) => p.total)}
          detail={
            stats.errors
              ? stats.errors + L(' errors', ' hata')
              : stats.targets + L(stats.targets === 1 ? ' target' : ' targets', ' hedef')
          }
        />
        <Kpi
          name={L('Allowed', 'İzin verilen')}
          icon={ShieldCheck}
          value={stats.allowed}
          color="green"
          data={mini.map((p) => p.allowed)}
          detail={pct(stats.allowed, stats.total)}
        />
        <Kpi
          name={L('Blocked', 'Engellenen')}
          icon={ShieldX}
          value={stats.blocked}
          color="coral"
          data={mini.map((p) => p.blocked)}
          detail={pct(stats.blocked, stats.total)}
        />
        <Kpi
          name={L('P95 latency', 'P95 gecikme')}
          icon={Timer}
          value={stats.p95}
          color="purple"
          unit="ms"
          data={mini.map((p) => p.p95)}
          detail={L('Decision time', 'Karar süresi')}
        />
      </div>
      <div className="charts">
        <Traffic
          points={points}
          hours={hours}
          now={now}
          selector={
            <Select
              label={L('Filter by target', 'Hedef filtresi')}
              value={target}
              onChange={set}
              className="small"
            >
              <option value="">{L('All targets', 'Tüm hedefler')}</option>
              {catalog.targets.map((t) => (
                <option value={t.id} key={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          }
        />
        <Donut stats={stats} filter={(r) => logs(target, r)} />
      </div>
      <Impact rows={rows} />
      <section className="panel results">
        <div className="section-head between">
          <h2>{L('Recent decisions', 'Son kararlar')}</h2>
          <button className="link" onClick={() => logs(target, '')}>
            {L('View all ', 'Tümünü gör ')}
            <ArrowRight size={16} />
          </button>
        </div>
        <Table catalog={catalog} rows={rows.slice(0, 6)} open={open} />
      </section>
    </>
  )
}
