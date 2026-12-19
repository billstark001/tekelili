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
let previous: { rows: Entry[]; fields: Map<Entry, string[]>; term: string; results: Results } | undefined
export const results = computed(() => {
  const g = graph.value
  const term = query.value.trim().toLowerCase()
  const rows = unplaced.value ? missing.value : term ? index.value.rows : g.concepts
  if (!term) {
    previous = undefined
    return { visible: rows, hits: new Set<string>() }
  }
  const { fields } = index.value
  // Adding characters anywhere around the previous substring can only
  // remove matches. Never reuse candidates across index or filter changes.
  const last = previous?.fields === fields && previous.rows === rows ? previous : undefined
  const candidates = last && term.includes(last.term) ? last.results.visible : rows
  const visible = candidates.filter((row) => fields.get(row)!.some((s) => s.includes(term)))
  if (
    last &&
    last.results.visible.length === visible.length &&
    visible.every((row, i) => row === last.results.visible[i])
  ) {
    last.term = term
    return last.results
  }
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
  previous = { rows, fields, term, results: { visible, hits } }
  return previous.results
})
export function relevant({ id }: Pick<Edge, 'id'>) {
  return results.value.hits.has(id) || !!view.value.path?.edges.includes(id) || id === selected.value
}
