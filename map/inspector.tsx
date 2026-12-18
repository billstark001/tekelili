import { results } from './search.js'
import { useLayoutEffect, useRef } from 'preact/hooks'
import { Button, Glyph } from './controls.js'
import { map } from './canvas.js'
import { Evidence, Copy } from './evidence.js'
import { edit, manage } from './editor.js'
import { isBuiltin, predicate, t } from './i18n.js'
import type { Edge } from './layout.js'
import {
  graph,
  selected,
  label,
  placeLabel,
  scene,
  activePosition,
  checks,
  panel,
  noteFocus,
  detailsOpen,
} from './state.js'
import { Relations, Locate } from './relations.js'

function Endpoint({ id }: { id: string }) {
  return (
    <Button action="visit" style="clip" title={id} id={id} click={() => map.visit(id)}>
      {label(id).name}
    </Button>
  )
}
function Links({ id }: { id: string }) {
  const links = graph.value.links.get(id) ?? []
  if (!links.length) return null
  return (
    <div class="block">
      <h3>
        {t('neighbors')} <small>{links.length}</small>
      </h3>
      {links.map(({ other, edge, dir }) => (
        <div key={edge.id} class={'line ' + dir}>
          <span class="dir">
            <Glyph name="arrow" size={16} />
          </span>
          <Endpoint id={other} />
          <Button
            action="edge"
            id={edge.id}
            style="verb"
            title={[edge.id, edge.predicate, edge.description].join(' · ')}
            click={() => map.select(edge.id)}
          >
            {predicate(edge.predicate)}
          </Button>
        </div>
      ))}
    </div>
  )
}
function Notes({ id }: { id: string }) {
  const rows = graph.value.notes.filter((n) => n.target === id)
  return (
    <div class="block">
      <h3>
        {t('notes')} <small>{rows.length}</small>
        <div class="spacer" />
        <Button
          action="addNote"
          symbol="plus"
          style="plain"
          title={t('addNote')}
          click={() => edit('addNote')}
        />
      </h3>
      {rows.length ? (
        rows.map((n) => (
          <div key={n.id} class={'note ' + (results.value.hits.has(n.id) ? 'matched' : '')} data-note={n.id}>
            <div class="row">
              {n.origin}
              <Button
                action="editNote"
                title={t('editNote')}
                symbol="edit"
                style="plain"
                id={n.id}
                click={() => edit('editNote', n.id)}
              />
            </div>
            {n.rule && (
              <small>
                {t('rule')} · {n.rule}
              </small>
            )}
            <p>{n.content}</p>
            <Evidence id={n.id} />
          </div>
        ))
      ) : (
        <small>{t('noNotes')}</small>
      )}
    </div>
  )
}
function ConceptActions({ id }: { id: string }) {
  const copies = graph.value.positions.filter((p) => p.target === id)
  const active = activePosition.value
  const inside = active && scene.value.internal.get(active.id)
  const count = inside?.filter((e) => scene.value.multiple.has(e.id)).length
  return (
    <div class="actions">
      <Button action="visit" id={id} click={() => map.visit(id)} symbol="focus" title={t('focusHere')}>
        {t('focus')}
      </Button>
      <Button action="path" id={id} click={map.startPath} symbol="path" title={t('startPath')}>
        {t('path')}
      </Button>
      {active ? (
        <Button action="position" click={manage} symbol="pin" title={t('manage')}>
          {t('position')}
          {copies.length > 1 ? ' × ' + copies.length : ''}
        </Button>
      ) : (
        <Button action="place" click={map.place} symbol="pin" title={t('placeHere')}>
          {t('place')}
        </Button>
      )}
      {active && graph.value.children.has(active.id) && (
        <Button
          action="drill"
          id={active.id}
          title={t('drill')}
          symbol="next"
          click={() => map.drill(active.id)}
        >
          {t('inside')}
        </Button>
      )}
      {active && inside && (
        <Button
          action="internal"
          symbol="branch"
          id={active.id}
          title={t('showInternal')}
          click={() => map.showDetails({ kind: 'internal', area: active.id })}
        >
          {t('internalCount', { n: inside.length })}
        </Button>
      )}
      {active && !!count && (
        <Button
          action="multiple"
          symbol="map"
          id={active.id}
          title={t('showMultiple')}
          click={() => map.showDetails({ kind: 'multiple', area: active.id })}
        >
          {t('multiple')} {count}
        </Button>
      )}
    </div>
  )
}
function RelationInfo({ edge }: { edge: Edge }) {
  const other = scene.value.multiple.get(edge.id)
  return (
    <>
      <div class="identity">
        <small>{t(isBuiltin(edge.predicate) ? 'builtIn' : 'free')}</small>
        <code>{edge.predicate}</code>
        <Copy value={edge.predicate} />
      </div>
      <div class="line">
        <Endpoint id={edge.from} />
        <Glyph name="arrow" />
        <Endpoint id={edge.to} />
      </div>
      {scene.value.lines.some((l) => l.ambiguous && l.edge.id === edge.id) && (
        <p class="notice">{t('ambiguous')}</p>
      )}
      {scene.value.unresolved.some((e) => e.id === edge.id) && <p class="notice">{t('missingArea')}</p>}
      {other && (
        <div class="block alternatives">
          <h3>{t('multiple')}</h3>
          <small>{t('multipleNote')}</small>
          {other.map((p) => (
            <Locate key={p.id} id={p.id} name={placeLabel(p)} />
          ))}
        </div>
      )}
    </>
  )
}

