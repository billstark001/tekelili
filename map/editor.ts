import { batch, computed, signal } from '@preact/signals'
import {
  api,
  Failure,
  type Base,
  type Check,
  type Excerpt,
  type Operation,
  type History,
  type HistoryRange,
  type Preview,
  type Snapshot,
} from './api.js'
import type { Item, Point } from './layout.js'
import { LiveMap } from './sync.js'
import { notify } from './feedback.js'
import { selected, activePosition, layoutBase, edits, uid } from './state.js'

type Draft = {
  kind: 'edit'
  id: string
  target: string
  note: boolean
  base: Snapshot
  old?: Item
  first: string
  second: string
  rule?: string
}
type EditBatch = { baseRevision: number; author: string; operations: Operation[] }
type Modal =
  | Draft
  | { kind: 'preview'; base: Base; batch: EditBatch; diff: History; after?: string }
  | { kind: 'history'; base: Snapshot; inspect: boolean; redo: boolean; range?: HistoryRange; entry: History }
  | { kind: 'revert'; base: Snapshot; entry: History; diff: History }
  | { kind: 'source'; base: Snapshot; check: Check; excerpt?: Excerpt }
  | { kind: 'position'; id: string }
  | { kind: 'review' | 'discard' | 'undoLayout' | 'checking' }

type Layout = {
  held: () => boolean
  display: (snapshot: Snapshot, after?: string) => void
  updatePosition: (id: string, level: number, size: Point, primary: boolean) => void
  undoDraft: () => void
}

let layout: Layout
export function connectEditor(actions: Layout) {
  layout = actions
}

export const modal = signal<Modal | null>(null)
export const busy = signal(false)
export const failure = signal<unknown>(null)
export const live = new LiveMap({
  held: () => !!modal.value || layout.held(),
  display: (snapshot, after) => layout.display(snapshot, after),
  saved: (revision, current) => notify({ revision, current }),
  failed: (error) => notify({ error }),
})
export const canSave = computed(() => !!layoutBase.value && live.canCommit(layoutBase.value))
export const canSubmit = computed(() => {
  const current = modal.value
  if (!current || busy.value) return false
  switch (current.kind) {
    case 'history':
      return live.canCommit(current.base) && (current.inspect || !!live.ownEdit.value)
    case 'edit':
    case 'preview':
    case 'revert':
      return live.canCommit(current.base)
    case 'undoLayout':
    case 'position':
    case 'discard':
      return true
    default:
      return false
  }
})

