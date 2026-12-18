import { arrangeLabels, arrangeHints } from './labels.js'
import { routeScene, type Stroke } from './routing.js'
import { icon, type Icon } from './icons.js'
import { LiveMap, type Base } from './sync.js'
import {
  index,
  project,
  ratio,
  maxVisibleGap,
  zoomAt,
  convert,
  highlights,
  cardSize,
  freeSpace,
  pathBetween,
  type Graph,
  type Items,
  type View,
  type Row,
  type Point,
  type Line,
  type Edge,
  outsideGroups,
  type Placement,
} from './layout.js'
import {
  history,
  dialog,
  esc,
  message,
  modal,
  preview,
  source,
  status,
  syncNotice,
  type Snapshot,
  type Operation,
  type Check,
} from './dialogs.js'

const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T
const action = (name: string) => document.querySelector<HTMLButtonElement>(`[data-action="${name}"]`)!
const main = document.querySelector('main')!
const canvas = el('canvas'),
  search = el<HTMLInputElement>('search'),
  details = el('details')
const level = el<HTMLSelectElement>('level')
for (const button of document.querySelectorAll<HTMLElement>('[data-icon]')) {
  button.innerHTML = icon(button.dataset.icon as Icon)
  if (button.title) button.setAttribute('aria-label', button.title)
}
const narrow = () => window.innerWidth <= 760
main.classList.toggle('hide-library', innerWidth <= 1100)
main.classList.toggle('hide-details', narrow())

let snapshot: Snapshot, graph: Graph, items: Items
let layoutBase: Base | undefined
const live = new LiveMap({
  held: () => dialog.open || !!canvas.onpointermove || !!layoutBase,
  display,
  status: syncStatus,
})
dialog.addEventListener('close', () => live.resume())
let scene: ReturnType<typeof project>
let view: View
let selected = '',
  placement: string | null = null,
  pathStart = ''
let queryHits = new Set<string>(),
  unplaced = false
let camera = { x: 0, y: 0, k: 1 }
const past: { view: View; camera: typeof camera; selected: string; placement: string | null }[] = []
const issues = (c: Check) => !c.matches || !!c.warning
const checks = (id: string) => snapshot.checks.filter((c) => c.id === id)
const label = (id: string) => {
  const item = items[id]
  if (item?.type !== 'abstraction') return { name: id, code: id }
  const parts = /^([a-zA-Z_][\w:.(), -]*?)\s+([\p{Script=Han}].*)$/u.exec(item.name)
  return { name: parts?.[2] ?? item.name, code: parts?.[1] ?? id }
}
const button = (op: string, title: string, symbol: Icon, id = '', text = '') =>
  `<button data-action="${op}" data-id="${esc(id)}" class="${text ? '' : 'plain'}" title="${esc(title)}" aria-label="${esc(title)}">${icon(symbol, 15)}${esc(text)}</button>`
const uid = (prefix: string) => prefix + '-' + crypto.randomUUID().slice(0, 12)
const attr = (id: string) => `data-id="${esc(id)}"`
function dirty(): Operation[] {
  const before = snapshot.items
  const changes: Operation[] = []
  for (const [id, item] of Object.entries(items)) {
    if (item.type !== 'placement' || JSON.stringify(before[id]) === JSON.stringify(item)) continue
    changes.push({ op: Object.hasOwn(before, id) ? 'update' : 'create', id, item })
  }
  for (const [id, item] of Object.entries(before)) {
    if (item.type === 'placement' && !Object.hasOwn(items, id)) changes.push({ op: 'delete', id })
  }
  return changes
}

function syncStatus() {
  const warning = live.warning
  el('sync').hidden = !warning
  el('sync').textContent = warning
  el('sync').title = warning
  syncNotice(warning)
  if (!snapshot) return
  const undo = action('undo')
  const restore = !layoutBase && live.ownEdit === 'undo'
  undo.disabled = !layoutBase && !live.ownEdit
  undo.title = layoutBase ? '撤销布局草稿' : restore ? '恢复上次撤销的内容' : '撤销我的提交'
  undo.setAttribute('aria-label', undo.title)
  undo.classList.toggle('restore', restore)
  action('history').disabled = !!layoutBase || snapshot.history.previous == null
  action('save').disabled = !layoutBase || !!warning
}

function header() {
  const count = dirty().length
  el('workspace').textContent = snapshot.workspace
  el('build').textContent = `v${snapshot.version} · ${snapshot.commit}`
  el('revision').textContent = 'r' + snapshot.revision
  el('revision').title = `Tekelili ${snapshot.version} · ${snapshot.commit} · 工作图 r${snapshot.revision}`
  el('revision').classList.toggle('dirty', !!count)
  el('save-label').textContent = count ? `保存布局 · ${count}` : '保存布局'
  syncStatus()
  const failures = snapshot.checks.filter((c) => !c.matches)
  const warnings = snapshot.checks.filter((c) => c.matches && c.warning)
  const health = el('health')
  health.innerHTML =
    (failures.length ? `${failures.length} 处失配` : `${snapshot.checks.length} 处依据 · 无失配`) +
    (warnings.length ? ' · ' + warnings.length + ' 处警告' : '') +
    '<div class="spacer"></div>' +
    icon('next', 14)
  health.classList.toggle('issue', !!failures.length || !!warnings.length)
  el('back').hidden = !past.length
  action('map').classList.toggle('active', view.all)
  action('focus').classList.toggle('active', !view.all)
  const levels = [...new Set([view.level, ...graph.levels])].sort((a, b) => a - b)
  level.hidden = levels.length < 2
  level.innerHTML = levels.map((n) => `<option value="${n}">第 ${n} 层</option>`).join('')
  level.value = String(view.level)
  const trail = el('trail')
  trail.hidden = !view.path && !pathStart
  trail.innerHTML =
    (view.path
      ? `已追踪路径 · ${view.path.edges.length} 条关系`
      : `从 ${esc(label(pathStart).name)} 出发，选择终点`) + button('clearPath', '取消路径', 'close')
}

