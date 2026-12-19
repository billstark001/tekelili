import { names } from './search.js'
import { arrangeLabels, arrangeHints } from './labels.js'
import { dragPath, routeScene, type Stroke } from './routing.js'
import { language } from './preferences.js'
import { icon, shapes } from './icons.js'
import { t, predicate } from './i18n.js'
import {
  highlights,
  outsideGroups,
  type Row,
  type Point,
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
  // A few predicates recur hundreds of times in a single projection.
  const sizes = new Map<string, { verb: string; width: number }>()
  return (name: string, suffix: string, reserve: string) => {
    const key = JSON.stringify([name, suffix, reserve])
    const old = sizes.get(key)
    if (old) return old
    const chars = Array.from(name)
    let verb = name
    if (ctx.measureText(name).width > 98) {
      let n = Math.min(chars.length, 40)
      do {
        verb = chars.slice(0, --n).join('') + '…'
      } while (n > 0 && ctx.measureText(verb).width > 98)
    }
    const size = {
      verb,
      width:
        Math.ceil(Math.max(ctx.measureText(verb + reserve).width, ctx.measureText(verb + suffix).width)) + 18,
    }
    if (sizes.size >= 512) sizes.clear()
    sizes.set(key, size)
    return size
  }
}

// A cubic never leaves the bounds of its control points. Include every
// subpath and the label, even for strokes whose endpoints are off screen.
function strokeBounds(stroke: Stroke, box?: { x: number; y: number; w: number; h: number }) {
  let left = Infinity,
    top = Infinity,
    right = -Infinity,
    bottom = -Infinity
  if (box) {
    left = box.x - box.w
    top = box.y - box.h
    right = box.x + box.w
    bottom = box.y + box.h
  }
  for (const piece of stroke.pieces)
    for (const [x, y] of piece) {
      left = Math.min(left, x)
      top = Math.min(top, y)
      right = Math.max(right, x)
      bottom = Math.max(bottom, y)
    }
  return { left, top, right, bottom }
}

