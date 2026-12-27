import { missing, primaryIds, results } from './search.js'
import { batch } from '@preact/signals'
import { useLayoutEffect, useRef, useState } from 'preact/hooks'
import { t, predicate, problem } from './i18n.js'
import { map, layoutSteps } from './canvas.js'
import { live, history, open, edit, canSave, saveLayout } from './editor.js'
import { SettingsButton } from './settings.js'
import { toast } from './feedback.js'
import { Button, Glyph } from './controls.js'
import {
  graph,
  scene,
  view,
  selected,
  query,
  unplaced,
  issues,
  checks,
  label,
  backAvailable,
  pathStart,
  zoomPercent,
  layoutBase,
  edits,
  narrow,
  detailsOpen,
  libraryOpen,
} from './state.js'

export function Message() {
  const current = toast.value
  return (
    <div id="message" role="status" hidden={!current}>
      {current &&
        ('error' in current
          ? problem(current.error)
          : 'key' in current
            ? t(current.key)
            : t('saved', { n: current.revision }) +
              (current.current > current.revision ? ' · ' + t('current', { n: current.current }) : ''))}
    </div>
  )
}
export function Header() {
  const data = live.displayed.value
  const issue = live.issue.value
  const warning = issue ? t(issue.code, { revision: issue.revision ?? 0 }) : ''
  const draft = layoutBase.value,
    own = live.ownEdit.value
  const restore = !draft && own === 'undo'
  return (
    <header>
      <div class="brand">
        <img src="/icon.svg" alt="" />
        <span>Tekelili</span>
      </div>
      <div class="workspace">
        <Glyph name="folder" />
        <b id="workspace">{data?.workspace}</b>
        <span>/</span>
        {t('mapTitle')}
      </div>
      <div class="spacer" />
      <small id="build">{data && 'v' + data.version + ' · ' + data.commit}</small>
      <small id="sync" role="status" hidden={!issue} title={warning}>
        {warning}
      </small>
      <span
        id="revision"
        class={draft ? 'dirty' : ''}
        title={
          data &&
          'Tekelili ' + data.version + ' · ' + data.commit + ' · ' + t('revision', { n: data.revision })
        }
      >
        {data && 'r' + data.revision}
      </span>
      <SettingsButton />
      <Button
        action="reload"
        title={t('reload')}
        symbol="refresh"
        click={() => (draft ? open({ kind: 'discard' }) : live.reload())}
      />
      <Button
        action="history"
        title={t('history')}
        symbol="history"
        disabled={!!draft || data?.history.previous == null}
        click={() => history(true)}
      />
      <Button
        action="undo"
        title={t(draft ? 'undoLayout' : restore ? 'restoreMine' : 'undoMine')}
        style={restore ? 'restore' : ''}
        symbol={draft ? 'remove' : 'undo'}
        disabled={!draft && !own}
        click={() => (draft ? open({ kind: 'undoLayout' }) : history(false))}
      />
      <Button
        action="save"
        style="primary"
        title={t('saveLayout')}
        disabled={!canSave.value}
        symbol="save"
        click={saveLayout}
      >
        <span id="save-label">
          {t('saveLayout')}
          {edits.value.length ? ' · ' + edits.value.length : ''}
        </span>
      </Button>
    </header>
  )
}
function Health() {
  const all = live.displayed.value?.checks
  if (!all) return null
  const failed = all.filter((c) => c.status === 'mismatch').length
  const warnings = all.filter((c) => c.status === 'excerpt').length
  return (
    <button
      id="health"
      data-action="review"
      class={failed || warnings ? 'issue' : ''}
      onClick={() => open({ kind: 'review' })}
    >
      {failed ? t('failures', { n: failed }) : t('healthy', { n: all.length })}
      {warnings ? ' · ' + t('warnings', { n: warnings }) : ''}
      <div class="spacer" />
      <Glyph name="next" size={14} />
    </button>
  )
}