function list() {
  const term = search.value.trim().toLowerCase()
  const rows = unplaced
    ? graph.concepts.filter((c) => !graph.primary(c.id))
    : term
      ? [...graph.concepts, ...graph.relations, ...graph.notes]
      : graph.concepts
  queryHits = new Set()
  const html: string[] = []
  for (const row of rows) {
    const { id } = row
    const fields =
      row.type === 'annotation'
        ? [row.origin, row.content]
        : [row.type === 'relation' ? row.predicate : row.name, row.description]
    if (term && ![id, ...fields, ...checks(id).map((c) => c.at)].some((s) => s.toLowerCase().includes(term)))
      continue
    const target = row.type === 'annotation' ? row.target : id
    if (term) {
      queryHits.add(id)
      queryHits.add(target)
      const edge = items[target]
      if (edge.type === 'relation') {
        queryHits.add(edge.from)
        queryHits.add(edge.to)
      }
    }
    const { name, code } =
      row.type === 'abstraction' ? label(id) : { name: fields[row.type === 'annotation' ? 1 : 0], code: id }
    const degree = graph.links.get(id)?.length
    const bad = checks(id).some(issues)
    const glyph =
      row.type === 'annotation'
        ? 'note'
        : row.type === 'relation'
          ? 'branch'
          : graph.primary(id)
            ? 'cube'
            : 'pin'
    html.push(`<button class="result ${selected === target ? 'active' : ''}" data-action="visit" ${attr(id)}
      title="${esc(fields[0] + ' · ' + id)}">${icon(glyph, 16)}
      <span class="text"><span>${esc(name)}</span><code>${esc(code)}</code></span>
      ${bad ? '<span class="flag">' + icon('warning', 13) + '</span>' : `<span class="degree">${degree ?? ''}</span>`}</button>`)
  }
  el('all').textContent = term && !unplaced ? '命中 ' + html.length : '全部 ' + graph.concepts.length
  el('unplaced').textContent = '未放置 ' + graph.concepts.filter((c) => !graph.primary(c.id)).length
  el('all').classList.toggle('active', !unplaced)
  el('unplaced').classList.toggle('active', unplaced)
  el('results').innerHTML = html.join('') || '<p class="hint">没有符合条件的概念。</p>'
}

function currentRow() {
  const rows = scene.groups.get(selected)
  return (
    rows?.find((p) => p.id === placement) ??
    rows?.find((p) => p.id === graph.primary(selected)?.id) ??
    rows?.[0]
  )
}
function evidence(id: string) {
  return checks(id)
    .map(
      (c) => `<button class="ref" data-action="source" ${attr(id)} data-index="${c.sourceIndex}">
    <span class="row">${icon(c.source.path.toLowerCase().endsWith('.md') ? 'file' : 'code', 15)}<code>${esc(c.at)}</code>${icon('next', 14)}</span>
    ${status(c)}</button>`,
    )
    .join('')
}
function endpoint(id: string) {
  return `<button class="clip" data-action="visit" ${attr(id)} title="${esc(id)}">${esc(label(id).name)}</button>`
}
function inspector() {
  const item = items[selected]
  details.scrollTop = 0
  if (!item || (item.type !== 'abstraction' && item.type !== 'relation')) {
    details.innerHTML = `<div class="panel-head">详情 ${button('details', '关闭详情', 'close')}</div><p>选择概念或关系以查看详情。</p>`
    return
  }
  const concept = item.type === 'abstraction'
  const ambiguous = !concept && scene.lines.some((l) => l.ambiguous && l.edge.id === selected)
  const notes = graph.notes.filter((n) => n.target === selected)
  const links = graph.links.get(selected) ?? []
  const row = currentRow()
  const copies = graph.positions.filter((p) => p.target === selected)
  const active = copies.find((p) => p.id === placement) ?? copies.find((p) => p.id === row?.id)
  placement = active?.id ?? null
  const isMain = active?.primary
  const inside = active && scene.internal.get(active.id)
  const multiCount = inside?.filter((e) => scene.multiple.has(e.id)).length
  const other = scene.multiple.get(selected)
  const title = concept ? label(selected).name : item.predicate
  const idLine = concept ? label(selected).code : selected
  const count = checks(selected).length
  details.innerHTML = `<div class="panel-head"><span class="row">${icon(concept ? 'cube' : 'branch', 16)}${concept ? '概念详情' : '关系详情'}</span>
    <div class="row">${concept ? button('edit', '编辑概念', 'edit') : ''}${button('details', '关闭详情', 'close')}</div></div>
    <h1>${esc(title)}</h1><div class="identity"><code>${esc(idLine)}</code>
    ${idLine !== selected ? `<small>· ID ${esc(selected)}</small>` : ''}</div>
    ${concept ? '' : `<div class="line">${endpoint(item.from)}${icon('arrow')}${endpoint(item.to)}</div>`}
    ${ambiguous ? '<p class="notice">归属未定。连线指向当前阅读的一处位置，原始关系没有指定使用它的模块。</p>' : ''}
    ${scene.unresolved.some((e) => e.id === selected) ? '<p class="notice">归属未定。缺少位置或存在多个可能的区域。</p>' : ''}
    ${item.description ? `<p>${esc(item.description)}</p>` : ''}
    ${
      other
        ? `<div class="block alternatives"><h3>多处表达</h3>${multipleNote}
      ${other.map((p) => button('locate', '定位至' + placeLabel(p), 'pin', p.id, placeLabel(p))).join('')}</div>`
        : ''
    }
    ${
      concept
        ? `<div class="actions">${button('visit', '聚焦此概念', 'focus', selected, '聚焦')}
      ${button('path', '选择路径起点', 'path', selected, '追踪路径')}
      ${
        active
          ? button(
              'position',
              '管理位置',
              'pin',
              selected,
              copies.length > 1 ? '位置 × ' + copies.length : '位置',
            )
          : button('place', '放到当前层', 'pin', selected, '放置')
      }
      ${active && graph.children.has(active.id) ? button('drill', '查看内部细节', 'next', active.id, '看内部') : ''}
      ${inside ? button('internal', '查看区域内部关系', 'branch', active!.id, inside.length + ' 条内部关系') : ''}
      ${multiCount ? button('multiple', '查看本区的多处表达', 'map', active!.id, '多处表达 ' + multiCount) : ''}</div>`
        : ''
    }
    <div class="block"><h3>原文依据 <small>${count}</small></h3>
      ${evidence(selected) || '<small>尚未登记原文</small>'}</div>
    ${
      links.length
        ? `<div class="block"><h3>关联概念 <small>${links.length}</small></h3>
      ${links
        .map(
          ({ other, edge, dir }) => `<div class="line ${dir}"><span class="dir">${icon('arrow', 16)}</span>
      ${endpoint(other)}<button class="verb" data-action="edge" ${attr(edge.id)}
      title="${esc(edge.id + ' · ' + edge.description)}">${esc(edge.predicate)}</button></div>`,
        )
        .join('')}</div>`
        : ''
    }
    <div class="block"><h3>备注 <small>${notes.length}</small><div class="spacer"></div>
      ${button('addNote', '添加备注', 'plus')}</h3>${
        notes
          .map(
            (n) => `<div class="note ${queryHits.has(n.id) ? 'matched' : ''}" data-note="${esc(n.id)}">
      <div class="row">${esc(n.origin)}${button('editNote', '编辑备注', 'edit', n.id)}</div>
      ${n.rule ? `<small>规则 · ${esc(n.rule)}</small>` : ''}<p>${esc(n.content)}</p>${evidence(n.id)}</div>`,
          )
          .join('') || '<small>暂无备注</small>'
      }</div>
    ${concept ? `<p class="muted"><small>${active ? `第 ${active.level} 层 · ${isMain ? '主位置' : '副位置'} · ${esc(active.id)}` : '临时显示 · 拖动即可放置'}</small></p>` : ''}`
}

