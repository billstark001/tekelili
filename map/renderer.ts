import { names } from './search.js'
import { arrangeLabels, arrangeHints } from './labels.js'
import { routeScene, type Stroke } from './routing.js'
import { icon } from './icons.js'
import { t, predicate } from './i18n.js'
import {
  highlights,
  outsideGroups,
  type Row,
  type Camera,
  type Graph,
  type View,
  type Line,
  type Edge,
  type project,
} from './layout.js'
import { checks, issues, label, outsideLabel } from './state.js'

const esc = (s: string) =>
  s
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
const attr = (id: string) => 'data-id="' + esc(id) + '"'
type Scene = ReturnType<typeof project>
export type Frame = {
  graph: Graph
  scene: Scene
  view: View
  placement: string | null
  selected: string
  queryHits: Set<string>
  filtering: boolean
}

// Reserve the widest count on a summary, so a search never moves its label.
function labelMeter(element: Element) {
  const ctx = document.createElement('canvas').getContext('2d')!
  const style = getComputedStyle(element)
  ctx.font = style.fontWeight + ' ' + style.fontSize + ' ' + style.fontFamily
  const sizes = new Map<
    number,
    { name: string; suffix: string; reserve: string; width: number; text: string }
  >()
  return (index: number, name: string, suffix: string, reserve: string) => {
    const old = sizes.get(index)
    if (old && name === old.name && suffix === old.suffix && reserve === old.reserve) return old
    const chars = Array.from(name)
    let verb = name
    if (ctx.measureText(name).width > 98) {
      let n = Math.min(chars.length, 40)
      do {
        verb = chars.slice(0, --n).join('') + '…'
      } while (n > 0 && ctx.measureText(verb).width > 98)
    }
    const size = {
      name,
      suffix,
      reserve,
      text: verb + suffix,
      width:
        Math.ceil(Math.max(ctx.measureText(verb + reserve).width, ctx.measureText(verb + suffix).width)) + 18,
    }
    sizes.set(index, size)
    return size
  }
}

