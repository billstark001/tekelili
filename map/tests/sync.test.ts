import assert from 'node:assert/strict'
import { test, type TestContext } from 'node:test'
import { setImmediate as settle } from 'node:timers/promises'
import { Rejected, type Notice } from '../api.ts'
import { LiveMap } from '../sync.ts'

// Control the order of state responses, receipts and notices independently.
const at = (revision: number, instance = 'server') => ({ revision, instance, generation: 0 })
async function start(t: TestContext) {
  const requests: string[] = []
  const responses: (Promise<Response> | Response)[] = [Response.json(at(1))]
  t.mock.method(globalThis, 'fetch', async (path: string) => {
    requests.push(path)
    const response = responses.shift()
    assert.ok(response, 'unexpected request to ' + path)
    return response
  })
  const shown: number[] = []
  const receipts: number[][] = []
  const failures: unknown[] = []
  const live = new LiveMap({
    held: () => false,
    display: (data) => shown.push(data.revision),
    saved: (revision, current) => receipts.push([revision, current]),
    failed: (error) => failures.push(error),
  })
  let send!: (notice: Notice) => void
  live.start((receive) => {
    send = receive
    return () => {}
  })
  const notify = (revision: number, instance?: string) => send({ ...at(revision, instance), available: true })
  notify(1)
  await settle()
  assert.ok(live.canCommit(at(1)))
  return { live, notify, requests, responses, shown, receipts, failures }
}

test('手动读取落后于通知时不显示过时快照，不能提前解除写入结果未知', async (t) => {
  const { live, notify, responses, requests, shown } = await start(t)
  responses.push(Response.json({ revision: 99 }))
  await assert.rejects(live.commit(at(1), 'undo', {}), { code: 'uncertain' })
  const latest = Promise.withResolvers<Response>()
  responses.push(Response.json(at(2)), latest.promise)
  const reload = live.reload()
  notify(3)
  await settle()
  assert.deepEqual(shown, [1])
  assert.equal(live.issue.value?.code, 'uncertain')
  latest.resolve(Response.json(at(3)))
  await reload
  assert.deepEqual(shown, [1, 3])
  assert.equal(live.issue.value, null)
  assert.equal(live.ownEdit.value, null)
  assert.deepEqual(requests, ['/api/state', '/api/undo', '/api/state', '/api/state'])
})

test('写后刷新被其他编辑超越，只重读快照，不重发写入或借用他人的撤销资格', async (t) => {
  const { live, notify, responses, requests, shown, receipts } = await start(t)
  const delayed = Promise.withResolvers<Response>()
  responses.push(Response.json({ revision: 2 }), delayed.promise, Response.json(at(3)))
  const commit = live.commit(at(1), 'apply', {})
  await settle()
  notify(3)
  delayed.resolve(Response.json(at(2)))
  await commit
  assert.deepEqual(receipts, [[2, 3]])
  assert.deepEqual(shown, [1, 3])
  assert.equal(live.ownEdit.value, null)
  assert.deepEqual(requests, ['/api/state', '/api/apply', '/api/state', '/api/state'])
})

test('后台请求失败期间的新通知仍会触发刷新', async (t) => {
  const { live, notify, responses, failures, shown } = await start(t)
  const delayed = Promise.withResolvers<Response>()
  responses.push(delayed.promise, Response.json(at(3)))
  notify(2)
  notify(3)
  delayed.reject(new Error('read aborted'))
  await settle()
  assert.deepEqual(shown, [1, 3])
  assert.deepEqual(failures, [])
  assert.ok(live.canCommit(at(3)))
})

test('修订冲突回执先于通知时，旧预览不可重试', async (t) => {
  const { live, notify, responses, requests } = await start(t)
  responses.push(Response.json({ rejected: true, code: 'revision_conflict' }, { status: 409 }))
  await assert.rejects(live.commit(at(1), 'apply', {}), Rejected)
  assert.equal(live.canCommit(at(1)), false)
  await assert.rejects(live.commit(at(1), 'apply', {}), { code: 'revision_conflict' })
  assert.deepEqual(requests, ['/api/state', '/api/apply'])
  responses.push(Response.json(at(2)))
  notify(2)
  await settle()
  assert.ok(live.canCommit(at(2)))
})

test('回执已到，刷新失败时保留写入结果，重读完成后才允许撤销', async (t) => {
  const { live, responses, requests, receipts, failures } = await start(t)
  responses.push(Response.json({ revision: 2 }), Response.json({}, { status: 500 }))
  await live.commit(at(1), 'apply', {})
  assert.equal(live.issue.value?.code, 'readError')
  assert.deepEqual(receipts, [[2, 1]])
  assert.equal(failures.length, 1)
  assert.equal(live.ownEdit.value, null)
  responses.push(Response.json(at(2)))
  await live.reload()
  assert.equal(live.ownEdit.value, 'apply')
  assert.deepEqual(requests, ['/api/state', '/api/apply', '/api/state', '/api/state'])
})

test('服务重启后，同修订的新实例不继承旧请求的回执', async (t) => {
  const { live, notify, responses, shown } = await start(t)
  const pending = Promise.withResolvers<Response>()
  responses.push(pending.promise, Response.json(at(2, 'replacement')))
  const commit = live.commit(at(1), 'apply', {})
  notify(2, 'replacement')
  pending.resolve(Response.json({ revision: 2 }))
  await commit
  assert.deepEqual(shown, [1])
  assert.equal(live.issue.value?.code, 'instance_changed')
  responses.push(Response.json(at(2, 'replacement')))
  await live.reload()
  assert.ok(live.canCommit(at(2, 'replacement')))
  assert.equal(live.ownEdit.value, null)
})
