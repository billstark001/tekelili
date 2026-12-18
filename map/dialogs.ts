import { icon } from './icons.js'
import type { Item, Items, Point, Source } from './layout.js'
import type { Base, LiveMap } from './sync.js'

export type Check = {
  id: string
  sourceIndex: number
  source: Source
  at: string
  matches: boolean
  warning?: string
  problem?: string
  reason?: string
  candidateAt?: string
}
type Change = { id: string; before: Item | null; after: Item | null }
type History = { previous: number | null; author?: string; changes?: Change[] }
export type Snapshot = {
  workspace: string
  version: string
  commit: string
  generation: number
  revision: number
  items: Items
  checks: Check[]
  history: History
}
export type Operation = { op: 'create' | 'update'; id: string; item: Item } | { op: 'delete'; id: string }
type Preview = { revision: number; preview: History }
type Excerpt = {
  at: string
  first: number
  start: number
  end: number
  columns?: Point
  lines: string[]
  truncated: boolean
  excerptOnly?: boolean
}

export const esc = (s: string) =>
  s
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
export const dialog = document.querySelector<HTMLDialogElement>('#dialog')!
export class Rejected extends Error {}
export async function api<T>(action: string, body: object = {}, generation?: number): Promise<T> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (generation !== undefined) headers.set('X-Tkll-Generation', String(generation))
  const response = await fetch('/api/' + action, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(30_000),
  })
  const data = await response.json()
  if (response.status >= 400 && response.status < 500) throw new Rejected(data.error)
  if (!response.ok) throw Error(data.error || response.statusText)
  return data
}

let timer: number
export function message(text: string) {
  const el = document.querySelector<HTMLElement>('#message')!
  el.textContent = text
  el.hidden = false
  clearTimeout(timer)
  timer = window.setTimeout(() => {
    el.hidden = true
  }, 4300)
}

let notice = ''
export function syncNotice(text: string) {
  notice = text
  const alert = dialog.querySelector<HTMLElement>('.sync-notice')
  if (!alert) return
  const submit = dialog.querySelector<HTMLButtonElement>('[type=submit]')
  alert.hidden = !text
  alert.textContent = text
  if (submit && alert.hasAttribute('data-current')) {
    submit.disabled = !!text
    if (text.startsWith('工作区已更新')) alert.textContent += '。请复制需要保留的内容，关闭后核对新修订。'
  }
}

dialog.oncancel = (event) => {
  if (dialog.querySelector('form')?.inert) event.preventDefault()
}

export function modal(
  title: string,
  body: string,
  action?: string,
  onSubmit?: (data: FormData) => void | Promise<void>,
  needsCurrent = false,
) {
  dialog.className = ''
  dialog.innerHTML = `<form>
    <div class="row"><h2>${esc(title)}</h2><button type="button" class="plain cancel" aria-label="关闭">${icon('close')}</button></div>
    ${body}<p class="sync-notice" role="status" ${needsCurrent ? 'data-current' : ''} hidden></p>
    <div class="problem" role="alert"></div>
    ${
      action
        ? `<div class="actions"><button type="button" class="cancel">取消</button>
    <button class="primary" type="submit">${esc(action)}</button></div>`
        : ''
    }</form>`
  for (const close of dialog.querySelectorAll('.cancel'))
    close.addEventListener('click', () => dialog.close())
  const form = dialog.querySelector('form')!
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (!onSubmit) return
    const button = form.querySelector<HTMLButtonElement>('[type=submit]')!
    if (button.disabled || form.inert) return
    form.inert = true
    try {
      await onSubmit(new FormData(form))
      if (form.isConnected) dialog.close()
    } catch (err) {
      form.querySelector('.problem')!.textContent = String(err)
    } finally {
      form.inert = false
    }
  }
  syncNotice(notice)
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
  dialog.querySelector<HTMLElement>('input, textarea')?.focus()
  return form
}

function describe(item: Item | null) {
  if (!item) return '无'
  switch (item.type) {
    case 'placement':
      return `${item.target} · 第 ${item.level} 层 · (${item.center.join(', ')}) · ${item.size.join('×')}${item.primary ? ' · 主位置' : ''}`
    case 'abstraction':
      return item.name + '\n' + item.description
    case 'annotation':
      return item.origin + (item.rule ? ' · 规则 ' + item.rule : ' · 人工维护') + '\n' + item.content
    case 'relation':
      return `${item.from} → ${item.to} · ${item.predicate}\n${item.description}`
  }
}
function changes(history: History, undo = false) {
  return (
    '<div class="scroll">' +
    (history.changes ?? [])
      .map((change) => {
        const before = undo ? change.after : change.before
        const after = undo ? change.before : change.after
        const sources = JSON.stringify(before?.sources) !== JSON.stringify(after?.sources)
        const show = (item: Item | null) =>
          esc(describe(item) + (sources && item?.sources ? '\n' + JSON.stringify(item.sources) : ''))
        return `<div class="change"><b>${!before ? '新增' : !after ? '移除' : '修改'} · ${esc(change.id)}</b><small>${show(before)}</small>↓\n${show(after)}</div>`
      })
      .join('') +
    '</div>'
  )
}

