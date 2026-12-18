// A rejected commit leaves the preview available for an explicit retry.
import assert from 'node:assert/strict'
import { mkdirSync, readFileSync, renameSync, rmdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { cli, root, run } from './driver.ts'

await run(async (page, url) => {
  const file = join(root, 'source.md')
  const graph = join(root, '.tekelili', 'graph.json')
  writeFileSync(file, 'original\n')
  cli(['init'])
  const item = { type: 'abstraction', name: 'Entry', sources: [cli(['anchor', 'source.md'])] }
  cli(['apply'], { baseRevision: 0, author: 'fixture', operations: [{ op: 'create', id: 'entry', item }] })
  const original = readFileSync(graph)
  const submit = page.locator('#dialog [type=submit]')
  const undo = page.locator('[data-action=undo]')
  let attempts = 0
  page.on('request', (request) => {
    if (request.url().endsWith('/api/apply')) attempts++
  })
  await page.goto(url)
  await page.locator('#details [data-action=edit]').click()
  await page.locator('#dialog input[name=first]').fill('Renamed')
  await submit.click()
  await page.locator('#dialog .change').filter({ hasText: 'Renamed' }).waitFor()

  writeFileSync(file, 'changed\n')
  const rejected = page.waitForResponse('**/api/apply')
  await submit.click()
  const response = await rejected
  assert.equal(response.status(), 409)
  assert.equal((await response.json()).code, 'input_changed')
  await page.locator('#dialog .problem').filter({ hasText: '输入已变化' }).waitFor()
  assert.match(await page.locator('#dialog .problem').innerText(), /source\.md/)
  assert.ok(await page.locator('#sync').isHidden())
  assert.ok(await submit.isEnabled())
  assert.ok(await undo.isDisabled())
  assert.equal(await page.locator('#revision').innerText(), 'r1')
  assert.deepEqual(readFileSync(graph), original)
  assert.equal(attempts, 1)

  writeFileSync(file, 'original\n')
  // A failed write lock produces a 500 with a definitive kernel rejection.
  const lock = join(root, '.tekelili', '.graph.json.lock')
  renameSync(lock, lock + '.saved')
  mkdirSync(lock)
  const failed = page.waitForResponse('**/api/apply')
  await submit.click()
  const storage = await failed
  assert.equal(storage.status(), 500)
  assert.equal((await storage.json()).rejected, true)
  await page.locator('#dialog .problem').filter({ hasText: '存储错误' }).waitFor()
  assert.ok(await submit.isEnabled())
  assert.ok(await page.locator('#sync').isHidden())
  assert.deepEqual(readFileSync(graph), original)
  assert.equal(attempts, 2)
  rmdirSync(lock)
  renameSync(lock + '.saved', lock)

  await submit.click()
  await page.locator('#revision').getByText('r2', { exact: true }).waitFor()
  assert.equal(cli(['find']).items.entry.name, 'Renamed')
  assert.ok(await undo.isEnabled())
  assert.equal(attempts, 3)
})