export function open(dialog: Modal) {
  if (!live.displayed.value) return
  failure.value = null
  modal.value = dialog
}
export function close() {
  if (busy.value) return
  modal.value = null
  failure.value = null
  live.resume()
}
export function edit(kind: 'new' | 'edit' | 'editNote' | 'addNote', id = selected.value) {
  if (layoutBase.value) return notify({ key: 'dirty' })
  const base = live.displayed.value
  if (!base) return
  const create = kind === 'new' || kind === 'addNote',
    note = kind === 'editNote' || kind === 'addNote'
  const old = create ? undefined : base.items[id]
  open({
    kind: 'edit',
    base,
    note,
    target: selected.value,
    old,
    id: create ? uid(note ? 'note' : 'concept') : id,
    first: old?.type === 'annotation' ? old.origin : old?.type === 'abstraction' ? old.name : '',
    second: old?.type === 'annotation' ? old.content : old?.type === 'abstraction' ? old.description : '',
    rule: old?.type === 'annotation' ? old.rule : undefined,
  })
}
export function manage() {
  const p = activePosition.value
  if (p) open({ kind: 'position', id: p.id })
}
export function history(inspect: boolean) {
  const base = live.displayed.value
  if (!base || base.history.previous == null || layoutBase.value || (!inspect && !live.ownEdit.value)) return
  open({ kind: 'history', base, inspect, redo: live.ownEdit.value === 'undo', entry: base.history })
}
// An author label helps distinguish pages in a shared history. Only a local
// write receipt can confer direct undo, even if author strings coincide.
const pageAuthor = uid('Tekelili')
export function earlierEdits() {
  const d = modal.value
  if (d?.kind !== 'history' || !d.inspect || !canSubmit.value) return
  const base = d.base
  return perform(async () => {
    const range = await api<HistoryRange>('history', { revision: base.revision, since: 0 }, base)
    if (!live.canCommit(base) || range.revision !== base.revision) throw new Failure('revision_conflict')
    open({ ...d, range })
  })
}
function undoBody(base: Snapshot, entry: History) {
  return {
    baseRevision: base.revision,
    revision: entry.revision,
    author: base.historyLimit > 1 ? pageAuthor : undefined,
  }
}
export async function source(check: Check) {
  const base = live.displayed.value
  if (!base) return
  const target: Modal = { kind: 'source', base, check }
  open(target)
  if (check.status === 'mismatch') return
  try {
    const excerpt = await api<Excerpt>(
      'source',
      { id: check.id, index: check.sourceIndex, revision: base.revision },
      base,
    )
    if (modal.value === target) modal.value = { ...target, excerpt }
  } catch (err) {
    if (modal.value === target) failure.value = err
  }
}
async function preview(base: Base, operations: Operation[], after?: string) {
  if (!live.canCommit(base)) throw new Failure('revision_conflict')
  const batch = { baseRevision: base.revision, author: pageAuthor, operations }
  const result = await api<Preview>('preview', batch, base)
  if (!live.canCommit(base) || result.revision !== base.revision) throw new Failure('revision_conflict')
  open({ kind: 'preview', base, batch, diff: result.preview, after })
}
type Fields = Readonly<Record<string, unknown>>
async function submitText(d: Draft, form: Fields) {
  const a = String(form.first ?? '').trim(),
    b = String(form.second ?? '').trim()
  if (!a || (d.note && !b) || (d.rule && !Object.hasOwn(form, 'take'))) throw new Failure('required')
  const item: Item = d.note
    ? { ...d.old, type: 'annotation', target: d.target, origin: a, content: b, rule: undefined }
    : { ...d.old, type: 'abstraction', name: a, description: b }
  await preview(
    d.base,
    [{ op: d.old ? 'update' : 'create', id: d.id, item }],
    !d.old && !d.note ? d.id : undefined,
  )
}
async function submitAction(d: Modal, form: Fields) {
  switch (d.kind) {
    case 'edit':
      return submitText(d, form)
    case 'preview':
      return live.commit(d.base, 'apply', d.batch, d.after)
    case 'history': {
      const body = undoBody(d.base, d.entry)
      if (d.entry.revision === d.base.revision)
        return live.commit(d.base, d.redo ? 'restore' : 'undo', body)
      const result = await api<Preview>('undo/preview', body, d.base)
      if (!live.canCommit(d.base) || result.revision !== d.base.revision)
        throw new Failure('revision_conflict')
      return open({ kind: 'revert', base: d.base, entry: d.entry, diff: result.preview })
    }
    case 'revert':
      return live.commit(d.base, 'undo', undoBody(d.base, d.entry))
    case 'discard':
      return live.reload(true)
    case 'undoLayout':
      return layout.undoDraft()
    case 'position':
      return layout.updatePosition(
        d.id,
        Number(form.level),
        [Number(form.width), Number(form.height)],
        Object.hasOwn(form, 'primary'),
      )
  }
}
async function perform(action: () => Promise<void>) {
  const original = modal.value
  busy.value = true
  failure.value = null
  try {
    await action()
    if (modal.value === original) modal.value = null
  } catch (err) {
    failure.value = err
  } finally {
    busy.value = false
    live.resume()
  }
}
export function saveLayout() {
  if (!canSave.value) return
  open({ kind: 'checking' })
  return perform(() => preview(layoutBase.value!, edits.value))
}
export function submit(form: Fields) {
  const d = modal.value
  if (!d || !canSubmit.value) return
  return batch(() => perform(() => submitAction(d, form)))
}
