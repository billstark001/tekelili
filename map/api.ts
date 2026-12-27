import type { Item, Items, Point, Source } from './layout.js'

export type Base = { instance: string; generation: number; revision: number }
export type Notice = Base & { available: boolean }
export type Check = {
  id: string
  sourceIndex: number
  at: string
  status: 'matched' | 'excerpt' | 'mismatch'
  problemCode?: string
  warningCode?: string
  reasonCode?: string
  candidateAt?: string
  candidate?: Source
}
type Change = { id: string; before: Item | null; after: Item | null }
export type History = {
  revision: number
  previous: number | null
  reverts?: number
  author?: string
  changes: Change[]
  unchangedReferences: string[]
}
export type HistoryRange = {
  revision: number
  since: number
  complete: boolean
  historyLimit: number
  entries: History[]
}
export type Snapshot = Base & {
  workspace: string
  version: string
  commit: string
  items: Items
  checks: Check[]
  history: History
  historyLimit: number
}
export type Operation = { op: 'create' | 'update'; id: string; item: Item } | { op: 'delete'; id: string }
export type Preview = { revision: number; preview: History }
export type Excerpt = {
  at: string
  first: number
  start: number
  end: number
  columns?: Point
  lines: string[]
  truncated: boolean
  excerptOnly?: boolean
}

export class Failure extends Error {
  readonly code: string
  readonly params: Record<string, string | number>
  constructor(code: string, detail = '', params = {}) {
    super(detail)
    this.code = code
    this.params = params
  }
}

export class Rejected extends Failure {}

export async function api<T>(
  action: string,
  body: object = {},
  base?: Pick<Base, 'instance'> & Partial<Base>,
): Promise<T> {
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (base) headers.set('X-Tkll-Instance', base.instance)
  if (base?.generation !== undefined) headers.set('X-Tkll-Generation', String(base.generation))
  const response = await fetch('/api/' + action, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(30_000),
  })
  const data = await response.json()
  if (!response.ok) {
    const Err = data.rejected === true ? Rejected : Failure
    throw new Err(data.code, data.error, data.params)
  }
  return data
}

export function validBase(base: Base) {
  return (
    typeof base?.instance === 'string' &&
    base.instance.length > 0 &&
    Number.isSafeInteger(base.generation) &&
    base.generation >= 0 &&
    Number.isSafeInteger(base.revision) &&
    base.revision >= 0
  )
}

export function subscribe(receive: (notice: Notice | null) => void) {
  let active: EventSource | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let retry = 500
  function connect() {
    const events = new EventSource('/api/events')
    active = events
    function disconnected() {
      if (active !== events) return
      // EventSource handles interruptions itself, but some HTTP failures
      // (including 503) close it permanently. Never run two subscriptions.
      if (events.readyState === EventSource.CLOSED) {
        active = undefined
        timer = setTimeout(connect, retry)
        retry = Math.min(10_000, retry * 2)
      }
      receive(null)
    }
    events.onerror = disconnected
    events.addEventListener('revision', (event) => {
      if (active !== events) return
      let notice: Notice
      try {
        notice = JSON.parse(event.data)
        if (!validBase(notice) || typeof notice.available !== 'boolean') throw new Failure('readError')
      } catch {
        events.close()
        disconnected()
        return
      }
      retry = 500
      receive(notice)
    })
  }
  connect()
  return () => {
    clearTimeout(timer)
    active?.close()
    active = undefined
  }
}
