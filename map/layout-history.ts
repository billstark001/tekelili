import type { Operation } from './api.js'
import type { Items, Placement } from './layout.js'

export type PlacementEdits = [id: string, value: Placement | null][]
type Step = {
  changes: { id: string; before: Placement | null; after: Placement | null }[]
  refit: boolean
}

// One gesture may replace several placements (e.g. promoting a new primary).
// Values are immutable. Keep only those touched, never a snapshot per gesture.
export class LayoutHistory {
  private past: Step[] = []
  private future: Step[] = []
  private pending = new Map<string, Placement | null>()
  private readonly base: Items

  constructor(base: Items) {
    this.base = base
  }

  get available() {
    return { undo: this.past.length > 0, redo: this.future.length > 0 }
  }

  // Rebuild the working index in snapshot order, including on undo of a
  // deletion. The order of placement copies affects projection tie-breaks.
  get items(): Items {
    const items = Object.assign(Object.create(null), this.base)
    for (const [id, value] of this.pending) {
      if (value) items[id] = value
      else delete items[id]
    }
    return items
  }

  // Undo depth is bounded independently of the net batch to submit.
  get operations(): Operation[] {
    return Array.from(this.pending, ([id, item]) =>
      item
        ? { op: Object.hasOwn(this.base, id) ? 'update' : 'create', id, item }
        : { op: 'delete', id },
    )
  }

  edit(replacements: PlacementEdits, refit: boolean) {
    const changes: Step['changes'] = []
    for (const [id, after] of replacements) {
      const before = (this.pending.has(id) ? this.pending.get(id) : this.base[id]) ?? null
      if (before && before.type !== 'placement') throw new Error('Expected placement')
      if (JSON.stringify(before) !== JSON.stringify(after)) changes.push({ id, before, after })
    }
    if (!changes.length) return
    this.future.length = 0
    this.past.push({ changes, refit })
    if (this.past.length > 64) this.past.shift()
    this.replace(changes, 'after')
  }

  step(direction: 'undo' | 'redo') {
    const undo = direction === 'undo'
    const from = undo ? this.past : this.future
    const to = undo ? this.future : this.past
    const step = from.pop()
    if (!step) return
    const key = undo ? 'before' : 'after'
    this.replace(step.changes, key)
    to.push(step)
    const first = step.changes[0]
    const level = first.before?.level !== first.after?.level ? first[key]?.level : undefined
    return { id: first.id, level, refit: step.refit }
  }

  private replace(changes: Step['changes'], key: 'before' | 'after') {
    for (const change of changes) {
      const value = change[key]
      const original = this.base[change.id] ?? null
      if (value === original || JSON.stringify(value) === JSON.stringify(original))
        this.pending.delete(change.id)
      else this.pending.set(change.id, value)
    }
  }
}