// A 55px button with a one-pixel margin on each side. Render a small
// buffer above and below the viewport during wheel, touch and key scrolling.
const rowHeight = 57
function Results() {
  const list = useRef<HTMLDivElement>(null)
  const [top, setTop] = useState(0)
  const [count, setCount] = useState(16)
  const [focus, setFocus] = useState<string | null>(null)
  const rows = results.value.visible
  const g = graph.value
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.height) setCount(Math.ceil(entry.contentRect.height / rowHeight) + 1)
    })
    observer.observe(list.current!)
    return () => observer.disconnect()
  }, [])
  useLayoutEffect(() => {
    if (!top) return
    list.current!.scrollTop = 0
    setTop(0)
  }, [query.value, unplaced.value])

  // Keep the tab entry points and both neighbors of the focused button
  // mounted even if the user scrolled far away without moving focus.
  const indices = new Set<number>()
  const pin = (i: number) => {
    if (i >= 0 && i < rows.length) indices.add(i)
  }
  pin(0)
  pin(rows.length - 1)
  if (focus !== null) {
    const i = rows.findIndex((row) => row.id === focus)
    pin(i - 1)
    pin(i)
    pin(i + 1)
  }
  const small = rows.length <= 48
  const start = small ? 0 : Math.max(0, Math.min(top, rows.length - count) - 5)
  const end = small ? rows.length : Math.min(rows.length, top + count + 5)
  for (let i = start; i < end; i++) indices.add(i)

  const entries = [...indices]
    .sort((a, b) => a - b)
    .map((i) => {
      const row = rows[i]
      const id = row.id,
        target = row.type === 'annotation' ? row.target : id
      const title =
        row.type === 'annotation' ? row.origin : row.type === 'relation' ? row.predicate : row.name
      const { name, code } =
        row.type === 'abstraction'
          ? label(id)
          : { name: row.type === 'annotation' ? row.content : predicate(row.predicate), code: id }
      const glyph =
        row.type === 'annotation'
          ? 'note'
          : row.type === 'relation'
            ? 'branch'
            : primaryIds.value.has(id)
              ? 'cube'
              : 'pin'
      return (
        <div
          key={id}
          class="result-row"
          role="listitem"
          aria-posinset={i + 1}
          aria-setsize={rows.length}
          style={{ top: i * rowHeight + 'px' }}
        >
          <button
            data-id={id}
            data-action="visit"
            class={'result ' + (selected.value === target ? 'active' : '')}
            title={title + ' · ' + id}
            onClick={() => batch(() => map.visit(id))}
            onFocus={() => setFocus(id)}
            onBlur={({ relatedTarget }) => {
              if (!(relatedTarget instanceof Node) || !list.current?.contains(relatedTarget)) setFocus(null)
            }}
            onKeyDown={(event) => {
              if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
              let next: number
              if (event.key === 'ArrowDown') next = i + 1
              else if (event.key === 'ArrowUp') next = i - 1
              else if (event.key === 'Home') next = 0
              else if (event.key === 'End') next = rows.length - 1
              else return
              event.preventDefault()
              list.current?.querySelector<HTMLButtonElement>(`[aria-posinset="${next + 1}"] .result`)?.focus()
            }}
          >
            <Glyph name={glyph} size={16} />
            <span class="text">
              <span>{name}</span>
              <code>{code}</code>
            </span>
            {checks(id).some(issues) ? (
              <span class="flag">
                <Glyph name="warning" size={13} />
              </span>
            ) : (
              <span class="degree">{g.links.get(id)?.length}</span>
            )}
          </button>
        </div>
      )
    })
  return (
    <div
      id="results"
      ref={list}
      onScroll={(event) => setTop(Math.max(0, Math.ceil(event.currentTarget.scrollTop / rowHeight)))}
    >
      {rows.length ? (
        <div
          role="list"
          aria-label={t('index')}
          class="result-track"
          style={{ height: rows.length * rowHeight + 'px' }}
        >
          {entries}
        </div>
      ) : (
        <p class="hint">{t('noResults')}</p>
      )}
    </div>
  )
}

export function Library() {
  const g = graph.value,
    rows = results.value.visible
  const filtering = !!query.value.trim() && !unplaced.value
  return (
    <aside id="library">
      <div class="panel-head">
        <h2>{t('index')}</h2>
        <Button
          action="new"
          title={t('newConcept')}
          symbol="plus"
          click={() => edit('new')}
          disabled={!live.displayed.value}
        />
      </div>
      <label class="search">
        <Glyph name="search" />
        <input
          type="search"
          id="search"
          value={query.value}
          onInput={(e) => (query.value = e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.isComposing && rows[0]) batch(() => map.visit(rows[0].id))
          }}
          placeholder={t('searchPlaceholder')}
          aria-label={t('search')}
          aria-keyshortcuts="Meta+K Control+K"
        />
        <kbd>⌘ K</kbd>
      </label>
      <div class="filter">
        <button
          id="all"
          data-action="list"
          class={!unplaced.value ? 'active' : ''}
          onClick={() => (unplaced.value = false)}
        >
          {filtering ? t('results') + ' ' + rows.length : t('all') + ' ' + g.concepts.length}
        </button>
        <button
          id="unplaced"
          data-action="unplaced"
          class={unplaced.value ? 'active' : ''}
          onClick={() => (unplaced.value = true)}
        >
          {t('unplaced')} {missing.value.length}
        </button>
      </div>
      <Results />
      <Health />
    </aside>
  )
}

