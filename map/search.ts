import { computed } from '@preact/signals'
import { predicate } from './i18n.js'
import type { Edge } from './layout.js'
import { label, graph, query, unplaced, checks, view, selected } from './state.js'

export const names = (e: Edge) => label(e.from).name + ' ' + predicate(e.predicate) + ' → ' + label(e.to).name
export const results = computed(() => {
  const g = graph.value
  const term = query.value.trim().toLowerCase()
  const rows = unplaced.value
    ? g.concepts.filter((c) => !g.primary(c.id))
    : term
      ? [...g.concepts, ...g.relations, ...g.notes]
      : g.concepts
  const hits = new Set<string>()
  const visible = rows.filter((row) => {
    if (!term) return true
    const fields =
      row.type === 'annotation'
        ? [row.origin, row.content]
        : row.type === 'relation'
          ? [row.predicate, predicate(row.predicate), row.description]
          : [row.name, row.description]
    if (![row.id, ...fields, ...checks(row.id).map((c) => c.at)].some((s) => s.toLowerCase().includes(term)))
      return false
    const target = row.type === 'annotation' ? row.target : row.id
    hits.add(row.id)
    hits.add(target)
    const edge = g.items[target]
    if (edge.type === 'relation') {
      hits.add(edge.from)
      hits.add(edge.to)
    }
    return true
  })
  return { visible, hits }
})
export function relevant({ id }: Pick<Edge, 'id'>) {
  return results.value.hits.has(id) || !!view.value.path?.edges.includes(id) || id === selected.value
}
