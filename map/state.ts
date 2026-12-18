import { computed, signal } from '@preact/signals'
import { index, project, type Items, type View, type Placement, type Edge, type Row } from './layout.js'
import type { Check, Operation, Snapshot } from './api.js'

export const query = signal('')
export const unplaced = signal(false)
export const selected = signal('')
export const placement = signal<string | null>(null)
export const pathStart = signal('')
export const backAvailable = signal(false)
export const zoomPercent = signal(100)
export const libraryOpen = signal(false)
export const detailsOpen = signal(false)
export const narrow = () => innerWidth <= 760
export const graph = signal(index({}))
export const view = signal<View>({ level: 0, root: '', expanded: new Set(), all: false, path: null })
export const scene = signal(project(graph.value, view.value, null))
export const layoutBase = signal<Snapshot>()
export const edits = computed(() => {
  const changes: Operation[] = []
  const before = layoutBase.value?.items
  if (!before) return changes
  const items = graph.value.items
  for (const [id, item] of Object.entries(items)) {
    if (item.type !== 'placement' || JSON.stringify(before[id]) === JSON.stringify(item)) continue
    changes.push({ op: Object.hasOwn(before, id) ? 'update' : 'create', id, item })
  }
  for (const [id, item] of Object.entries(before)) {
    if (item.type === 'placement' && !Object.hasOwn(items, id)) changes.push({ op: 'delete', id })
  }
  return changes
})
export type Panel =
  | { kind: 'relations' | 'multiple' | 'internal'; area?: string }
  | { kind: 'trunk' | 'summary'; edges: Edge[]; ends?: [string, string] }
  | { kind: 'outside'; groups: { row: Row; edges: Edge[] }[] }
export const panel = signal<Panel | null>(null)
export const noteFocus = signal('')
export const checkIndex = signal(new Map<string, Check[]>())
export const checks = (id: string) => checkIndex.value.get(id) ?? []
export const issues = (check: Check) => check.status !== 'matched'
export function label(id: string, items: Items = graph.value.items) {
  const item = items[id]
  if (item?.type !== 'abstraction') return { name: id, code: id }
  const parts = /^([a-zA-Z_][\w:.(), -]*?)\s+([\p{Script=Han}].*)$/u.exec(item.name)
  return { name: parts?.[2] ?? item.name, code: parts?.[1] ?? id }
}
export function placeLabel(p: { id: string; target: string }) {
  const names = [label(p.target).name]
  for (let area = graph.value.parents.get(p.id); area; area = graph.value.parents.get(area.id)) {
    names.unshift(label(area.target).name)
  }
  return names.join(' / ')
}
export function outsideLabel(row: Row) {
  const area = row.id && graph.value.parents.get(row.id)
  return (area ? label(area.target).name + ' / ' : '') + label(row.target).name
}
export const uid = (prefix: string) => prefix + '-' + crypto.randomUUID().slice(0, 12)
export const currentRow = computed(() => {
  const rows = scene.value.groups.get(selected.value)
  return (
    rows?.find((p) => p.id === placement.value) ??
    rows?.find((p) => p.id === graph.value.primary(selected.value)?.id) ??
    rows?.[0]
  )
})
export const activePosition = computed(() => {
  const copies = graph.value.positions.filter((p) => p.target === selected.value)
  return copies.find((p) => p.id === placement.value) ?? copies.find((p) => p.id === currentRow.value?.id)
})
export const position = (id: string) => graph.value.items[id] as Placement