export function createRenderer(canvas: HTMLElement, inViewport: (row: Row, camera: Camera) => boolean) {
  const el = (id: string) => canvas.querySelector<HTMLElement>('#' + id)!
  el('world').innerHTML =
    '<div id="regions"></div><svg id="edges" xmlns="http://www.w3.org/2000/svg"></svg><div id="nodes"></div>'
  let graph: Graph,
    view: View,
    scene: Scene,
    selected: string,
    placement: string | null,
    queryHits: Set<string>,
    filtering: boolean
  let camera: Camera
  let measure: ReturnType<typeof labelMeter>
  function refreshFont() {
    const svg = el('edges')
    const probe = document.createElementNS('http://www.w3.org/2000/svg', 'text')
    const group = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    group.classList.add('edge')
    group.append(probe)
    svg.append(group)
    measure = labelMeter(probe)
    group.remove()
  }
  refreshFont()

  function direction(id: string) {
    if (id === selected || view.path?.nodes.includes(id)) return 'selected'
    return graph.links.get(selected)?.find((link) => link.other === id)?.dir ?? ''
  }
  const original = (line: Line) => line.members ?? [line.edge]
  const relevant = ({ id }: Pick<Edge, 'id'>) =>
    queryHits.has(id) || view.path?.edges.includes(id) || id === selected
  let routedScene: typeof scene | undefined
  let strokes: Stroke[] = []
  let routed: Line[] = []
  let outside: ReturnType<typeof outsideGroups> = []
  function drawOutside(at: Camera) {
    camera = at
    if (view) paintHints()
  }
  function paintHints() {
    const layer = el('outside')
    for (const edge of el('edges').querySelectorAll<SVGGElement>('.edge')) {
      const { lines } = strokes[Number(edge.dataset.index)]
      edge.classList.toggle(
        'through',
        !lines.some(({ a, b }) => inViewport(a, camera) || inViewport(b, camera)),
      )
    }
    outside = view.all ? outsideGroups(routed, camera, canvas.clientWidth, canvas.clientHeight) : []
    layer.innerHTML = outside
      .map(({ side, entries }) => {
        const edges = new Set(entries.flatMap(({ line }) => original(line)))
        const active = entries.find(({ line }) => original(line).some(relevant))
        const { outside: row, dir } = active ?? entries[0]
        const text = t(dir === 'in' ? 'from' : 'to', { name: outsideLabel(row) })
        return `<button class="offscreen ${side} ${active ? 'matched' : ''}" data-action="outside" data-side="${side}"
      title="${esc(text)} · ${esc(t('outsideCount', { n: edges.size }))}"><span>${esc(text)}</span>${edges.size > 1 ? ' +' + (edges.size - 1) : ''}</button>`
      })
      .join('')
    arrangeHints(canvas, camera.k)
  }
  function edgeSvg({ lines, d, arrow, mid: [mx, my] }: Stroke, index: number) {
    const line = lines[0]
    const trunk = lines.length > 1
    const { edge, members } = line
    const edges = [...new Set(lines.flatMap(original))]
    const hits = edges.filter((e) => queryHits.has(e.id) || view.path?.edges.includes(e.id))
    const matched = edges.some((e) => queryHits.has(e.id))
    const color = edges.some((e) => e.id === selected || view.path?.edges.includes(e.id))
      ? 'selected'
      : edges.some((e) => e.from === selected)
        ? 'out'
        : edges.some((e) => e.to === selected)
          ? 'in'
          : ''
    const verb = predicate(edge.predicate)
    const count =
      hits.length && hits.length < edges.length ? `${hits.length}/${edges.length}` : '×' + edges.length
    const suffix = members ? ' ' + count : line.ambiguous ? ' · ' + t('unresolved') : ''
    const reserve = members
      ? ' ' + (edges.length > 1 ? '8'.repeat(String(edges.length - 1).length) + '/' + edges.length : count)
      : suffix
    const { width, text } = measure(index, verb, suffix, reserve)
    const attrs =
      members || trunk
        ? `data-action="${trunk ? 'trunk' : 'summary'}" data-ids="${esc(edges.map((e) => e.id).join(' '))}"`
        : `data-action="edge" ${attr(edge.id)}`
    const title = edges.map((e) => names(e) + ' · ' + e.id + ' ' + e.description).join('\n')
    return `<g ${attrs} data-index="${index}" class="edge ${trunk ? 'trunk' : ''} ${line.ambiguous ? 'ambiguous' : ''} ${members ? 'summary' : ''} ${color} ${matched ? 'matched' : ''}">
    <title>${esc(title)}</title>
    ${d ? `<path class="hit" d="${d}"/><path class="curve" d="${d}" ${arrow ? `marker-end="url(#arrow-${matched ? 'selected' : color})"` : ''}/>` : ''}
    ${
      trunk
        ? ''
        : `<g class="edge-label" transform="translate(${mx},${my})">
    <rect x="${-width / 2}" y="-11" width="${width}" height="22" rx="6"/>
    <text y="4" text-anchor="middle">${esc(text)}</text></g>`
    }</g>`
  }
  const markers =
    '<defs>' +
    ['', 'in', 'out', 'selected']
      .map(
        (name) =>
          `<marker id="arrow-${name}" viewBox="0 0 10 10" markerWidth="7" markerHeight="7" refX="9" refY="5" orient="auto-start-reverse"><path d="M1 1 9 5 1 9" stroke="var(--arrow-${name || 'normal'})" stroke-width="1.5" fill="none"/></marker>`,
      )
      .join('') +
    '</defs>'

  function draw(frame: Frame, at: Camera, moving = false) {
    ;({ graph, view, scene, selected, placement, queryHits, filtering } = frame)
    camera = at
    if (moving) routedScene = undefined
    const hits = highlights(graph, queryHits)
    const route = highlights(graph, new Set(view.path?.nodes))
    el('regions').innerHTML = scene.regions
      .map(({ id, target, level, center: [x, y], size: [w, h] }) => {
        return `<div ${attr(target)} class="region ${hits.has(id) || route.has(id) ? 'relevant' : ''}" style="left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px">
      <button data-action="up" ${attr(id)} title="${esc(t('up', { n: level }))}">${icon('back', 15)} ${esc(label(target).name)}</button></div>`
      })
      .join('')

    if (routedScene !== scene) {
      const { logical, trunks } = routeScene(graph, view, scene, placement)
      routed = logical.map((r) => r.line)
      strokes = [...trunks, ...logical.map((r) => r.stroke)]
      routedScene = scene
    }
    el('edges').innerHTML = markers + strokes.map(edgeSvg).join('')
    el('nodes').innerHTML = scene.shown
      .map(({ target: id, center: [x, y], size: [w, h], id: pid }, i) => {
        const { name, code } = label(id)
        const color = direction(id)
        const hidden = graph.links
          .get(id)!
          .filter((l) => !scene.lines.some((line) => line.edge === l.edge)).length
        const expanded = view.expanded.has(id)
        const children = pid && graph.children.get(pid)
        const inside = pid && scene.internal.get(pid)?.length
        const matches = children && children.filter((p) => hits.has(p.id)).length
        const marker = pid && (route.has(pid) || hits.has(pid))
        const glyph =
          color === 'selected' ? 'focus' : color === 'in' ? 'branch' : color === 'out' ? 'code' : 'cube'
        return `<button class="node ${color} ${pid ? '' : 'temporary'} ${children ? 'grouped' : ''} ${queryHits.has(id) || marker ? 'matched' : filtering ? 'muted-hit' : ''}" data-action="select"
      ${attr(id)} data-row="${i}" title="${esc(name + ' · ' + code)}" style="left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px">
      <span class="tile">${icon(glyph, 20)}</span><span class="text"><span>${esc(name)}</span><code>${esc(code)}</code></span>
      ${
        !view.all && (hidden || expanded)
          ? `<span class="expand" data-action="expand" ${attr(id)}
        title="${esc(t(expanded ? 'collapse' : 'expand'))}">${expanded ? '−' : '+' + hidden}</span>`
          : ''
      }
      ${
        children
          ? `<span class="drill" data-action="drill" ${attr(pid!)} title="${esc(t('drill'))}">
          ${matches ? t('hits', { n: matches }) : t('children', { n: children.length })}${inside ? ' · ' + t('internalCount', { n: inside }) : ''} ${icon('next', 15)}</span>`
          : ''
      }
      ${checks(id).some(issues) ? '<span class="flag">' + icon('warning', 14) + '</span>' : ''}</button>`
      })
      .join('')
    arrangeLabels(canvas, strokes)
    paintHints()
  }
  return {
    draw,
    drawOutside,
    refreshFont,
    stroke: (i: number) => strokes[i],
    hints: (side: string) => outside.find((g) => g.side === side),
  }
}