export function createRenderer(
  canvas: HTMLElement,
  inViewport: (row: Row, camera: Camera, width: number, height: number) => boolean,
) {
  const world = canvas.querySelector<HTMLElement>('#world')!
  const hints = canvas.querySelector<HTMLElement>('#outside')!
  let graph: Graph, view: View, scene: Scene, selected: string, queryHits: Set<string>, filtering: boolean
  let camera: Camera
  let measure: ReturnType<typeof labelMeter>
  let current: ReturnType<typeof build> | undefined
  let layers = new WeakMap<Scene, ReturnType<typeof build>>()
  let locale = language.peek()
  function refreshFont() {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    const probe = document.createElementNS(svg.namespaceURI, 'text')
    const group = document.createElementNS(svg.namespaceURI, 'g')
    group.classList.add('edge')
    group.append(probe)
    svg.append(group)
    world.append(svg)
    measure = labelMeter(probe)
    svg.remove()
    layers = new WeakMap()
  }
  refreshFont()

  function direction(id: string) {
    if (id === selected || view.path?.nodes.includes(id)) return 'selected'
    return graph.links.get(selected)?.find((link) => link.other === id)?.dir ?? ''
  }
  const original = (line: Line) => line.members ?? [line.edge]
  const relevant = ({ id }: Pick<Edge, 'id'>) =>
    queryHits.has(id) || view.path?.edges.includes(id) || id === selected
  let outside: ReturnType<typeof outsideGroups> = []
  let hintMarkup = ''
  function updateInk(k: number) {
    current?.svg.style.setProperty('--line-unit', 1 / Math.max(k, 0.5) + 'px')
  }
  function drawOutside(at: Camera, mount = false) {
    camera = at
    if (!current) return
    // One viewport read before any class writes. Reading layout after each
    // edge invalidation forced a separate style pass for nearly every line.
    const w = canvas.clientWidth,
      h = canvas.clientHeight
    const { x, y, k } = at
    // Leave room for enlarged arrowheads and small pans near a boundary.
    const margin = 160
    for (const { group, stroke, bounds } of current.edges) {
      const distant =
        x + k * bounds.right < -margin ||
        y + k * bounds.bottom < -margin ||
        x + k * bounds.left > w + margin ||
        y + k * bounds.top > h + margin
      if (distant !== (group.style.display === 'none')) group.style.display = distant ? 'none' : ''
      const through = !stroke.lines.some(
        ({ a, b }) => inViewport(a, camera, w, h) || inViewport(b, camera, w, h),
      )
      group.classList.toggle('through', through)
    }
    if (mount) {
      updateInk(k)
      world.replaceChildren(current.root)
    }
    outside = view.all ? outsideGroups(current.routed, camera, w, h) : []
    const html = outside
      .map(({ side, entries }) => {
        const edges = new Set(entries.flatMap(({ line }) => original(line)))
        const active = entries.find(({ line }) => original(line).some(relevant))
        const { outside: row, dir } = active ?? entries[0]
        const text = t(dir === 'in' ? 'from' : 'to', { name: outsideLabel(row) })
        return `<button class="offscreen ${side} ${active ? 'matched' : ''}" data-action="outside" data-side="${side}"
      title="${esc(text)} · ${esc(t('outsideCount', { n: edges.size }))}"><span>${esc(text)}</span>${edges.size > 1 ? ' +' + (edges.size - 1) : ''}</button>`
      })
      .join('')
    if (html !== hintMarkup) hints.innerHTML = hintMarkup = html
    if (outside.length) arrangeHints(canvas, camera, scene.shown, current.labels)
  }

  function edgeSvg({ lines, d, mid: [mx, my] }: Stroke, index: number, edges: Edge[]) {
    const line = lines[0]
    const trunk = lines.length > 1
    const { edge, members } = line
    const suffix = members ? ' ×' + edges.length : line.ambiguous ? ' · ' + t('unresolved') : ''
    const reserve =
      members && edges.length > 1
        ? ' ' + '8'.repeat(String(edges.length - 1).length) + '/' + edges.length
        : suffix
    const { width, verb } = measure(predicate(edge.predicate), suffix, reserve)
    const attrs =
      members || trunk
        ? `data-action="${trunk ? 'trunk' : 'summary'}" data-ids="${esc(edges.map((e) => e.id).join(' '))}"`
        : `data-action="edge" ${attr(edge.id)}`
    const title = edges.map((e) => names(e) + ' · ' + e.id + ' ' + e.description).join('\n')
    return `<g ${attrs} data-index="${index}" class="edge ${trunk ? 'trunk' : ''} ${line.ambiguous ? 'ambiguous' : ''} ${members ? 'summary' : ''}">
    <title>${esc(title)}</title>
    ${d ? `<path class="hit" d="${d}"/><path class="curve" d="${d}"/>` : ''}
    ${
      trunk
        ? ''
        : `<g class="edge-label" transform="translate(${mx},${my})">
    <rect x="${-width / 2}" y="-11" width="${width}" height="22" rx="6"/>
    <text y="4" text-anchor="middle">${esc(members ? verb : verb + suffix)}</text></g>`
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

  // A projection owns its routed geometry and its DOM. Search, selection
  // and pointer motion only change decorations or the moving endpoints.
  function build(placement: string | null) {
    const root = document.createElement('div')
    const { logical, trunks } = routeScene(graph, view, scene, placement)
    const strokes = [...trunks, ...logical.map((r) => r.stroke)]
    const members = strokes.map((s) => [...new Set(s.lines.flatMap(original))])
    const visible = new Set(scene.lines.map((line) => line.edge))
    const regions = scene.regions
      .map(
        ({ id, target, level, center: [x, y], size: [w, h] }) =>
          `<div ${attr(target)} class="region" style="left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px">
      <button data-action="up" ${attr(id)} title="${esc(t('up', { n: level }))}">${icon('back', 15)} ${esc(label(target).name)}</button></div>`,
      )
      .join('')
    const nodes = scene.shown
      .map(({ target: id, center: [x, y], size: [w, h], id: pid }, i) => {
        const { name, code } = label(id)
        const hidden = graph.links.get(id)!.filter((l) => !visible.has(l.edge)).length
        const expanded = view.expanded.has(id)
        const children = pid && graph.children.has(pid)
        return `<button class="node ${pid ? '' : 'temporary'} ${children ? 'grouped' : ''}" data-action="select"
      ${attr(id)} data-row="${i}" title="${esc(name + ' · ' + code)}" style="left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px">
      <span class="tile">${icon('cube', 20)}</span><span class="text"><span>${esc(name)}</span><code>${esc(code)}</code></span>
      ${
        !view.all && (hidden || expanded)
          ? `<span class="expand" data-action="expand" ${attr(id)}
        title="${esc(t(expanded ? 'collapse' : 'expand'))}">${expanded ? '−' : '+' + hidden}</span>`
          : ''
      }
      ${
        children
          ? `<span class="drill" data-action="drill" ${attr(pid!)} title="${esc(t('drill'))}"> ${icon('next', 15)}</span>`
          : ''
      }
      ${checks(id).some(issues) ? '<span class="flag">' + icon('warning', 14) + '</span>' : ''}</button>`
      })
      .join('')
    root.innerHTML = `<div id="regions">${regions}</div><svg id="edges" xmlns="http://www.w3.org/2000/svg">${markers}${strokes.map((s, i) => edgeSvg(s, i, members[i])).join('')}</svg><div id="nodes">${nodes}</div>`
    const boxes = arrangeLabels(root, strokes, scene)
    const labels = boxes.map((box, i) => ({ ...box, line: logical[i].line }))
    const edges = [...root.querySelectorAll<SVGGElement>('.edge')].map((group, i) => {
      const text = group.classList.contains('summary') && group.querySelector('text')
      return {
        group,
        stroke: strokes[i],
        bounds: strokeBounds(strokes[i], boxes[i - trunks.length]),
        members: members[i],
        hit: group.querySelector('.hit'),
        path: group.querySelector('.curve'),
        text,
        verb: text ? text.textContent! : '',
        color: '',
      }
    })
    const cards = [...root.querySelectorAll<HTMLElement>('.node')].map((node) => ({
      node,
      color: '',
      count: -1,
    }))
    return {
      root,
      edges,
      cards,
      labels,
      svg: root.querySelector<SVGSVGElement>('#edges')!,
      routed: logical.map((r) => r.line),
      regions: root.querySelectorAll<HTMLElement>('.region'),
    }
  }

  function decorate(layer: ReturnType<typeof build>) {
    const hits = highlights(graph, queryHits)
    const route = highlights(graph, new Set(view.path?.nodes))
    layer.regions.forEach((region, i) => {
      const { id } = scene.regions[i]
      region.classList.toggle('relevant', hits.has(id) || route.has(id))
    })
    layer.cards.forEach((card, i) => {
      const { node } = card
      const { id: pid, target } = scene.shown[i]
      const color = direction(target)
      if (card.color !== color) {
        if (card.color) node.classList.remove(card.color)
        if (color) node.classList.add(color)
        card.color = color
        const glyph =
          color === 'selected' ? 'focus' : color === 'in' ? 'branch' : color === 'out' ? 'code' : 'cube'
        node.querySelector('.tile path')!.setAttribute('d', shapes[glyph])
      }
      const matched = queryHits.has(target) || (!!pid && (route.has(pid) || hits.has(pid)))
      node.classList.toggle('matched', matched)
      node.classList.toggle('muted-hit', !matched && filtering)
      const children = pid && graph.children.get(pid)
      if (!children) return
      const count = children.filter((p) => hits.has(p.id)).length
      if (card.count !== count) {
        card.count = count
        const inside = scene.internal.get(pid!)?.length
        node.querySelector('.drill')!.firstChild!.textContent =
          (count ? t('hits', { n: count }) : t('children', { n: children.length })) +
          (inside ? ' · ' + t('internalCount', { n: inside }) : '') +
          ' '
      }
    })
    for (const edge of layer.edges) {
      const { members, group, path, stroke, text } = edge
      const matched = members.some((e) => queryHits.has(e.id))
      const color = members.some((e) => e.id === selected || view.path?.edges.includes(e.id))
        ? 'selected'
        : members.some((e) => e.from === selected)
          ? 'out'
          : members.some((e) => e.to === selected)
            ? 'in'
            : ''
      if (edge.color !== color) {
        if (edge.color) group.classList.remove(edge.color)
        if (color) group.classList.add(color)
        edge.color = color
      }
      group.classList.toggle('matched', matched)
      if (stroke.arrow && path) {
        const url = `url(#arrow-${matched ? 'selected' : color})`
        if (path.getAttribute('marker-end') !== url) path.setAttribute('marker-end', url)
      }
      if (text) {
        const n = members.filter((e) => queryHits.has(e.id) || view.path?.edges.includes(e.id)).length
        const value = edge.verb + ' ' + (n && n < members.length ? n + '/' : '×') + members.length
        if (text.textContent !== value) text.textContent = value
      }
    }
  }

  function draw(frame: Frame, at: Camera) {
    ;({ graph, view, scene, selected, queryHits, filtering } = frame)
    if (locale !== language.value) {
      locale = language.value
      layers = new WeakMap()
    }
    const layer = layers.get(scene) ?? build(frame.placement)
    layers.set(scene, layer)
    decorate(layer)
    const mount = layer !== current
    current = layer
    drawOutside(at, mount)
  }

  // Keep the projection immutable during a drag. This makes cancellation
  // exact and avoids invalidating routes, labels and the inspector per frame.
  function drag(row: Row, delta: Point) {
    if (!current) return
    const card = current.cards[scene.shown.indexOf(row)]
    if (!card) return
    card.node.style.transform = delta[0] || delta[1] ? `translate(${delta[0]}px,${delta[1]}px)` : ''
    for (const { stroke, path, hit } of current.edges) {
      if (!path || !hit) continue
      const d = dragPath(stroke, row, delta)
      if (d === null) continue
      path.setAttribute('d', d)
      hit.setAttribute('d', d)
    }
  }
  return {
    draw,
    drawOutside,
    updateInk,
    drag,
    refreshFont,
    showing: (projection: Scene) => scene === projection,
    stroke: (i: number) => current!.edges[i].stroke,
    hints: (side: string) => outside.find((g) => g.side === side),
  }
}
