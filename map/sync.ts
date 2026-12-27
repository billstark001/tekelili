import { batch, computed, signal } from '@preact/signals'
import { api, Failure, Rejected, subscribe, validBase, type Base, type Snapshot, type Notice } from './api.ts'

type Edit = 'apply' | 'undo' | 'restore'
type Receipt = Base & { edit: Edit }
const conflicts = ['revision_conflict', 'instance_changed', 'graph_replaced', 'graph_unavailable'] as const
type Hooks = {
  held: () => boolean
  display: (snapshot: Snapshot, after?: string) => void
  saved: (revision: number, current: number) => void
  failed: (error: unknown) => void
}

export function sameGeneration(a: Base, b: Base) {
  return a.instance === b.instance && a.generation === b.generation
}
const same = (a: Base, b: Base) => sameGeneration(a, b) && a.revision === b.revision

// A revision notice never proves who wrote it. Only the response to our own
// write can enable direct undo. A draft pins both revision and instance.
export class LiveMap {
  readonly displayed = signal<Snapshot>()
  private latest = signal<Notice>()
  readonly instance = computed(() => this.displayed.value?.instance ?? this.latest.value?.instance)
  private receipt = signal<Receipt>()
  private connected = signal(false)
  private uncertain = signal(false)
  private conflict = signal<(typeof conflicts)[number]>()
  private readFailed = signal(false)
  private request = 0
  private reading = false
  private writing = signal(false)
  private hooks: Hooks
  constructor(hooks: Hooks) {
    this.hooks = hooks
  }

  readonly issue = computed(() => {
    const data = this.displayed.value,
      next = this.latest.value
    if (this.uncertain.value) return { code: 'uncertain' } as const
    if (!this.connected.value) return { code: 'offline' } as const
    if (!next?.available) return { code: 'graph_unavailable' } as const
    if (this.readFailed.value) return { code: 'readError' } as const
    if (this.writing.value) return { code: 'writing' } as const
    if (data && data.instance !== next.instance) return { code: 'instance_changed' } as const
    if (data && next.generation !== data.generation) return { code: 'graph_replaced' } as const
    if (data && next.revision > data.revision) return { code: 'stale', revision: next.revision } as const
    if (this.conflict.value) return { code: this.conflict.value } as const
    return null
  })

  canCommit(base: Base) {
    const data = this.displayed.value
    return this.issue.value === null && data !== undefined && same(data, base)
  }
  readonly ownEdit = computed(() => {
    const mine = this.receipt.value
    return mine && this.canCommit(mine) ? mine.edit : null
  })

  start(listen = subscribe) {
    return listen((notice) => {
      batch(() => {
        this.connected.value = notice !== null
        if (!notice) return
        this.readFailed.value = false
        this.observe(notice, true)
        this.resume()
      })
    })
  }

  // Only the event stream may announce a new process. A late HTTP response
  // from the old process cannot turn it back into the current one.
  private observe(next: Notice, event = false) {
    const old = this.latest.value
    if (
      !old ||
      (old.instance !== next.instance
        ? event
        : next.generation > old.generation ||
          (next.generation === old.generation && next.revision >= old.revision))
    )
      this.latest.value = next
  }

  resume() {
    const data = this.displayed.value,
      latest = this.latest.value
    if (
      this.reading ||
      this.writing.value ||
      !this.connected.value ||
      !latest?.available ||
      this.uncertain.value ||
      this.readFailed.value ||
      this.hooks.held()
    )
      return
    if (data && (!sameGeneration(data, latest) || data.revision >= latest.revision)) return
    void this.read('auto')
  }

  async reload(discard = false) {
    if (!this.writing.value) await this.read(discard ? 'discard' : 'manual')
  }

  private async read(
    reason: 'auto' | 'manual' | 'discard' | 'saved',
    after?: string,
    retry = true,
  ): Promise<void> {
    const request = ++this.request
    const started = this.latest.value
    this.reading = true
    try {
      const data = await api<Snapshot>('state')
      if (this.request !== request) return
      if (!validBase(data)) throw new Failure('readError')
      const { instance, generation, revision } = data
      this.observe({ instance, generation, revision, available: true })
      const current = this.displayed.value,
        latest = this.latest.value!
      if (!sameGeneration(latest, data)) return
      // A pointer or editor can take ownership while this read is in flight.
      if ((reason === 'auto' || reason === 'manual') && this.hooks.held()) return
      if ((reason === 'auto' || reason === 'saved') && current && !sameGeneration(data, current)) return
      // A notice can overtake a manual or post-commit refresh too. Only a
      // current snapshot may consume a draft or clear an unknown outcome.
      if (latest.revision > revision) {
        if (retry) return this.read(reason, after, false)
        throw new Failure('readError')
      }
      batch(() => {
        this.uncertain.value = false
        this.conflict.value = undefined
        this.readFailed.value = false
        this.displayed.value = data
        this.hooks.display(data, after)
      })
    } catch (err) {
      if (this.request !== request) return
      // A fresh notification received during a failing background read still
      // needs its own refresh. Let resume() service it after releasing the read.
      if (reason === 'auto' && started !== this.latest.value) return
      this.readFailed.value = true
      if (reason === 'discard') throw err
      this.hooks.failed(err)
    } finally {
      if (this.request === request) {
        this.reading = false
        this.resume()
      }
    }
  }

  private async write(base: Base, edit: Edit, body: object): Promise<Receipt> {
    try {
      const { revision } = await api<{ revision: number }>(edit === 'apply' ? 'apply' : 'undo', body, base)
      if (!Number.isSafeInteger(revision) || revision !== base.revision + 1) throw new Failure('uncertain')
      return { instance: base.instance, generation: base.generation, revision, edit }
    } catch (err) {
      if (err instanceof Rejected) {
        // A conflict can precede SSE. Block this preview immediately,
        // but leave input and storage errors retryable.
        this.conflict.value = conflicts.find((code) => code === err.code)
        throw err
      }
      this.uncertain.value = true
      throw new Failure('uncertain')
    }
  }

  async commit(base: Base, edit: Edit, body: object, after?: string) {
    if (!this.canCommit(base)) throw new Failure('revision_conflict')
    // Invalidate in-flight reads before the write can lose its receipt.
    this.request++
    this.reading = false
    this.writing.value = true
    try {
      const receipt = await this.write(base, edit, body)
      this.receipt.value = receipt
      this.observe({ ...receipt, available: true })
      await this.read('saved', after)
      this.hooks.saved(receipt.revision, this.displayed.value!.revision)
    } finally {
      this.writing.value = false
      this.resume()
    }
  }
}