export function Inspector() {
  const ref = useRef<HTMLElement>(null)
  const id = selected.value,
    item = graph.value.items[id],
    active = activePosition.value
  const mode = panel.value
  const concept = item?.type === 'abstraction'
  const relation = item?.type === 'relation'
  const code = concept ? label(id).code : id
  const note = noteFocus.value
  useLayoutEffect(() => {
    const el = ref.current!
    el.scrollTop = 0
  }, [id, mode])
  useLayoutEffect(() => {
    const el = ref.current!
    if (note) {
      for (const n of el.querySelectorAll<HTMLElement>('[data-note]'))
        if (n.dataset.note === note) n.scrollIntoView({ block: 'nearest' })
      noteFocus.value = ''
    }
  }, [note])
  return (
    <aside id="details" ref={ref}>
      <div class="panel-head">
        <span class="row">
          <Glyph name={!mode && concept ? 'cube' : 'branch'} size={16} />
          {t(mode ? 'originals' : concept ? 'conceptDetails' : relation ? 'edgeDetails' : 'detail')}
        </span>
        <div class="row">
          {!mode && concept && (
            <Button
              action="edit"
              style="plain"
              title={t('editConcept')}
              symbol="edit"
              click={() => edit('edit')}
            />
          )}
          <Button
            action="details"
            style="plain"
            title={t('closeDetails')}
            symbol="close"
            click={() => (detailsOpen.value = false)}
          />
        </div>
      </div>
      {mode ? (
        <Relations mode={mode} />
      ) : concept || relation ? (
        <>
          <h1>{concept ? label(id).name : predicate(item.predicate)}</h1>
          <div class="identity">
            <code>{code}</code>
            {code !== id && <small>· ID {id}</small>}
          </div>
          {relation && <RelationInfo edge={{ ...item, id }} />}
          {item.description && <p>{item.description}</p>}
          {concept && <ConceptActions id={id} />}
          <div class="block">
            <h3>
              {t('evidence')} <small>{checks(id).length}</small>
            </h3>
            {checks(id).length ? <Evidence id={id} /> : <small>{t('noSources')}</small>}
          </div>
          <Links id={id} />
          <Notes id={id} />
          {concept && (
            <p class="muted">
              <small>
                {active
                  ? [
                      t('level', { n: active.level }),
                      t(active.primary ? 'primary' : 'secondary'),
                      active.id,
                    ].join(' · ')
                  : t('temporary')}
              </small>
            </p>
          )}
        </>
      ) : (
        <p>{t('pickItem')}</p>
      )}
    </aside>
  )
}
