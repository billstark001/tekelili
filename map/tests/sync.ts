// Real CLI writers and two independent tabs share one tkll serve process.
import assert from 'node:assert/strict'
import { readFileSync, renameSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from 'playwright'
import { cardSize, type Items, type Placement } from '../layout.ts'
import { root, run, cli } from './driver.ts'

const action = (page: Page, name: string) => page.locator(`[data-action="${name}"]`)
const confirm = (page: Page) => page.locator('#dialog [type=submit]')
const revision = (page: Page, n: number) =>
  page
    .locator('#revision')
    .getByText('r' + n, { exact: true })
    .waitFor()
const place = (target: string, x: number, level = 0): Placement => ({
  type: 'placement',
  target,
  level,
  primary: true,
  center: [x, 0],
  size: cardSize,
})
const read = (): { revision: number; items: Items } => cli(['find', '--full-digests'])
const graph = join(root, '.tekelili', 'graph.json')

function write(baseRevision: number, description: string) {
  const original = read()
  assert.equal(original.revision, baseRevision)
  const item = { ...original.items.worker, description }
  cli(['apply'], {
    baseRevision,
    author: 'CLI Agent',
    operations: [{ op: 'update', id: 'worker', item }],
  })
}

async function preview(page: Page, name: string) {
  await action(page, 'edit').click()
  await page.getByLabel('名称').fill(name)
  await confirm(page).click()
  await page.getByRole('button', { name: '确认保存' }).waitFor()
}

await run(async (page, url) => {
  cli(['init'])
  const items: Items = {
    router: { type: 'abstraction', name: '入口', description: '' },
    worker: { type: 'abstraction', name: '处理器', description: '' },
    leaf: { type: 'abstraction', name: '内部', description: '' },
    calls: { type: 'relation', from: 'router', to: 'worker', predicate: '调用', description: '' },
    root: place('router', 0),
    right: place('worker', 300),
    child: place('leaf', 0, 1),
  }
  cli(['apply'], {
    baseRevision: 0,
    author: 'setup',
    operations: Object.entries(items).map(([id, item]) => ({ op: 'create', id, item })),
  })
  const peer = await page.context().browser()!.newPage({ locale: 'zh-CN', viewport: page.viewportSize() })
  const errors: string[] = []
  peer.on('pageerror', (error) => errors.push(error.message))
  peer.setDefaultTimeout(5000)
  const both = (n: number) => Promise.all([revision(page, n), revision(peer, n)])
  await Promise.all([page.goto(url), peer.goto(url)])
  await both(1)
  const warning = page.locator('#sync')
  const undo = action(page, 'undo')
  const editor = page.getByLabel('名称')
  const search = page.getByRole('searchbox')
  const details = page.locator('#details')
  const name = details.locator('h1')
  assert.match(await page.locator('#build').innerText(), /^v\d+\.\d+\.\d+ · .+/)
  assert.ok(await undo.isDisabled())

  // Preserve the active slice and camera while changing the selected item.
  await action(page, 'path').click()
  await page.locator('#results [data-id=worker]').click()
  await page.locator('#level').selectOption('1')
  await search.fill('worker')
  await action(page, 'plus').click()
  const camera = () => page.locator('#world').evaluate((el) => el.style.transform)
  const was = await camera()
  const original = readFileSync(graph)
  write(1, '来自 CLI')
  await both(2)
  assert.equal(await camera(), was)
  assert.equal(await page.locator('#level').inputValue(), '1')
  assert.equal(await search.inputValue(), 'worker')
  assert.match(await page.locator('#trail').innerText(), /1 条关系/)
  assert.equal(await name.innerText(), '处理器')
  assert.match(await details.innerText(), /来自 CLI/)

  // Overlapping text edits. The other tab's receipt never belongs to this one.
  await action(page, 'edit').click()
  await editor.fill('本地草稿')
  await peer.locator('#results [data-id=worker]').click()
  await preview(peer, '另一页保存')
  await confirm(peer).click()
  await revision(peer, 3)
  await page.locator('#dialog .sync-notice').filter({ hasText: '更新至 r3' }).waitFor()
  assert.equal(await editor.inputValue(), '本地草稿')
  assert.match(await page.locator('#dialog small').first().innerText(), /r2 · worker/)
  assert.ok(await confirm(page).isDisabled())
  await page.keyboard.press('Escape')
  await revision(page, 3)
  assert.equal(await name.innerText(), '另一页保存')
  assert.ok(await undo.isDisabled())
  await action(peer, 'undo').click()
  await confirm(peer).click()
  await both(4)
  assert.equal(await name.innerText(), '处理器')
  await peer.getByRole('button', { name: '恢复上次撤销的内容' }).click()
  await confirm(peer).click()
  await both(5)
  assert.equal(await name.innerText(), '另一页保存')
  assert.ok(await undo.isDisabled())

  // An in-progress pointer gesture pins its original snapshot. Dropping the
  // resulting layout draft does not roll back the CLI writer's update.
  await search.clear()
  await action(page, 'clearPath').click()
  await action(page, 'map').click()
  const card = page.locator('#nodes .node[data-id=router]')
  const box = (await card.boundingBox())!
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 30, y + 40, { steps: 5 })
  write(5, '拖动期间更新')
  await warning.filter({ hasText: '更新至 r6' }).waitFor()
  await revision(page, 5)
  await page.mouse.up()
  assert.match(await page.locator('#save-label').innerText(), /布局 · 1/)
  assert.ok(await action(page, 'save').isDisabled())
  await page.getByRole('button', { name: '撤销布局草稿' }).click()
  await confirm(page).click()
  await both(6)
  assert.deepEqual(read().items.root, items.root)
  assert.equal(read().revision, 6)
  await action(page, 'history').click()
  const dialog = page.locator('#dialog')
  assert.match(await dialog.innerText(), /CLI Agent · r6/)
  assert.match(await dialog.innerText(), /拖动期间更新/)
  await page.getByRole('button', { name: '撤销此修订' }).click()
  await both(7)
  assert.ok(await action(peer, 'undo').isDisabled())

  // Delay delivery of a *successful* receipt until a different writer has
  // published the next revision. Only the first revision is ours.
  const apply = '**/api/apply'
  await page.route(
    apply,
    async (route) => {
      const response = await route.fetch()
      assert.equal(response.status(), 200)
      write(8, '紧接着的写入')
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  await preview(page, '入口已保存')
  await confirm(page).click()
  await both(9)
  assert.match(await page.locator('#message').innerText(), /保存为 r8.*当前地图 r9/)
  assert.ok(await undo.isDisabled())

  // Simulate a broken HTTP connection *after* the kernel persisted a batch.
  let attempts = 0
  await page.route(apply, async (route) => {
    attempts++
    const response = await route.fetch()
    assert.equal(response.status(), 200)
    await route.abort('failed')
  })
  await preview(page, '丢失回执')
  await confirm(page).click()
  await revision(peer, 10)
  await dialog.locator('.problem').filter({ hasText: '写入结果未知' }).waitFor()
  assert.ok(await confirm(page).isDisabled())
  await page.keyboard.press('Enter')
  await page.keyboard.press('Escape')
  await revision(page, 9)
  await action(page, 'reload').click()
  await revision(page, 10)
  assert.equal(attempts, 1)
  assert.ok(await undo.isDisabled())
  assert.equal(await name.innerText(), '丢失回执')
  await page.unroute(apply)

  // Deliver just the first real SSE event, then cut the stream. Browser
  // offline emulation does not sever an already-open loopback connection.
  await page.route(
    '**/api/events',
    async (route) => {
      const response = await fetch(route.request().url())
      const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
      let body = ''
      while (!body.includes('\n\n')) {
        const { value, done } = await reader.read()
        assert.ok(!done)
        body += value
      }
      await reader.cancel()
      await route.fulfill({ contentType: 'text/event-stream', body })
    },
    { times: 1 },
  )
  await page.reload()
  await revision(page, 10)
  await warning.filter({ hasText: '重连' }).waitFor()
  write(10, '断线期间第一次写入')
  write(11, '断线期间第二次写入')
  await revision(page, 10)
  await both(12)
  await warning.waitFor({ state: 'hidden' })

  // Replacing the graph without a monotonic revision is not an ordinary edit.
  const before = readFileSync(graph)
  const replacement = JSON.parse(before.toString())
  replacement.current.items.router.name = '同修订的另一张图'
  writeFileSync(graph + '.new', JSON.stringify(replacement))
  renameSync(graph + '.new', graph)
  await warning.filter({ hasText: '替换' }).waitFor()
  assert.equal(await name.innerText(), '丢失回执')
  await action(page, 'reload').click()
  await warning.waitFor({ state: 'hidden' })
  assert.equal(await name.innerText(), '同修订的另一张图')
  writeFileSync(graph, 'broken')
  await warning.filter({ hasText: '图不可用' }).waitFor()
  writeFileSync(graph, before)
  await warning.filter({ hasText: '替换' }).waitFor()
  await action(page, 'reload').click()
  await warning.waitFor({ state: 'hidden' })
  assert.equal(await name.innerText(), '丢失回执')

  writeFileSync(graph + '.new', original)
  renameSync(graph + '.new', graph)
  await warning.filter({ hasText: '回退' }).waitFor()
  await revision(page, 12)
  await action(page, 'reload').click()
  await revision(page, 1)
  assert.equal(await name.innerText(), '入口')

  // Start an edit after requesting a state read but before it returns.
  const held = page.waitForRequest('**/api/state')
  const release = Promise.withResolvers<void>()
  await page.route(
    '**/api/state',
    async (route) => {
      const response = await route.fetch()
      await release.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  write(1, '已返回但被延迟的请求')
  await held
  await action(page, 'edit').click()
  await editor.fill('保留本地表单')
  const delivered = page.waitForResponse('**/api/state')
  release.resolve()
  await delivered
  assert.equal(await editor.inputValue(), '保留本地表单')
  assert.ok(await confirm(page).isDisabled())
  await revision(page, 1)
  await page.keyboard.press('Escape')
  await revision(page, 2)

  // A non-SSE response puts Chrome's EventSource in CLOSED, unlike
  // a broken stream. The subscription must recover without a page reload.
  let interrupted = 0
  await page.route(
    '**/api/events',
    async (route) => {
      if (++interrupted === 1) await route.fulfill({ status: 503, body: 'not ready' })
      else await route.fulfill({ contentType: 'text/event-stream', body: 'event: revision\ndata: {}\n\n' })
    },
    { times: 2 },
  )
  await page.reload()
  await revision(page, 2)
  assert.equal(interrupted, 2)
  await warning.waitFor({ state: 'hidden' })
  write(2, '重新订阅后更新')
  await revision(page, 3)
  await revision(peer, 12) // The other tab has not accepted the replacement.

  // Retain several edits. A reviewed reversal can only target the exact
  // snapshot used for its preview, even when the new edit was unrelated.
  await action(peer, 'reload').click()
  await both(3)
  cli(['apply', '--history-limit', '8'], {
    baseRevision: 3,
    author: 'Design agent',
    operations: [{ op: 'create', id: 'idea', item: { type: 'abstraction', name: '设计方案' } }],
  })
  write(4, '保留后续修改')
  await both(5)
  const previewUndo = async (target: number) => {
    await action(page, 'history').click()
    await action(page, 'earlier').click()
    await dialog.locator('select').selectOption(String(target))
    await dialog.getByRole('button', { name: '预览撤销' }).click()
  }
  const accept = dialog.getByRole('button', { name: '确认撤销' })
  await previewUndo(4)
  await accept.waitFor()
  assert.match(await dialog.innerText(), /Design agent · r4/)
  assert.match(await dialog.locator('.change').innerText(), /移除 · idea/)
  assert.equal(read().revision, 5)
  write(5, '预览之后又有写入')
  await dialog.locator('.sync-notice').filter({ hasText: '更新至 r6' }).waitFor()
  assert.ok(await accept.isDisabled())
  await dialog.locator('form').dispatchEvent('submit')
  await page.keyboard.press('Escape')
  await both(6)
  assert.ok(read().items.idea)

  // The same-ID edit is blocked. Re-review the independent edit before
  // reversing it. Only the writing tab gets the direct redo shortcut.
  await previewUndo(5)
  await dialog.locator('.problem').filter({ hasText: 'worker · r6' }).waitFor()
  await page.keyboard.press('Escape')
  await previewUndo(4)
  await accept.click()
  await both(7)
  const after = read().items
  assert.equal(after.idea, undefined)
  assert.equal(after.worker.type, 'abstraction')
  assert.equal(after.worker.description, '预览之后又有写入')
  assert.equal(cli(['history']).reverts, 4)
  assert.ok(await action(peer, 'undo').isDisabled())
  await page.getByRole('button', { name: '恢复上次撤销的内容' }).click()
  await confirm(page).click()
  await both(8)
  assert.ok(read().items.idea)
  assert.equal(cli(['history']).reverts, 7)

  await peer.close()
  assert.deepEqual(errors, [])
  console.log('同步通过 · 双页面、CLI、视野、草稿、撤销与恢复、回执竞态和丢失、重连与图替换、选择性撤销')
})
