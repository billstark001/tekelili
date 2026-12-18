import { names, relevant } from './search.js'
import {
  graph,
  scene,
  label,
  position,
  placeLabel,
  view,
  outsideLabel,
  type Panel,
} from './state.js'
import { map } from './canvas.js'
import { t } from './i18n.js'
import type { Edge } from './layout.js'
import { Button } from './controls.js'

export function Locate({ id, name }: { id: string; name: string }) {
  return (
    <Button action="locate" id={id} title={t('locate', { name })} click={() => map.locate(id)} symbol="pin">
      {name}
    </Button>
  )
}
function Section({
  kind,
  title,
  edges,
  areas,
}: {
  kind: string
  title: string
  edges: Edge[]
  areas?: Map<string, string[]>
}) {
  const unique = [...new Map(edges.map((e) => [e.id, e])).values()]
  if (!unique.length) return null
  const other = scene.value.multiple
  unique.sort(
    (a, b) => Number(relevant(b)) - Number(relevant(a)) || Number(other.has(b.id)) - Number(other.has(a.id)),
  )
  return (
    <section class="block" data-kind={kind}>
      <h3>
        {title} <small>{unique.length}</small>
      </h3>
      {unique.map((e) => (
        <button
          key={e.id}
          class={'original ' + (relevant(e) ? 'matched' : '')}
          data-action="edge"
          data-id={e.id}
          onClick={() => map.select(e.id)}
        >
          <span>{names(e)}</span>
          <small>{[...(areas?.get(e.id) ?? []), e.id].join(' · ')}</small>
          {other.has(e.id) && (
            <span class="other-place">
              {t('multiple')} · {other.get(e.id)!.map(placeLabel).join(' · ')}
            </span>
          )}
          {e.description && <span class="condition">{e.description}</span>}
        </button>
      ))}
    </section>
  )
}
export function Relations({ mode }: { mode: Panel }) {
  const s = scene.value
  if (mode.kind === 'trunk' || mode.kind === 'summary')
    return (
      <>
        <h1>{mode.ends ? mode.ends.map((id) => label(id).name).join(' → ') : t('trunk')}</h1>
        <Section
          kind={mode.kind}
          title={t(mode.kind === 'summary' ? 'summary' : 'through')}
          edges={mode.edges}
        />
      </>
    )
  if (mode.kind === 'outside')
    return (
      <>
        <h1>{t('outside')}</h1>
        {mode.groups.map(({ row, edges }) => (
          <div key={row.id}>
            <div class="actions">
              <Locate id={row.id!} name={outsideLabel(row)} />
            </div>
            <Section kind="outside" title={t('offscreen')} edges={edges} />
          </div>
        ))}
      </>
    )
  const area = 'area' in mode ? mode.area : undefined
  const level = t('level', { n: view.value.level })
  const heading = area ? label(position(area).target).name : level
  if (mode.kind === 'internal')
    return (
      <>
        <h1>{heading}</h1>
        <Section kind="internal" title={t('internal')} edges={s.internal.get(area!) ?? []} />
      </>
    )
  const areas = new Map<string, string[]>()
  for (const [id, edges] of s.internal) {
    const name = label(position(id).target).name
    for (const e of edges) areas.set(e.id, [...(areas.get(e.id) ?? []), name])
  }
  if (mode.kind === 'multiple') {
    const edges = (s.internal.get(area ?? '') ?? graph.value.relations).filter((e) => s.multiple.has(e.id))
    return (
      <>
        <h1>{t('multiple')}</h1>
        <small>{t('multipleNote')}</small>
        <Section kind="multiple" title={heading} edges={edges} areas={areas} />
      </>
    )
  }
  return (
    <>
      <h1>
        {level} · {t('relationCount', { n: graph.value.relations.length })}
      </h1>
      <p>{t('countOnce')}</p>
      {!!s.multiple.size && (
        <div class="actions">
          <Button
            action="multiple"
            symbol="map"
            title={t('onlyMultiple')}
            click={() => map.showDetails({ kind: 'multiple' })}
          >
            {t('multiple')} {s.multiple.size}
          </Button>
        </div>
      )}
      <Section kind="unresolved" title={t('unresolved')} edges={s.unresolved} />
      {!!s.unresolved.length && <p>{t('unresolvedHelp')}</p>}
      <Section kind="internal" title={t('internal')} edges={[...s.internal.values()].flat()} areas={areas} />
      <Section kind="summary" title={t('summary')} edges={s.lines.flatMap((l) => l.members ?? [])} />
      <Section
        kind="direct"
        title={t('direct')}
        edges={s.lines.filter((l) => !l.members).map((l) => l.edge)}
      />
    </>
  )
}