function direction(id: string) {
  if (id === selected || view.path?.nodes.includes(id)) return 'selected'
  return graph.links.get(selected)?.find((link) => link.other === id)?.dir ?? ''
}
const original = (line: Line) => line.members ?? [line.edge]
const relevant = ({ id }: Pick<Edge, 'id'>) =>
  queryHits.has(id) || view.path?.edges.includes(id) || id === selected
const names = (e: Edge) => `${label(e.from).name} ${e.predicate} → ${label(e.to).name}`
const multipleNote =
  '<small>同一端点还在其他区域出现。就地显示不限定关系的适用范围，也不能证明跨区调用。请核对原边的条件和依据。</small>'
function placeLabel(p: { id: string; target: string }) {
  const names = [label(p.target).name]
  for (let area = graph.parents.get(p.id); area; area = graph.parents.get(area.id)) {
    names.unshift(label(area.target).name)
  }
  return names.join(' / ')
}
function edgeSection(kind: string, heading: string, edges: Edge[], context?: Map<string, string[]>) {
  if (!edges.length) return ''
  const unique = [...new Map(edges.map((e) => [e.id, e])).values()]
  return `<section class="block" data-kind="${kind}"><h3>${esc(heading)} <small>${unique.length}</small></h3>
    ${unique
      .toSorted(
        (a, b) =>
          Number(relevant(b)) - Number(relevant(a)) ||
          Number(scene.multiple.has(b.id)) - Number(scene.multiple.has(a.id)),
      )
      .map(
        (e) =>
          `<button class="original ${relevant(e) ? 'matched' : ''}" data-action="edge" ${attr(e.id)}>
      <span>${esc(names(e))}</span>
      <small>${esc([...(context?.get(e.id) ?? []), e.id].join(' · '))}</small>
      ${scene.multiple.has(e.id) ? `<span class="other-place">多处表达 · ${esc(scene.multiple.get(e.id)!.map(placeLabel).join('、'))}</span>` : ''}
      ${e.description ? `<span class="condition">${esc(e.description)}</span>` : ''}</button>`,
      )
      .join('')}</section>`
}

function showEdges(title: string, content: string) {
  showDetails()
  details.scrollTop = 0
  details.innerHTML = `<div class="panel-head">${icon('branch', 16)} 原始关系 ${button('details', '关闭详情', 'close')}</div>
    <h1>${esc(title)}</h1>${content}`
}

