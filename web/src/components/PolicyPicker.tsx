import { useState } from 'react'
import { family, stages, type Catalog, type Policy } from '../domain.ts'
import { L, locale } from '../i18n.ts'
import { categories, categoryOf } from '../policies.ts'
import { Select } from '../ui.tsx'

export function PolicyPicker({ catalog, ids, change }: {
  catalog: Catalog
  ids: string[]
  change: (ids: string[]) => void
}) {
  const [query, search] = useState('')
  const groups = new Map<string, Policy[]>()
  for (const p of catalog.policies) {
    if (p.archived) continue
    const key = family(p.id)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(p)
  }
  const options = [...groups.values()].map(versions =>
    versions.find(p => ids.includes(p.id)) ?? versions.at(-1)!)
  const visible = options.filter(p =>
    [categoryOf(p), p.name, p.id, p.instruction?.text].join(' ').toLocaleLowerCase(locale())
      .includes(query.trim().toLocaleLowerCase(locale())))
  return (
    <div className="stack-sm">
      <div className="between wrap">
        <strong>{L('Policy versions', 'Politika sürümleri')}</strong>
        <span className="tag blue">{ids.length} / 12</span>
      </div>
      {options.length > 5 && <input type="search" value={query} onChange={e => search(e.target.value)}
        aria-label={L('Find policy', 'Politika bul')} placeholder={L('Policy or category', 'Politika veya kategori')} />}
      {!visible.length && <p className="help">{L('No matches', 'Eşleşme yok')}</p>}
      <div className="checks policy-picker">
        {categories(visible).map(category => (
          <section key={category}>
            <h4>{category}</h4>
            {visible.filter(p => categoryOf(p) === category).map(p => {
              const key = family(p.id)
              const active = ids.includes(p.id)
              const update = (next?: string) => change([
                ...ids.filter(v => family(v) !== key), ...(next ? [next] : []),
              ])
              return (
                <div className="between" key={key}>
                  <label className="check">
                    <input type="checkbox" checked={active} disabled={!active && ids.length >= 12}
                      onChange={() => update(active ? undefined : p.id)} />
                    <span>{p.name}
                      {p.instruction && <small>{p.instruction.stages.map(s => stages[s]).join(' · ')}
                        {' · '}{p.instruction.action === 'block' ? L('Block','Engelle') : L('Monitor','İzle')}</small>}
                    </span>
                  </label>
                  {active ? <Select className="small" value={p.id}
                    label={p.name + L(' version', ' sürümü')} onChange={update}>
                    {groups.get(key)!.map(v => <option value={v.id} key={v.id}>v{v.id.split('@')[1]}</option>)}
                  </Select> : <span className="help">v{p.id.split('@')[1]}</span>}
                </div>
              )
            })}
          </section>
        ))}
      </div>
    </div>
  )
}