function Scale() {
  return (
    <button data-action="scale" id="scale" title={t('scale')} onClick={() => map.scale()}>
      {zoomPercent.value}%
    </button>
  )
}
// Only the search chip tracks each keystroke, independently of both toolbars.
function Slice() {
  const text = query.value.trim()
  return (
    <div id="slice" hidden={!text}>
      <Glyph name="search" size={14} />
      <span>{text}</span>
      <Button
        action="clearSearch"
        style="plain"
        title={t('clearSearch')}
        symbol="close"
        click={() => (query.value = '')}
      />
    </div>
  )
}

export function Tools() {
  const v = view.value,
    g = graph.value,
    s = scene.value
  const levels = [...new Set([v.level, ...g.levels])].sort((a, b) => a - b)
  const start = pathStart.value
  const steps = layoutSteps.value
  const message = v.path
    ? t('pathCount', { n: v.path.edges.length })
    : t('pathTo', { name: label(start).name })
  return (
    <>
      <div class="tools top">
        <Button
          action="library"
          title={t('library')}
          symbol="leftPanel"
          click={() => {
            libraryOpen.value = !libraryOpen.value
            if (narrow() && libraryOpen.value) detailsOpen.value = false
          }}
        />
        <div class="group" id="modes">
          <Button action="focus" symbol="focus" active={!v.all} click={map.local}>
            {t('local')}
          </Button>
          <Button action="map" symbol="map" active={v.all} click={map.full}>
            {t('map')}
          </Button>
        </div>
        <select
          id="level"
          value={String(v.level)}
          hidden={levels.length < 2}
          title={t('levelPicker')}
          aria-label={t('levelPicker')}
          onChange={(e) => {
            const level = Number(e.currentTarget.value)
            batch(() => map.chooseLevel(level))
          }}
        >
          {levels.map((n) => (
            <option key={n} value={String(n)}>
              {t('level', { n })}
            </option>
          ))}
        </select>
        <div class="spacer" />
        {backAvailable.value && (
          <button
            data-action="back"
            id="back"
            title={t('back')}
            aria-label={t('back')}
            onClick={() => batch(map.back)}
          >
            <Glyph name="back" />
          </button>
        )}
        <Button
          action="details"
          title={t('details')}
          symbol="rightPanel"
          click={() => {
            detailsOpen.value = !detailsOpen.value
            if (narrow() && detailsOpen.value) libraryOpen.value = false
          }}
        />
      </div>
      <div id="trail" hidden={!start && !v.path}>
        <span title={message}>{message}</span>
        <Button
          action="clearPath"
          style="plain"
          title={t('clearPath')}
          symbol="close"
          click={map.clearPath}
        />
      </div>
      <Slice />
      <div id="empty" hidden={!!s.shown.length || !live.displayed.value}>
        {g.concepts.length ? (
          t('emptyLevel')
        ) : (
          <>
            {t('emptyGraph')}
            <br />
            <Button action="new" symbol="plus" click={() => edit('new')}>
              {t('newConcept')}
            </Button>
          </>
        )}
      </div>
      <div class="tools bottom">
        <div class="group">
          <Button action="minus" title={t('minus')} symbol="minus" click={() => map.scale(1 / 1.2)} />
          <Scale />
          <Button action="plus" title={t('plus')} symbol="plus" click={() => map.scale(1.2)} />
          <span class="sep" />
          <Button action="fit" title={t('fit')} symbol="fit" click={map.fit} />
        </div>
        {(steps.undo || steps.redo) && (
          <div class="group">
            <Button
              action="undoStep"
              title={t('undoStep')}
              disabled={!steps.undo}
              symbol="undo"
              click={() => map.layoutStep('undo')}
            />
            <Button
              action="redoStep"
              title={t('redoStep')}
              disabled={!steps.redo}
              symbol="undo"
              click={() => map.layoutStep('redo')}
            />
          </div>
        )}
        <div class="spacer" />
        {v.all && !!g.relations.length && (
          <Button
            action="relations"
            title={t('relationsHelp')}
            click={() => map.showDetails({ kind: 'relations' })}
          >
            {t('relations')} {g.relations.length}
            {s.multiple.size ? ' · ' + t('multiple') + ' ' + s.multiple.size : ''}
            {s.unresolved.length ? ' · ' + t('pending') + ' ' + s.unresolved.length : ''}
          </Button>
        )}
        <div id="legend">
          <span class="in">{t('incoming')}</span>
          <span class="selected">{t('selected')}</span>
          <span class="out">{t('outgoing')}</span>
        </div>
      </div>
    </>
  )
}