function relationList(multipleOnly = false, area = '') {
  const areas = new Map<string, string[]>()
  for (const [id, edges] of scene.internal) {
    const name = label((items[id] as Placement).target).name
    for (const edge of edges) {
      const list = areas.get(edge.id) ?? []
      list.push(name)
      areas.set(edge.id, list)
    }
  }
  if (multipleOnly) {
    const edges = (scene.internal.get(area) ?? graph.relations).filter((e) => scene.multiple.has(e.id))
    const heading = area ? label((items[area] as Placement).target).name : `第 ${view.level} 层`
    return showEdges('多处表达', multipleNote + edgeSection('multiple', heading, edges, areas))
  }
  showEdges(
    `第 ${view.level} 层 · ${graph.relations.length} 条关系`,
    '<p>按原始关系 ID 计数。多处表达的关系只计一次。</p>' +
      (scene.multiple.size
        ? `<div class="actions">${button('multiple', '仅看多处表达', 'map', '', '多处表达 ' + scene.multiple.size)}</div>`
        : '') +
      edgeSection('unresolved', '归属未定', scene.unresolved) +
      (scene.unresolved.length
        ? '<p>缺少位置、区域重叠或存在多种归属。保留原始端点，不推断模块间的依赖。</p>'
        : '') +
      edgeSection('internal', '区域内部', [...scene.internal.values()].flat(), areas) +
      edgeSection(
        'summary',
        '区域汇总 · 虚线',
        scene.lines.flatMap((l) => l.members ?? []),
      ) +
      edgeSection(
        'direct',
        '直接关系 · 实线',
        scene.lines.filter((l) => !l.members).map((l) => l.edge),
      ),
  )
}

let routedScene: typeof scene | undefined
let strokes: Stroke[] = []
let routed: Line[] = []
let outside: ReturnType<typeof outsideGroups> = []
function outsideLabel(row: Row) {
  const area = row.id && graph.parents.get(row.id)
  return (area ? label(area.target).name + ' / ' : '') + label(row.target).name
}

function drawOutside() {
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
      const text = (dir === 'in' ? '来自 ' : '到 ') + outsideLabel(row)
      return `<button class="offscreen ${side} ${active ? 'matched' : ''}" data-action="outside" data-side="${side}"
      title="${esc(text)} · 查看 ${edges.size} 条屏外关系"><span>${esc(text)}</span>${edges.size > 1 ? ' +' + (edges.size - 1) : ''}</button>`
    })
    .join('')
  arrangeHints(canvas, camera.k)
}

function outsideList(side: string) {
  const group = outside.find((g) => g.side === side)
  if (!group) return
  const byPlace = Map.groupBy(group.entries, (entry) => entry.outside.id!)
  const content = [...byPlace]
    .map(
      ([id, entries]) =>
        `<div class="actions">${button('locate', '定位此处', 'pin', id, outsideLabel(entries[0].outside))}</div>` +
        edgeSection(
          'outside',
          '屏外关系',
          entries.flatMap(({ line }) => original(line)),
        ),
    )
    .join('')
  showEdges('屏外端点', content)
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
  const predicate = edge.predicate.length > 8 ? edge.predicate.slice(0, 7) + '…' : edge.predicate
  const count =
    hits.length && hits.length < edges.length ? `${hits.length}/${edges.length}` : '×' + edges.length
  const text = predicate + (members ? ' ' + count : line.ambiguous ? ' · 归属未定' : '')
  const digits = edges.length > 1 ? `${edges.length - 1}/${edges.length}`.length : 2
  const width = Array.from(predicate).length * 12 + 18 + (members ? 6 + digits * 8 : line.ambiguous ? 66 : 0)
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
      (name, i) =>
        `<marker id="arrow-${name}" viewBox="0 0 10 10" markerWidth="7" markerHeight="7" refX="9" refY="5" orient="auto-start-reverse"><path d="M1 1 9 5 1 9" stroke="${['#afb5c7', '#64afa6', '#d9a862', '#623ee7'][i]}" stroke-width="1.5" fill="none"/></marker>`,
    )
    .join('') +
  '</defs>'
function draw(updateOutside = true) {
  for (const note of details.querySelectorAll<HTMLElement>('[data-note]'))
    note.classList.toggle('matched', queryHits.has(note.dataset.note!))
  const hits = highlights(graph, queryHits)
  const route = highlights(graph, new Set(view.path?.nodes))
  const filtering = !!search.value.trim()
  const chip = el('slice')
  chip.hidden = !filtering
  chip.innerHTML = filtering
    ? icon('search', 14) +
      '<span>' +
      esc(search.value.trim()) +
      '</span>' +
      button('clearSearch', '清除搜索', 'close')
    : ''
  el('regions').innerHTML = scene.regions
    .map(({ id, target, level, center: [x, y], size: [w, h] }) => {
      return `<div ${attr(target)} class="region ${hits.has(id) || route.has(id) ? 'relevant' : ''}" style="left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px">
      <button data-action="up" ${attr(id)} title="回到第 ${level} 层">${icon('back', 15)} ${esc(label(target).name)}</button></div>`
    })
    .join('')

  const relations = action('relations')
  relations.hidden = !view.all || !graph.relations.length
  relations.textContent =
    `关系 ${graph.relations.length}` +
    (scene.multiple.size ? ` · 多处表达 ${scene.multiple.size}` : '') +
    (scene.unresolved.length ? ` · 待定 ${scene.unresolved.length}` : '')
  for (const row of details.querySelectorAll<HTMLElement>('.original'))
    row.classList.toggle('matched', relevant({ id: row.dataset.id! }))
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
        title="${expanded ? '折叠' : '展开相邻概念'}">${expanded ? '−' : '+' + hidden}</span>`
          : ''
      }
      ${
        children
          ? `<span class="drill" data-action="drill" ${attr(pid!)} title="查看内部细节">
          ${matches ? matches + ' 处相关' : children.length + ' 个细节'}${inside ? ' · ' + inside + ' 条内部关系' : ''} ${icon('next', 15)}</span>`
          : ''
      }
      ${checks(id).some(issues) ? '<span class="flag">' + icon('warning', 14) + '</span>' : ''}</button>`
    })
    .join('')
  arrangeLabels(canvas)
  if (updateOutside) drawOutside()
  el('empty').hidden = !!scene.shown.length
  el('empty').innerHTML = graph.concepts.length
    ? '本层没有位置<br>从概念索引选择后放置'
    : '从第一个概念开始<br>' + button('new', '新建概念', 'plus', '', '新建概念')
}

