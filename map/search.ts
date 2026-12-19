import { computed } from '@preact/signals'
import { predicate } from './i18n.js'
import type { Edge, Graph } from './layout.js'
import { label, graph, query, unplaced, checks, view, selected } from './state.js'

export const names = (e: Edge) => label(e.from).name + ' ' + predicate(e.predicate) + ' → ' + label(e.to).name
type Entry = Graph['concepts' | 'relations' | 'notes'][number]
export const primaryIds = computed(
  () => new Set(graph.value.positions.filter((p) => p.primary).map((p) => p.target)),
)
export const missing = computed(() => graph.value.concepts.filter((c) => !primaryIds.value.has(c.id)))

// Normalize on first search and whenever the graph, checks or language change.
// Keep fields separate so a match cannot straddle an ID and a description.
const index = computed(() => {
  const g = graph.value
  const rows = [...g.concepts, ...g.relations, ...g.notes]
  const verbs = new Map<string, string>()
  const fields = new Map<Entry, string[]>()
  for (const row of rows) {
    const text = [row.id]
    if (row.type === 'annotation') text.push(row.origin, row.content)
    else if (row.type === 'abstraction') text.push(row.name, row.description)
    else {
      if (!verbs.has(row.predicate)) verbs.set(row.predicate, predicate(row.predicate))
      text.push(row.predicate, verbs.get(row.predicate)!, row.description)
    }
    for (const check of checks(row.id)) text.push(check.at)
    fields.set(row, text.map((s) => s.toLowerCase()))
  }
  return { rows, fields }
})

type Results = { visible: Entry[]; hits: Set<string> }
let previous: Results | undefined
export const results = computed(() => {
  const g = graph.value
  const term = query.value.trim().toLowerCase()
  const rows = unplaced.value ? missing.value : term ? index.value.rows : g.concepts
  if (!term) {
    previous = undefined
    return { visible: rows, hits: new Set<string>() }
  }
  const { fields } = index.value
  const visible = rows.filter((row) => fields.get(row)!.some((s) => s.includes(term)))
  // Further typing often keeps exactly the same matches. Preserve both the
  // list and canvas decorations, while the search field still updates.
  const last = previous?.visible
  if (previous && last?.length === visible.length && visible.every((row, i) => row === last[i]))
    return previous
  const hits = new Set<string>()
  for (const row of visible) {
    const target = row.type === 'annotation' ? row.target : row.id
    hits.add(row.id)
    hits.add(target)
    const edge = g.items[target]
    if (edge.type === 'relation') {
      hits.add(edge.from)
      hits.add(edge.to)
    }
  }
  previous = { visible, hits }
  return previous
})
export function relevant({ id }: Pick<Edge, 'id'>) {
  return results.value.hits.has(id) || !!view.value.path?.edges.includes(id) || id === selected.value
}
