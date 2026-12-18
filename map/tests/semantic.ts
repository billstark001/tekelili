// Run on a private copy of the bootstrap graph after pnpm --dir map build.
import assert from 'node:assert/strict'
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Locator } from 'playwright'
import { cli, root, repo, run } from './driver.ts'

await run(async (page, url) => {
  const graph = join(root, '.tekelili/graph.json')
  copyFileSync(join(repo, 'map/tekelili.json'), graph)
  mkdirSync(join(root, 'src/kernel'), { recursive: true })
  copyFileSync(join(repo, 'src/kernel/store.rs'), join(root, 'src/kernel/store.rs'))
  copyFileSync(join(repo, 'src/kernel/source.rs'), join(root, 'src/kernel/source.rs'))
  mkdirSync(join(root, 'tests'))
  copyFileSync(join(repo, 'tests/cli.rs'), join(root, 'tests/cli.rs'))
  const before = readFileSync(graph)
  const card = (id: string) => page.locator(`#nodes .node[data-id="${id}"]`)
  const level = (n: number) =>
    page.locator(`#level option[value="${n}"]:checked`).waitFor({ state: 'attached' })
  const direct = (id: string) => page.locator(`#edges .edge:not(.summary)[data-id="${id}"]`)
  const summary = (id: string) => page.locator(`#edges .summary[data-ids~="${id}"]`)
  const dash = (edge: Locator) =>
    edge.locator('.curve').evaluate((path) => getComputedStyle(path).strokeDasharray)
  const panel = page.locator('#details')
  const details = panel.locator('h1')
  const endpoints = () => panel.locator('.line .clip').allInnerTexts()
  const summaryIds = () =>
    panel
      .locator('[data-kind="summary"] .original')
      .evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')))
  const original = (id: string) => panel.locator(`[data-action="edge"][data-id="${id}"]`)

  await page.goto(url)
  await level(0)
  const search = page.getByRole('searchbox')
  // The design rule and all three paths to the map are accessible from the overview.
  const policy = card('display-policy')
  await policy.click()
  assert.equal(await details.innerText(), '展示与行为分离')
  assert.match(await panel.locator('[data-note="display-checks"]').innerText(), /issue\.code/)
  const constraints = summary('policy-refresh').locator('.edge-label')
  assert.equal(await constraints.locator('text').textContent(), '约束 ×3')
  await constraints.click()
  assert.deepEqual((await summaryIds()).sort(), ['policy-refresh', 'policy-submit', 'policy-undo'])
  await card('map').locator('.drill').click()
  await level(1)
  const submit = await card('map-commit').boundingBox()
  assert.ok(submit)
  for (const id of ['policy-submit', 'map-submit']) {
    const edge = direct(id)
    const label = await edge.locator('.edge-label rect').boundingBox()
    assert.ok(label && submit.y - label.y - label.height >= 12, id + ' needs room for its arrowhead')
    assert.ok(await edge.locator('.curve').getAttribute('marker-end'))
  }
  await page.locator('#back').click()
  await level(0)

  // The direct call and the seven projected calls have the same visible endpoints.
  const calls = summary('dispatch')
  assert.equal(await dash(direct('cli-kernel')), 'none')
  assert.notEqual(await dash(calls), 'none')
  assert.equal(await calls.locator('.edge-label text').textContent(), '调用 ×7')
  await direct('cli-kernel').locator('.edge-label').click()
  assert.deepEqual(await endpoints(), ['命令入口', '图内核'])
  await calls.locator('.edge-label').click()
  assert.equal(await details.innerText(), '命令入口 → 图内核')
  assert.deepEqual((await summaryIds()).sort(), [
    'anchor',
    'dispatch',
    'hits',
    'neighbors',
    'notechecks',
    'paths',
    'report',
  ])

  // Drag the gap below the rule until the right column leaves the canvas.
  const canvas = await page.locator('#canvas').boundingBox()
  const cliBox = await card('cli').boundingBox()
  const policyBox = await policy.boundingBox()
  assert.ok(canvas && cliBox && policyBox)
  const start = canvas.x + canvas.width / 5
  const end = start + Math.ceil(canvas.x + canvas.width - cliBox.x) + 10
  const yPan = (policyBox.y + policyBox.height + cliBox.y) / 2
  const pan = async (from: number, to: number) => {
    await page.mouse.move(from, yPan)
    await page.mouse.down()
    await page.mouse.move(to, yPan, { steps: 5 })
    await page.mouse.up()
  }
  const hints = page.locator('#outside [data-action="outside"]')
  assert.equal(await hints.count(), 0)
  await pan(start, end)
  await page.locator('#outside [data-side="right"]').click()
  assert.equal(await original('serve').count(), 1)
  await pan(end, start)
  assert.equal(await hints.count(), 0)
  assert.deepEqual(await card('cli').boundingBox(), cliBox)

  await search.fill('撤销')
  assert.deepEqual(
    await page.locator('#nodes .matched').evaluateAll((rows) => rows.map((row) => row.dataset.id).sort()),
    ['cli', 'display-policy', 'kernel', 'map', 'store'],
  )
  assert.equal(await page.locator('#edges .matched[data-id="serve"]').count(), 1)
  await card('kernel').locator('.drill').click()
  await level(1)
  assert.equal(await page.locator('#nodes .matched[data-id="write"]').count(), 1)

  // The preview and publication checks point to different underlying callers.
  const checks = summary('precheck')
  await search.fill('precheck')
  assert.equal(await checks.locator('.edge-label text').textContent(), '调用 1/2')
  await checks.locator('.edge-label').click()
  assert.equal(await details.innerText(), '串行写入 → 原文引用')
  assert.deepEqual(await summaryIds(), ['precheck', 'recheck'])
  assert.equal(await panel.locator('.original.matched').getAttribute('data-id'), 'precheck')
  await original('precheck').click()
  assert.deepEqual(await endpoints(), ['串行写入', '写入复核'])
  assert.match(await panel.innerText(), /预览逐条核对/)
  await panel.locator('.ref[data-id="precheck"]').click()
  assert.match(
    await page.locator('#dialog[open] pre').innerText(),
    /check_inputs\(self\.workspace, &self\.inputs\)/,
  )
  await page.keyboard.press('Escape')
  await checks.locator('.edge-label').click()
  await original('recheck').click()
  assert.deepEqual(await endpoints(), ['原子发布', '写入复核'])
  await panel.locator('.ref[data-id="recheck"]').first().click()
  assert.match(await page.locator('#dialog[open] pre').innerText(), /content changed/)
  await page.keyboard.press('Escape')
  await search.fill('撤销')

  await card('write').locator('.drill').click()
  await level(2)
  assert.equal(await page.locator('#nodes .matched[data-id="publish"]').count(), 1)
  for (const id of ['dispatch', 'commit']) assert.equal(await dash(direct(id)), 'none')
  await direct('commit').locator('.edge-label').click()
  assert.deepEqual(await endpoints(), ['串行写入', '原子发布'])
  await search.fill('dispatch')
  const remote = page.locator('#outside .matched').filter({ hasText: '来自 命令入口' })
  await remote.click()
  await original('dispatch').click()
  assert.deepEqual(await endpoints(), ['命令入口', '串行写入'])
  const publishBox = await card('publish').boundingBox()
  await remote.click()
  await panel.locator('[data-action="locate"][data-id="pos-cli"]').click()
  await level(0)
  assert.equal(await details.innerText(), '命令入口')
  await page.locator('#back').click()
  await level(2)
  assert.deepEqual(await card('publish').boundingBox(), publishBox)
  assert.equal(await search.inputValue(), 'dispatch')
  assert.equal(await remote.count(), 1)
  assert.deepEqual(readFileSync(graph), before, '平移、查看汇总、打开依据、定位和返回不写入图')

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