function transform() {
  const { x, y, k } = camera
  el('world').style.transform = `translate(${x}px,${y}px) scale(${k})`
  // Preserve screen stroke and dash sizes when the world rebases by 4×.
  // At very distant fits let ink shrink with the remaining space.
  canvas.style.setProperty('--line-unit', 1 / Math.max(k, 0.5) + 'px')
  canvas.style.backgroundSize = (k < 0.65 ? 40 : 22) * k + 'px ' + (k < 0.65 ? 40 : 22) * k + 'px'
  canvas.style.backgroundPosition = `${x}px ${y}px`
  canvas.classList.toggle('far', k < 0.58)
  drawOutside()
  el('scale').textContent = Math.round(k * 100) + '%'
}
function fit() {
  if (!scene?.shown.length) return transform()
  const rows = view.all ? [...scene.shown, ...scene.regions] : scene.shown
  const bounds = (dim: number) => {
    const lo = Math.min(...rows.map((p) => p.center[dim] - p.size[dim] / 2))
    const hi = Math.max(...rows.map((p) => p.center[dim] + p.size[dim] / 2))
    return { mid: (lo + hi) / 2, span: hi - lo }
  }
  const w = canvas.clientWidth,
    h = canvas.clientHeight
  const x = bounds(0),
    y = bounds(1)
  const k = Math.max(0.08, Math.min(1.12, (w - 66) / x.span, (h - 172) / y.span))
  camera = { x: w / 2 - k * x.mid, y: h / 2 - k * y.mid, k }
  transform()
}
function inViewport(row: Row, at: typeof camera) {
  const [x, y] = row.center,
    [w, h] = row.size
  return (
    Math.abs(at.x + x * at.k - canvas.clientWidth / 2) < (canvas.clientWidth + w * at.k) / 2 &&
    Math.abs(at.y + y * at.k - canvas.clientHeight / 2) < (canvas.clientHeight + h * at.k) / 2
  )
}
function zoom(k: number, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
  if (!view || canvas.onpointermove) return
  const next = zoomAt(camera, view.level, k, [x, y], graph.levels)
  if (next.level !== view.level) {
    const candidate = { ...view, level: next.level }
    const projected = project(graph, candidate, placement)
    // A blank or unrelated part of a sparse map shouldn't take over the viewport.
    const readable = projected.shown.some((row) => {
      if (!inViewport(row, next.camera)) return false
      if (next.level < view.level) return true
      return row.id && (items[row.id] as Placement).level === next.level
    })
    if (!readable) {
      camera = zoomAt(camera, view.level, k, [x, y], []).camera
      return transform()
    }
    camera = next.camera
    view = candidate
    render(false, projected)
    return
  }
  camera = next.camera
  transform()
}

// Explicit navigation centers a chosen place. Wheel zoom above never snaps
// to the primary placement, nor does it replace the route or refit the map.
function navigate(n: number, pos?: Placement, spatial = false, locate?: string) {
  remember()
  if (locate && pos) {
    selected = pos.target
    placement = locate
  }
  if (spatial) view.all = true
  const x = canvas.clientWidth / 2,
    y = canvas.clientHeight / 2
  const pivot: Point = [(x - camera.x) / camera.k, (y - camera.y) / camera.k]
  const center = pos?.center ?? pivot
  const from = pos?.level ?? view.level
  let [cx, cy] = Math.abs(n - from) <= maxVisibleGap ? convert(center, from, n) : [0, 0]
  const k =
    pos && n > pos.level
      ? Math.max(
          0.5,
          Math.min(
            1.12,
            (canvas.clientWidth - 70) / (pos.size[0] * ratio),
            (canvas.clientHeight - 172) / (pos.size[1] * ratio),
          ),
        )
      : 1
  view.level = n
  const projected = project(graph, view, placement)
  // Jumping over a level can land in the gap between two components.
  // Preserve the chosen area when possible, otherwise use its nearest card.
  const next = { x: x - cx * k, y: y - cy * k, k }
  if (projected.shown.length && !projected.shown.some((row) => inViewport(row, next))) {
    const distance = (r: Row) => Math.hypot(r.center[0] - cx, r.center[1] - cy)
    const closest = projected.shown.reduce((a, b) => (distance(a) < distance(b) ? a : b))
    ;[cx, cy] = closest.center
  }
  camera = { x: x - cx * k, y: y - cy * k, k }
  render(false, projected)
}

function render(refit = true, projected = project(graph, view, placement)) {
  scene = projected
  header()
  list()
  draw(false)
  inspector()
  if (refit) fit()
  else transform()
}

