// Run on a private copy of the bootstrap graph after pnpm --dir map build.
import assert from 'node:assert/strict'
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { cli, root, repo, run } from './driver.ts'

await run(async (page, url) => {
  const graph = join(root, '.tekelili/graph.json')
  mkdirSync(join(root, '.tekelili'))
  copyFileSync(join(repo, 'map/tekelili.json'), graph)
  const before = readFileSync(graph)
  const card = (id: string) => page.locator(`#nodes .node[data-id="${id}"]`)
  const level = (n: number) =>
    page.locator(`#level option[value="${n}"]:checked`).waitFor({ state: 'attached' })

  await page.goto(url)
  await level(0)
  const search = page.getByRole('searchbox')
  await search.fill('撤销')
  assert.equal(await page.locator('#nodes .matched').count(), 4)
  assert.equal(await page.locator('#edges .matched[data-id="map-cli"]').count(), 1)
  await card('kernel').locator('.drill').click()
  await level(1)
  assert.equal(await page.locator('#nodes .matched[data-id="write"]').count(), 1)
  await card('write').locator('.drill').click()
  await level(2)
  assert.equal(await page.locator('#nodes .matched[data-id="publish"]').count(), 1)
  await page.getByRole('button', { name: '全图', exact: true }).click()
  await level(0)
  await search.fill('原子发布')
  assert.equal(await page.locator('#nodes .matched').count(), 1)
  for (const [n, id] of ['kernel', 'write', 'publish'].entries()) {
    await level(n)
    assert.equal(await search.inputValue(), '原子发布')
    assert.match((await card(id).getAttribute('class')) ?? '', /\bmatched\b/)
    if (n < 2) await card(id).locator('.drill').click()
  }

  const publish = card('publish')
  await publish.click()
  const details = page.locator('#details h1')
  const origin = await publish.boundingBox()
  assert.ok(origin)
  await page.mouse.wheel(0, 560)
  await level(1)
  assert.equal(await details.innerText(), '原子发布')
  assert.match((await card('write').getAttribute('class')) ?? '', /\bmatched\b/)
  await page.mouse.wheel(0, -560)
  await level(2)
  const restored = await publish.boundingBox()
  assert.ok(restored)
  assert.ok(Math.hypot(restored.x - origin.x, restored.y - origin.y) < 1, '往返缩放应保持指针锚点')
  await page.locator('[data-action="clearSearch"]').click()
  assert.equal(await search.inputValue(), '')
  assert.equal(await page.locator('#nodes .matched, #edges .matched').count(), 0)

  // The publish operation belongs to level 2, its caller to level 1.
  await page.locator('#details [data-action="path"]').click()
  await page.locator('#results [data-id="write"]').click()
  const trail = page.locator('#trail')
  const caption = await trail.innerText()
  assert.match(caption, /1 条关系/)
  await page.locator('#level').selectOption('1')
  assert.equal(await trail.innerText(), caption)
  assert.equal(await page.locator('#edges .edge.selected[data-id="commit"]').count(), 1)
  assert.ok(await page.locator('[data-action="save"]').isDisabled())
  assert.deepEqual(readFileSync(graph), before, '搜索、追踪和缩放不写入图')

  // Put another copy of the map entrance next to the primary and add one
  // detail in that area. Zooming from there must not send us back to the primary position.
  const current = cli(['find'])
  const [x, y] = current.items['pos-cli'].center
  const copy = { ...current.items['pos-cli'], target: 'map', center: [x + 410, y], primary: false }
  const detail = { ...current.items['pos-write'], center: [(x + 410) * 4, y * 4], primary: false }
  cli(['apply'], {
    baseRevision: current.revision,
    author: 'semantic zoom test',
    operations: [
      { op: 'create', id: 'side-map', item: copy },
      { op: 'create', id: 'side-write', item: detail },
    ],
  })
  const duplicate = readFileSync(graph)
  await page.reload()
  await level(0)
  const side = card('map').filter({ has: page.locator('[data-id="side-map"]') })
  await side.click()
  const point = await side.boundingBox()
  assert.ok(point)
  await page.mouse.wheel(0, -650)
  await level(1)
  assert.match(await page.locator('#details').innerText(), /副位置 · side-map/)
  await page.mouse.wheel(0, 650)
  await level(0)
  const returned = await side.boundingBox()
  assert.ok(returned)
  assert.ok(Math.hypot(returned.x - point.x, returned.y - point.y) < 1)
  assert.match(await page.locator('#details').innerText(), /副位置 · side-map/)
  assert.deepEqual(readFileSync(graph), duplicate)

  // Moving just the copy to another scale converts the stored center.
  await page.locator('[data-action="position"]').click()
  await page.locator('#dialog [name="level"]').fill('1')
  await page.getByRole('button', { name: '更新布局' }).click()
  await level(1)
  await page.locator('#level').selectOption('0')
  await page.locator('[data-action="save"]').click()
  const change = page.locator('#dialog .change')
  await change.waitFor()
  assert.equal(await change.count(), 1)
  const preview = await change.innerText()
  assert.match(preview, /修改 · side-map/)
  assert.ok(preview.includes('第 1 层 · (' + detail.center.join(', ') + ')'))
  assert.deepEqual(readFileSync(graph), duplicate)
})