export async function preview(live: LiveMap, base: Base, operations: Operation[], after?: string) {
  const form = dialog.open ? dialog.querySelector('form')! : modal('预览布局', '<p>正在核对…</p>')
  const batch = { baseRevision: base.revision, author: 'Tekelili · 地图', operations }
  let result: Preview
  try {
    result = await api<Preview>('preview', batch, base.generation)
  } catch (err) {
    if (form.isConnected && dialog.open) throw err
    return
  }
  if (!form.isConnected || !dialog.open) return
  if (live.warning) throw Error('预览失效，请重新核对。')
  modal(
    '确认更改',
    `<p>修订 r${base.revision} · 本次只写入以下 ${operations.length} 个对象</p>${changes(result.preview)}`,
    '确认保存',
    () => live.commit(base, 'apply', batch, after),
    true,
  )
}

export function history(live: LiveMap, snapshot: Snapshot, inspect: boolean) {
  const { revision, history } = snapshot
  const restore = live.ownEdit === 'undo'
  const label = restore ? '恢复' : '撤销'
  modal(
    inspect ? '最近一次修改' : label + (restore ? '上次撤销的内容' : '我的提交'),
    `<p>${esc(history.author || '')} · r${revision} · ${label}将恢复 r${history.previous} 的内容。工作区文件保持不变。</p>
    <p>${inspect ? '本次修改' : label + '后的变化'}</p>${changes(history, !inspect)}`,
    inspect ? label + '此修订' : '确认' + label,
    () => live.commit(snapshot, restore ? 'restore' : 'undo', { baseRevision: revision }),
    true,
  )
}

export function status(check: Check) {
  const weak = check.source.start && !check.source.context_sha256
  const state = !check.matches ? '失配' : check.warning ? '仅选区匹配' : '匹配'
  return `<span class="status ${!check.matches ? 'danger' : check.warning ? 'warn' : ''}">${icon(state === '匹配' ? 'check' : 'warning', 13)}${state}${weak ? '<span class="muted"> · 无定位上下文</span>' : ''}</span>`
}

export async function source(snapshot: Snapshot, check: Check) {
  const title = check.at
  const info = check.problem || check.warning
  if (!check.matches) {
    const candidate = check.candidateAt
      ? '同文件候选 ' + check.candidateAt + '，请核对原文归属后在 CLI 中修复。'
      : check.reason
    modal(
      title,
      `<p>无法确认登记时的原文。保留原引用，未用当前内容替代。</p>
      <p class="warn">${esc(info || '原文失配')}</p><p>${esc(candidate || '')}</p>
      <p><code>SHA-256 ${esc(check.source.sha256)}</code></p>`,
    )
    return
  }
  const form = modal(title, '<p>正在核对原文…</p>')
  try {
    const text = await api<Excerpt>(
      'source',
      {
        id: check.id,
        index: check.sourceIndex,
        revision: snapshot.revision,
      },
      snapshot.generation,
    )
    if (!dialog.open || !form.isConnected) return
    const html = text.lines
      .map((line, i) => {
        const n = i + text.first
        const active = n >= text.start && n <= text.end
        let content = esc(line)
        if (active && text.columns) {
          const [start, end] = text.columns
          const cut = (a: number, b?: number) => esc(Array.from(line).slice(a, b).join(''))
          content = cut(0, start - 1) + '<mark>' + cut(start - 1, end) + '</mark>' + cut(end)
        }
        return `<div class="${active ? 'range' : ''}"><span>${n}</span>${content}</div>`
      })
      .join('')
    modal(
      text.at,
      `<p>${text.excerptOnly ? '仅选区匹配，无法确认整份历史文件' : '已核对文件版本'} · r${snapshot.revision} · ${esc(check.id)}</p><pre>${html}</pre>
      ${text.truncated ? '<p>原文过长，仅显示片段开头。</p>' : ''}
      ${check.source.start && !check.source.context_sha256 ? '<p>这处引用没有可用于重定位的上下文。原文移动后，请重新选择范围。</p>' : ''}`,
    )
    dialog.className = 'wide'
  } catch (err) {
    if (dialog.open && form.isConnected) modal(title, `<p>暂时无法打开原文。${esc(String(err))}</p>`)
  }
}