function remember() {
  past.push(structuredClone({ view, camera, selected, placement }))
  if (past.length > 32) past.shift()
}
function focus(id: string) {
  selected = id
  const location = graph.positions.find((p) => p.id === placement && p.target === id) ?? graph.primary(id)
  placement = location?.id ?? null
  view = {
    root: id,
    level: location?.level ?? view?.level ?? 0,
    expanded: new Set([id]),
    all: false,
    path: null,
  }
}
function visit(id: string) {
  const item = items[id]
  if (!item) return
  if (item.type === 'annotation' || item.type === 'placement') {
    visit(item.target)
    if (item.type === 'annotation') showDetails()
    for (const note of details.querySelectorAll<HTMLElement>('.note')) {
      if (note.dataset.note === id) note.scrollIntoView({ block: 'nearest' })
    }
    return
  }
  if (innerWidth <= 1100) main.classList.add('hide-library')
  if (pathStart && item.type === 'abstraction') {
    const route = pathBetween(graph, pathStart, id)
    if (!route) return message('这两个概念之间没有已登记的路径')
    remember()
    focus(pathStart)
    view.expanded.clear()
    view.path = route
    pathStart = ''
    selected = id
  } else {
    remember()
    focus(item.type === 'relation' ? item.from : id)
    selected = id
  }
  if (!narrow() || item.type === 'relation') showDetails()
  render()
}

// Keep a traced route when a new, shorter route appears elsewhere.
function reconcileView() {
  if (!graph.links.has(pathStart)) pathStart = ''
  if (!Object.hasOwn(items, selected)) selected = view.root
  if (placement && !Object.hasOwn(items, placement)) placement = null
  if (view.all && !graph.levels.includes(view.level)) view.level = graph.levels[0] ?? 0
  const path = view.path
  if (
    path &&
    !path.edges.every((edge, i) =>
      graph.links
        .get(path.nodes[i])
        ?.some((link) => link.edge.id === edge && link.other === path.nodes[i + 1]),
    )
  ) {
    view.path = null
    view.expanded.add(view.root)
    message('追踪的关系已变化，请重新选择路径')
  }
}

function display(data: Snapshot, after?: string) {
  const reset = !snapshot || data.generation !== snapshot.generation
  const scroll = details.scrollTop
  const results = el('results').scrollTop
  snapshot = data
  layoutBase = undefined
  items = Object.assign(Object.create(null), snapshot.items)
  graph = index(items)
  if (reset) {
    past.length = 0
    placement = null
    pathStart = ''
  } else {
    for (let i = past.length - 1; i >= 0; --i) if (!graph.links.has(past[i].view.root)) past.splice(i, 1)
  }
  if (after && graph.links.has(after)) focus(after)
  else if (reset || !graph.links.has(view.root)) {
    focus(graph.home)
    view.all = graph.levels.length > 1
    if (view.all) view.level = graph.levels[0]
  } else {
    reconcileView()
    render(false)
    details.scrollTop = scroll
    el('results').scrollTop = results
    return
  }
  render()
}

// Layout gestures accumulate a draft. Text edits have their own explicit
// preview; neither batch copies unrelated visible evidence into inputs.
function edit(kind: string, id: string) {
  if (dirty().length) return message('请先保存布局，或重新读取以放弃布局草稿。')
  const base = snapshot
  const target = selected
  const create = kind === 'new' || kind === 'addNote'
  const note = kind === 'editNote' || kind === 'addNote'
  const old = !create ? items[id] : undefined
  const first = old?.type === 'annotation' ? old.origin : old?.type === 'abstraction' ? old.name : ''
  const second = old?.type === 'annotation' ? old.content : old?.type === 'abstraction' ? old.description : ''
  const title = (create ? '新建' : '编辑') + (note ? '备注' : '概念')
  const rule = old?.type === 'annotation' ? old.rule : undefined
  const key = create ? uid(note ? 'note' : 'concept') : id
  modal(
    title,
    `<small>r${base.revision} · ${esc(key)}</small><label>${note ? '出处' : '名称'}<input name="first" required value="${esc(first)}"></label>
    <label>${note ? '内容' : '说明'}<textarea name="second" ${note ? 'required' : ''}>${esc(second)}</textarea></label>
    ${rule ? `<label class="row"><input name="take" type="checkbox" required>接管规则 ${esc(rule)} 的备注，改为人工维护</label>` : ''}
    ${old?.sources?.length ? '<small>改动正文会复核此对象的全部依据。</small>' : ''}`,
    '预览更改',
    async (form) => {
      const a = String(form.get('first')).trim(),
        b = String(form.get('second')).trim()
      if (!a || (note && !b)) throw Error('请填写必填项')
      const item = note
        ? { ...old, type: 'annotation' as const, target, origin: a, content: b, rule: undefined }
        : { ...old, type: 'abstraction' as const, name: a, description: b }
      await preview(
        live,
        base,
        [{ op: create ? 'create' : 'update', id: key, item }],
        kind === 'new' ? key : undefined,
      )
    },
    true,
  )
}
function draft(refit = true) {
  // The displayed snapshot is pinned throughout the gesture or modal.
  layoutBase = dirty().length ? (layoutBase ?? snapshot) : undefined
  graph = index(items)
  render(refit)
  live.resume()
}
function place(center?: Point) {
  const current = currentRow()
  const spot = center ?? current?.center ?? [0, 0]
  const existing = graph.positions.filter((p) => p.level === view.level)
  const primary = !graph.primary(selected)
  placement = uid('pos')
  items[placement] = {
    type: 'placement',
    target: selected,
    center: freeSpace(existing, spot),
    size: cardSize,
    level: view.level,
    primary,
  }
  draft()
}
function positionDialog() {
  const id = placement
  if (!id) return
  const old = items[id] as Placement
  const others = graph.positions.filter((p) => p.target === selected && p.id !== id)
  const field = (name: string, title: string, value: number, min = 0) =>
    `<label>${title}<input type="number" required step="any" name="${name}" min="${min}" value="${value}"></label>`
  modal(
    '管理位置',
    `<p>${esc(label(selected).name)} · ${esc(id)}</p><div class="row">
    ${field('level', '层级', old.level)}${field('width', '宽度', old.size[0], 1)}${field('height', '高度', old.size[1], 1)}</div>
    <label class="row"><input name="primary" type="checkbox" ${old.primary ? 'checked disabled' : ''}>设为主位置</label>
    <p>宽高为展开预留空间。调整层级会换算中心坐标，保持地图位置。</p>
    <div class="actions"><button type="button" data-action="duplicate">${icon('plus')}再放一处</button>
    <button type="button" class="danger" data-action="remove">${icon('remove')}移除此处</button></div>`,
    '更新布局',
    (form) => {
      const n = Number(form.get('level'))
      if (!Number.isInteger(n) || n < 0 || n > 4294967295) throw Error('层级需要非负整数')
      const center = convert(old.center, old.level, n)
      if (!center.every(Number.isFinite) || convert(center, n, old.level).some((v, i) => v !== old.center[i]))
        throw Error('层级跨度超出可表示的坐标范围')
      if (form.has('primary'))
        for (const p of others) items[p.id] = { ...(items[p.id] as Placement), primary: false }
      items[id] = {
        ...old,
        center,
        primary: old.primary || form.has('primary'),
        level: n,
        size: [Number(form.get('width')), Number(form.get('height'))],
      }
      view.level = n
      draft()
    },
  )
}
function removePosition() {
  if (!placement) return
  const old = items[placement] as Placement
  delete items[placement]
  const next = graph.positions.find((p) => p.target === selected && p.id !== placement)
  if (old.primary && next) items[next.id] = { ...(items[next.id] as Placement), primary: true }
  placement = null
  if (view.all && !next) focus(selected)
  draft()
}
function review() {
  const rows = snapshot.checks
    .slice()
    .sort((a, b) => Number(a.matches) - Number(b.matches) || Number(issues(b)) - Number(issues(a)))
  modal(
    '已登记的依据',
    `<p>共 ${rows.length} 处，${rows.filter(issues).length} 处待核对。匹配只说明原位置内容一致，未核对解释和新增分支。</p>
    <div class="scroll">${rows
      .map(
        (c) => `<button class="ref" data-action="reviewItem" ${attr(c.id)}>
      <span class="row"><b>${esc(c.id)}</b><code>${esc(c.at)}</code></span>${status(c)}</button>`,
      )
      .join('')}</div>`,
  )
}
function showDetails() {
  main.classList.remove('hide-details')
  if (narrow()) main.classList.add('hide-library')
}
function toggle(name: string) {
  main.classList.toggle('hide-' + name)
  if (narrow() && !main.classList.contains('hide-' + name))
    main.classList.add(name === 'library' ? 'hide-details' : 'hide-library')
}

