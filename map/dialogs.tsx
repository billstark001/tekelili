import { useLayoutEffect, useRef } from 'preact/hooks'
import { type History } from './api.js'
import type { Item } from './layout.js'
import { Button, Glyph } from './controls.js'
import { live, modal, close, busy, canSubmit, submit, failure, earlierEdits, open } from './editor.js'
import { issues, label, position } from './state.js'
import { map } from './canvas.js'
import { Status, SourceView } from './evidence.js'
import { t, problem, predicate, type Key } from './i18n.js'
import { SettingsButton } from './settings.js'

function describe(item: Item | null) {
  if (!item) return t('none')
  switch (item.type) {
    case 'placement':
      return [
        item.target,
        t('level', { n: item.level }),
        '(' + item.center.join(', ') + ')',
        item.size.join('×'),
        ...(item.primary ? [t('primary')] : []),
      ].join(' · ')
    case 'abstraction':
      return item.name + '\n' + item.description
    case 'annotation':
      return (
        item.origin + ' · ' + (item.rule ? t('rule') + ' ' + item.rule : t('manual')) + '\n' + item.content
      )
    case 'relation':
      return (
        item.from +
        ' → ' +
        item.to +
        ' · ' +
        predicate(item.predicate) +
        ' [' +
        item.predicate +
        ']\n' +
        item.description
      )
  }
}
function Changes({ history, invert = false }: { history: History; invert?: boolean }) {
  return (
    <div class="scroll">
      {history.changes.map((change) => {
        const before = invert ? change.after : change.before,
          after = invert ? change.before : change.after
        const sources = JSON.stringify(before?.sources) !== JSON.stringify(after?.sources)
        const show = (item: Item | null) =>
          describe(item) + (sources && item?.sources ? '\n' + JSON.stringify(item.sources) : '')
        return (
          <div key={change.id} class="change">
            <b>
              {t(!before ? 'added' : !after ? 'removed' : 'changed')} · {change.id}
            </b>
            <small>{show(before)}</small>↓{'\n'}
            {show(after)}
          </div>
        )
      })}
      {!!history.unchangedReferences.length && (
        <details>
          <summary>{t('unchangedReferences', { n: history.unchangedReferences.length })}</summary>
          <code>{history.unchangedReferences.join(', ')}</code>
        </details>
      )}
    </div>
  )
}
function Review() {
  const rows = live.displayed.value!.checks.toSorted(
    (a, b) =>
      Number(b.status === 'mismatch') - Number(a.status === 'mismatch') ||
      Number(issues(b)) - Number(issues(a)),
  )
  return (
    <>
      <p>{t('reviewHelp', { n: rows.length, issues: rows.filter(issues).length })}</p>
      <div class="scroll">
        {rows.map((c) => (
          <button
            key={c.id + ':' + c.sourceIndex}
            type="button"
            class="ref"
            data-action="reviewItem"
            data-id={c.id}
            onClick={() => {
              map.visit(c.id)
              map.showDetails()
              close()
            }}
          >
            <span class="row">
              <b>{c.id}</b>
              <code>{c.at}</code>
            </span>
            <Status check={c} />
          </button>
        ))}
      </div>
    </>
  )
}
function Position({ id }: { id: string }) {
  const old = position(id)
  return (
    <>
      <p>
        {label(old.target).name} · {id}
      </p>
      <div class="row">
        <label>
          {t('levelField')}
          <input type="number" required name="level" min="0" defaultValue={old.level} />
        </label>
        <label>
          {t('width')}
          <input type="number" required name="width" min="1" step="any" defaultValue={old.size[0]} />
        </label>
        <label>
          {t('height')}
          <input type="number" required name="height" min="1" step="any" defaultValue={old.size[1]} />
        </label>
      </div>
      <label class="row">
        <input type="checkbox" name="primary" checked={old.primary || undefined} disabled={old.primary} />
        {t('setPrimary')}
      </label>
      <p>{t('sizeHelp')}</p>
      <div class="actions">
        <Button
          action="duplicate"
          click={() => {
            map.place()
            close()
          }}
          symbol="plus"
        >
          {t('duplicate')}
        </Button>
        <Button
          action="remove"
          click={() => {
            map.removePosition()
            close()
          }}
          style="danger"
          symbol="remove"
        >
          {t('remove')}
        </Button>
      </div>
    </>
  )
}
export function Dialog() {
  const d = modal.value!
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    if (!el.open) el.showModal()
    el.scrollTop = 0
    el.querySelector<HTMLElement>('input,textarea')?.focus()
  }, [d.kind])
  let title: string, action: Key | undefined, body
  switch (d.kind) {
    case 'edit':
      title = t(d.note ? (d.old ? 'editNote' : 'addNote') : d.old ? 'editConcept' : 'newConcept')
      action = 'preview'
      body = (
        <>
          <small>
            r{d.base.revision} · {d.id}
          </small>
          <label>
            {t(d.note ? 'origin' : 'name')}
            <input name="first" required defaultValue={d.first} />
          </label>
          <label>
            {t(d.note ? 'content' : 'description')}
            <textarea name="second" required={d.note} defaultValue={d.second} />
          </label>
          {d.rule && (
            <label class="row">
              <input name="take" type="checkbox" required />
              {t('takeOver', { rule: d.rule })}
            </label>
          )}
          {!!d.old?.sources?.length && <small>{t('recheck')}</small>}
        </>
      )
      break
    case 'position':
      title = t('manage')
      action = 'updateLayout'
      body = <Position id={d.id} />
      break
    case 'review':
      title = t('review')
      body = <Review />
      break
    case 'discard':
      title = t('discard')
      body = <p>{t('discardHelp')}</p>
      action = 'discardReload'
      break
    case 'undoLayout':
      title = t('undoDraftTitle')
      body = <p>{t('undoDraftHelp')}</p>
      action = 'undoDraft'
      break
    case 'checking':
      title = t('preview')
      body = !failure.value && <p>{t('verify')}</p>
      break
    case 'preview':
      title = t('confirmTitle')
      action = 'confirm'
      body = (
        <>
          <p>{t('confirmInfo', { revision: d.base.revision, n: d.batch.operations.length })}</p>
          <Changes history={d.diff} />
        </>
      )
      break
    case 'source':
      title = d.check.at
      body = <SourceView {...d} />
      break
    case 'revert':
      title = t('undoChange')
      action = 'confirmUndo'
      body = (
        <>
          <p>{d.entry.author} · r{d.entry.revision}</p>
          <p>{t('selectiveUndo', { n: d.entry.revision, base: d.base.revision })}</p>
          <Changes history={d.diff} />
        </>
      )
      break
    case 'history': {
      const { entry, range, base } = d
      const old = entry.revision !== base.revision
      title = t(range ? 'recentEdits' : d.inspect ? 'history' : d.redo ? 'restoreMine' : 'undoMine')
      action = old ? 'previewUndo' : d.inspect ? (d.redo ? 'redoThis' : 'undoThis') : d.redo ? 'confirmRedo' : 'confirmUndo'
      body = (
        <>
          {range ? (
            <>
              <label class="row">
                {t('revisionLabel')}
                <select
                  style={{ maxWidth: '74%' }}
                  value={entry.revision}
                  onChange={(e) => {
                    const next = range.entries.find((h) => h.revision === Number(e.currentTarget.value))
                    if (next) open({ ...d, entry: next })
                  }}
                >
                  {range.entries.toReversed().map((h) => (
                    <option key={h.revision} value={h.revision}>r{h.revision} · {h.author}</option>
                  ))}
                </select>
              </label>
              {!range.complete && <small>{t('historyGap')}</small>}
            </>
          ) : d.inspect && base.historyLimit > 1 ? (
            <Button action="earlier" click={earlierEdits} disabled={!canSubmit.value}>{t('recentEdits')}</Button>
          ) : null}
          <p>
            {entry.author} · r{entry.revision}
            {entry.reverts != null && ' · ' + t('revertedEdit', { n: entry.reverts })}
            {' · '}
            {old ? t('selectiveUndo', { n: entry.revision, base: base.revision }) :
              t('restoreHelp', { action: t(d.redo ? 'redo' : 'undo'), n: entry.previous! })}
          </p>
          <p>{t(d.inspect ? 'thisChange' : d.redo ? 'redoChange' : 'undoChange')}</p>
          <Changes key={entry.revision} history={entry} invert={!d.inspect} />
        </>
      )
      break
    }
  }
  const issue = live.issue.value
  const current = d.kind === 'edit' || d.kind === 'preview' || d.kind === 'history'
  return (
    <dialog
      ref={ref}
      id="dialog"
      class={d.kind === 'source' ? 'wide' : ''}
      aria-labelledby="modal-heading"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <form
        key={d.kind}
        inert={busy.value}
        onSubmit={(e) => {
          e.preventDefault()
          void submit(Object.fromEntries(new FormData(e.currentTarget)))
        }}
      >
        <div class="row">
          <h2 id="modal-heading">{title}</h2>
          <SettingsButton />
          <button type="button" class="plain cancel" aria-label={t('close')} onClick={close}>
            <Glyph name="close" />
          </button>
        </div>
        {body}
        <p class="sync-notice" role="status" hidden={!issue}>
          {issue && t(issue.code, { revision: issue.revision ?? 0 })}
          {current && issue?.code === 'stale' && ' ' + t('copyDraft')}
        </p>
        <div class="problem" role="alert">
          {failure.value ? problem(failure.value) : null}
        </div>
        {action && (
          <div class="actions">
            <button type="button" class="cancel" onClick={close}>
              {t('cancel')}
            </button>
            <button type="submit" class="primary" disabled={!canSubmit.value}>
              {t(action)}
            </button>
          </div>
        )}
      </form>
    </dialog>
  )
}
