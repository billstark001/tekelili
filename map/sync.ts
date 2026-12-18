import { api, message, Rejected, type Snapshot } from './dialogs.js'

export type Base = Pick<Snapshot, 'revision' | 'generation'>
type Notice = Base & { available: boolean }
type Edit = 'apply' | 'undo' | 'restore'
type Receipt = Base & { edit: Edit }

type MapView = {
  held: () => boolean
  display: (snapshot: Snapshot, after?: string) => void
  status: () => void
}

// SSE only announces the latest revision. Never infer who wrote it from
// an event, a snapshot read after the write, or the author string.
export class LiveMap {
  private view: MapView
  private displayed?: Base
  private latest?: Notice
  private receipt?: Receipt
  private connected = false
  private uncertain = false
  private readFailed = false
  private request = 0
  private reading = false
  private writing = false

  constructor(view: MapView) {
    this.view = view
  }

  start() {
    const events = new EventSource('/api/events')
    events.onerror = () => {
      this.connected = false
      this.view.status()
    }
    events.addEventListener('revision', (event) => {
      this.connected = true
      this.readFailed = false
      this.observe(JSON.parse(event.data))
      this.resume()
    })
  }

  // HTTP reads and SSE deliveries can overtake one another.
  private observe(next: Notice) {
    const old = this.latest
    if (
      !old ||
      next.generation > old.generation ||
      (next.generation === old.generation && next.revision >= old.revision)
    )
      this.latest = next
  }

  get warning() {
    if (this.uncertain) return '写入结果未知，请重新读取并核对最近一次修改'
    if (!this.connected) return '同步中断，正在重连…'
    if (!this.latest?.available) return '图不可用，请检查工作区或运行 tkll init'
    if (this.readFailed) return '无法同步，请重新读取工作区'
    if (this.writing) return '正在等待写入回执…'
    if (!this.displayed) return ''
    if (this.displayed.generation !== this.latest.generation) return '工作图已替换或回退，请重新读取并核对'
    return this.displayed.revision < this.latest.revision ? '工作区已更新至 r' + this.latest.revision : ''
  }

  get ownEdit() {
    const { displayed, receipt } = this
    return !this.warning &&
      receipt &&
      receipt.generation === displayed?.generation &&
      receipt.revision === displayed.revision
      ? receipt.edit
      : null
  }

  resume() {
    this.view.status()
    if (
      this.reading ||
      this.writing ||
      !this.connected ||
      !this.latest?.available ||
      this.uncertain ||
      this.readFailed ||
      this.view.held()
    )
      return
    if (
      this.displayed &&
      (this.displayed.generation !== this.latest.generation ||
        this.displayed.revision >= this.latest.revision)
    )
      return
    void this.read('auto')
  }

  async reload(discard = false) {
    await this.read(discard ? 'discard' : 'manual')
  }

  private async read(reason: 'auto' | 'manual' | 'discard' | 'saved', after?: string) {
    const request = ++this.request
    this.reading = true
    try {
      const data = await api<Snapshot>('state')
      if (this.request !== request) return
      this.observe({ revision: data.revision, generation: data.generation, available: true })
      // A pointer or editor may have taken ownership while the read was in flight.
      if ((reason === 'auto' || reason === 'manual') && this.view.held()) return
      if (
        (reason === 'auto' || reason === 'saved') &&
        this.displayed &&
        data.generation !== this.displayed.generation
      )
        return
      if (
        reason === 'auto' &&
        this.latest &&
        (this.latest.generation !== data.generation || this.latest.revision > data.revision)
      )
        return
      this.uncertain = false
      this.readFailed = false
      this.displayed = data
      this.view.display(data, after)
    } catch (err) {
      if (this.request !== request) return
      this.readFailed = true
      if (reason === 'discard') throw err
      message(String(err))
    } finally {
      if (this.request === request) {
        this.reading = false
        this.resume()
      }
    }
  }

  async commit(base: Base, edit: Edit, body: object, after?: string) {
    if (
      this.warning ||
      base.revision !== this.displayed?.revision ||
      base.generation !== this.displayed.generation
    )
      throw Error('请核对最新修订')
    // A read started before publication cannot reconcile a lost receipt.
    this.request++
    this.reading = false
    this.writing = true
    this.view.status()
    try {
      const result = await api<{ revision: number }>(
        edit === 'apply' ? 'apply' : 'undo',
        body,
        base.generation,
      )
      if (!Number.isSafeInteger(result.revision) || result.revision !== base.revision + 1)
        throw Error('无效回执')
      this.receipt = { revision: result.revision, generation: base.generation, edit }
      this.observe({ ...this.receipt, available: true })
      await this.read('saved', after)
      const current = this.displayed?.revision
      message('已保存为 r' + result.revision + (current > result.revision ? '，当前地图 r' + current : ''))
    } catch (err) {
      // Network failures (including a lost HTTP response) give no evidence
      // about publication. Only an explicit rejection allows another attempt.
      if (!(err instanceof Rejected)) {
        this.uncertain = true
        throw Error(this.warning)
      }
      throw err
    } finally {
      this.writing = false
      this.resume()
    }
  }
}