async function run(button: HTMLElement) {
  const { action: op, id = '' } = button.dataset
  if (!snapshot) return live.reload()
  switch (op) {
    case 'reload':
      if (layoutBase)
        return modal('放弃未保存的布局？', '<p>重新读取工作区会丢弃当前草稿。</p>', '放弃并刷新', () =>
          live.reload(true),
        )
      await live.reload()
      break
    case 'save':
      if (layoutBase) await preview(live, layoutBase, dirty())
      break
    case 'history':
      history(live, snapshot, true)
      break
    case 'undo':
      if (layoutBase) {
        modal('撤销布局草稿？', '<p>放弃本地布局调整，已保存的工作图保持不变。</p>', '撤销草稿', () =>
          display(snapshot),
        )
      } else if (live.ownEdit) history(live, snapshot, false)
      break
    case 'review':
      review()
      break
    case 'reviewItem':
      dialog.close()
      visit(id)
      showDetails()
      break
    case 'library':
    case 'details':
      toggle(op)
      break
    case 'clearSearch':
      search.value = ''
      list()
      draw()
      break
    case 'drill':
    case 'up': {
      const pos = items[id] as Placement
      navigate(pos.level + (op === 'drill' ? 1 : 0), pos, true)
      break
    }
    case 'list':
    case 'unplaced':
      unplaced = op === 'unplaced'
      list()
      draw()
      break
    case 'visit':
      visit(id)
      break
    case 'internal':
      showEdges(
        label((items[id] as Placement).target).name,
        edgeSection('internal', '区域内部', scene.internal.get(id)!),
      )
      break
    case 'relations':
      relationList()
      break
    case 'multiple':
      relationList(true, id)
      break
    case 'trunk':
      showEdges(
        '共享线段',
        edgeSection(
          'trunk',
          '经过此处的原始关系',
          strokes[Number(button.dataset.index)].lines.flatMap(original),
        ),
      )
      break
    case 'summary': {
      const { a, b, members } = strokes[Number(button.dataset.index)].lines[0]
      showEdges(
        `${label(a.target).name} → ${label(b.target).name}`,
        edgeSection('summary', '区域汇总 · 虚线', members!),
      )
      break
    }
    case 'outside':
      outsideList(button.dataset.side!)
      break
    case 'locate': {
      const pos = items[id] as Placement
      navigate(pos.level, pos, true, id)
      if (narrow()) main.classList.add('hide-details')
      break
    }
    case 'select':
    case 'edge':
      if (pathStart && op === 'select') return visit(id)
      selected = id
      placement = scene.shown[Number(button.dataset.row)]?.id ?? null
      if (placement && scene.groups.get(id)!.length > 1) scene = project(graph, view, placement)
      showDetails()
      list()
      draw()
      inspector()
      break
    case 'source': {
      const check = checks(id).find((c) => c.sourceIndex === Number(button.dataset.index))
      if (check) await source(snapshot, check)
      break
    }
    case 'back': {
      const prev = past.pop()
      if (prev) {
        ;({ view, camera, selected, placement } = prev)
        pathStart = ''
        reconcileView()
        render(false)
      }
      break
    }
    case 'path':
      pathStart = selected
      view.path = null
      header()
      if (narrow()) main.classList.add('hide-details')
      break
    case 'clearPath':
      pathStart = ''
      view.path = null
      view.expanded.add(view.root)
      render(!view.all)
      break
    case 'expand':
      remember()
      if (view.expanded.has(id)) view.expanded.delete(id)
      else view.expanded.add(id)
      selected = id
      placement = scene.shown[Number(button.closest<HTMLElement>('.node')?.dataset.row)]?.id ?? null
      render()
      break
    case 'focus':
      if (selected) visit(selected)
      break
    case 'map':
      remember()
      view.all = true
      view.level = graph.levels[0] ?? 0
      render()
      break
    case 'scale':
      zoom(1)
      break
    case 'minus':
      zoom(camera.k / 1.2)
      break
    case 'plus':
      zoom(camera.k * 1.2)
      break
    case 'fit':
      fit()
      break
    case 'edit':
    case 'new':
    case 'editNote':
    case 'addNote':
      edit(op, id || selected)
      break
    case 'position':
      positionDialog()
      break
    case 'remove':
      dialog.close()
      removePosition()
      break
    case 'duplicate':
      dialog.close()
      place()
      break
    case 'place':
      place()
      break
  }
}
document.addEventListener('click', (event) => {
  const button = (event.target as Element).closest<HTMLElement>('[data-action]')
  if (button)
    run(button).catch((err) =>
      modal('操作未完成', `<p>${esc(String(err))}</p><p>请重新读取工作区后复核。本次草稿尚未提交。</p>`),
    )
})
level.onchange = () => {
  const n = Number(level.value)
  const here = scene.shown.find((p) => p.id === placement && inViewport(p, camera))
  const pos = here?.id ? graph.positions.find((p) => p.id === here.id) : undefined
  navigate(n, pos && n === pos.level + 1 ? pos : undefined)
}
search.oninput = () => {
  if (!snapshot) return
  list()
  draw()
}
document.addEventListener('keydown', (e) => {
  if (dialog.open || !snapshot) return
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    main.classList.remove('hide-library')
    if (narrow()) main.classList.add('hide-details')
    search.focus()
    search.select()
  } else if (e.target === search) {
    if (e.key === 'Enter') el('results').querySelector('button')?.click()
  } else if (e.key === 'f') fit()
  else if (e.key === 'Escape') {
    if (pathStart || view.path) action('clearPath').click()
    else if (narrow()) main.classList.add('hide-library', 'hide-details')
    else if (innerWidth <= 1100) main.classList.add('hide-library')
  }
})
canvas.addEventListener(
  'wheel',
  (e) => {
    if (!snapshot) return
    e.preventDefault()
    const rect = canvas.getBoundingClientRect()
    zoom(camera.k * Math.exp(-e.deltaY * 0.002), e.clientX - rect.x, e.clientY - rect.y)
  },
  { passive: false },
)
canvas.addEventListener('pointerdown', (e) => {
  const hit = e.target as Element
  if (
    !snapshot ||
    e.button !== 0 ||
    !e.isPrimary ||
    hit.closest('.tools,#trail,#empty,#slice,#outside,.expand,.drill,.edge,.region button')
  )
    return
  if (innerWidth <= 1100) main.classList.add('hide-library')
  if (narrow()) main.classList.add('hide-details')
  const node = hit.closest<HTMLElement>('.node')
  const row: Row | undefined = node ? scene.shown[Number(node.dataset.row)] : undefined
  const start = row?.center
  const initial = { ...camera }
  let moved = false
  canvas.onpointermove = (event) => {
    if (event.pointerId !== e.pointerId) return
    const dx = event.clientX - e.clientX,
      dy = event.clientY - e.clientY
    if (!moved && Math.hypot(dx, dy) < 4) return
    if (!moved) {
      moved = true
      canvas.setPointerCapture(e.pointerId)
      canvas.classList.add('drag')
    }
    if (row && start) {
      routedScene = undefined
      row.center = [Math.round(start[0] + dx / camera.k), Math.round(start[1] + dy / camera.k)]
      draw()
    } else {
      camera.x = initial.x + dx
      camera.y = initial.y + dy
      transform()
    }
  }
  function finish(ev: PointerEvent) {
    canvas.onpointermove = null
    window.removeEventListener('pointerup', finish)
    window.removeEventListener('pointercancel', finish)
    canvas.classList.remove('drag')
    if (!moved || !row) return live.resume()
    if (ev.type !== 'pointercancel') {
      selected = row.target
      placement = row.id ?? uid('pos')
      const original = row.id ? (items[row.id] as Placement) : null
      items[placement] = original
        ? { ...original, center: convert(row.center, view.level, original.level) }
        : {
            type: 'placement',
            target: selected,
            size: row.size,
            center: row.center,
            level: view.level,
            primary: !graph.primary(selected),
          }
    }
    draft(false)
  }
  window.addEventListener('pointerup', finish)
  window.addEventListener('pointercancel', finish)
})
window.addEventListener('beforeunload', (e) => {
  if (layoutBase || (dialog.open && dialog.querySelector('[data-current]'))) e.preventDefault()
})
// Opening an inspector should not reset a semantic zoom.
let viewport: Point = [canvas.clientWidth, canvas.clientHeight]
new ResizeObserver(() => {
  const w = canvas.clientWidth,
    h = canvas.clientHeight
  if (scene) {
    camera.x += (w - viewport[0]) / 2
    camera.y += (h - viewport[1]) / 2
    transform()
  }
  viewport = [w, h]
}).observe(canvas)
live.start()
