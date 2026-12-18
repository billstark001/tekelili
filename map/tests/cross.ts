// Spec §5.2 and §8.1.8. Shared mechanisms and a quicksort-specific counter.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { cli, root, run } from './driver.ts'
import { cardSize, type Concept, type Items, type Placement, type Relation } from '../layout.ts'

const concept = (name: string): Concept => ({ type: 'abstraction', name, description: '' })
const edge = (from: string, predicate: string, to: string, description = ''): Relation => ({
  type: 'relation',
  from,
  predicate,
  to,
  description,
})
const place = (target: string, x: number, y: number, level = 0, primary = true): Placement => ({
  type: 'placement',
  target,
  center: [x, y],
  size: level ? cardSize : [232, 156],
  primary,
  level,
})

await run(async (page, url) => {
  cli(['init'])
  const file = join(root, '.tekelili/graph.json')
  writeFileSync(join(root, 'sort.md'), '仅在快排分区交换成功时递增计数器。\n')
  const items: Items = {
    quick: concept('快速排序'),
    bubble: concept('冒泡排序'),
    swap: concept('交换元素'),
    temp: concept('临时存储'),
    quickSwap: concept('快排中的交换'),
    counter: concept('计数器'),
    shared: edge('swap', '使用', 'temp'),
    uses: edge('quickSwap', '使用', 'swap'),
    direct: edge('quick', '修改', 'counter', '整次排序开始时清零。'),
    specific: {
      ...edge('quickSwap', '修改', 'counter', '分区交换成功时递增。'),
      sources: [cli(['anchor', 'sort.md'])],
    },
    unknown: edge('swap', '修改', 'counter', '调用方尚未确认。'),
    left: place('quick', -160, 0),
    right: place('bubble', 160, 0),
    outside: place('counter', -160, 250),
    // Opposite primaries and a nearby counter must not determine ownership.
    qSwap: place('swap', -790, -78, 1),
    qTemp: place('temp', -490, -78, 1, false),
    qOnly: place('quickSwap', -490, 118, 1),
    bSwap: place('swap', 490, -78, 1, false),
    bTemp: place('temp', 790, -78, 1),
  }
  cli(['apply'], {
    baseRevision: 0,
    author: 'cross-level test',
    operations: Object.entries(items).map(([id, item]) => ({ op: 'create', id, item })),
  })

  const details = page.locator('#details')
  const edges = page.locator('#edges')
  const summary = edges.locator('.edge.summary')
  const inspect = (id: string) => details.locator(`[data-action="edge"][data-id="${id}"]`).click()
  const collapsed = async () => {
    await page.goto(url)
    // Level zero is present even before the initial graph response arrives.
    const direct = edges.locator('.edge[data-id="direct"]')
    await direct.waitFor({ state: 'attached' })
    await page.locator('#level option[value="0"]:checked').waitFor({ state: 'attached' })
    assert.equal(await summary.count(), 1)
    assert.equal(await summary.getAttribute('data-ids'), 'specific')
    assert.equal(await edges.locator('.edge:not(.summary)').count(), 1)
    const dash = (selector: string) =>
      edges.locator(selector).evaluate((path) => getComputedStyle(path).strokeDasharray)
    assert.equal(await dash('.edge[data-id="direct"] .curve'), 'none')
    assert.notEqual(await dash('.edge.summary .curve'), 'none')
    await direct.locator('.edge-label').click()
    assert.match(await details.innerText(), /整次排序开始时清零/)
    const search = page.getByRole('searchbox')
    await search.fill('分区交换成功')
    assert.equal(await edges.locator('.edge.summary.matched').count(), 1)
    await summary.locator('.edge-label').click()
    assert.equal(await details.locator('h1').innerText(), '快速排序 → 计数器')
    await inspect('specific')
    assert.match(await details.innerText(), /分区交换成功时递增/)
    await details.locator('.ref[data-id="specific"]').click()
    assert.match(await page.locator('#dialog pre').innerText(), /仅在快排分区交换成功时递增计数器/)
    await page.keyboard.press('Escape')
    await search.clear()

    const relations = page.locator('#canvas [data-action="relations"]')
    await relations.click()
    assert.equal(await details.locator('[data-action="edge"]').count(), 5)
    const contexts = await details.locator('[data-kind="internal"] [data-id="shared"]').innerText()
    assert.ok(contexts.includes('快速排序') && contexts.includes('冒泡排序'))
    const unresolved = details.locator('[data-kind="unresolved"]')
    assert.match(await details.innerText(), /归属未定/)
    await unresolved.locator('[data-action="edge"][data-id="unknown"]').click()
    assert.match(await details.innerText(), /调用方尚未确认/)
    await relations.click()
    await inspect('shared')
    assert.deepEqual(await details.locator('.line .clip').allInnerTexts(), ['交换元素', '临时存储'])
  }
  const expanded = async () => {
    await page.locator('#nodes .node[data-id="quick"] .drill').click()
    await page.locator('[data-action="fit"]').click()
    const paths = edges.locator('.edge[data-id="shared"] .curve')
    assert.equal(await paths.count(), 2)
    for (const id of ['quick', 'bubble']) {
      const box = await page.locator(`#regions .region[data-id="${id}"]`).boundingBox()
      assert.ok(box)
      const inside = await paths.evaluateAll(
        (arrows, region) =>
          arrows.filter((arrow) => {
            const line = arrow.getBoundingClientRect()
            return (
              line.left >= region.x &&
              line.right <= region.x + region.width &&
              line.top >= region.y &&
              line.bottom <= region.y + region.height
            )
          }).length,
        box,
      )
      assert.equal(inside, 1, `${id} 区域应就地连接一对交换元素和临时存储`)
    }
    const unknown = edges.locator('.edge[data-id="unknown"]')
    assert.match((await unknown.locator('.edge-label text').textContent()) ?? '', /归属未定/)
    await unknown.locator('.edge-label').click()
    assert.match(await details.innerText(), /原始关系没有指定使用它的模块/)
    // The external edge can follow the active copy. The local use must
    // stay inside quicksort even after selecting the copy in bubble sort.
    const swaps = page.locator('#nodes .node[data-id="swap"]')
    const startX = (id: string) =>
      edges.locator(`.edge[data-id="${id}"] .curve`).evaluate((p: SVGPathElement) => p.getPointAtLength(0).x)
    for (const sign of [1, -1]) {
      const choices = await swaps.evaluateAll((cards) =>
        cards.map((c) => Math.sign(parseFloat((c as HTMLElement).style.left))),
      )
      await swaps.nth(choices.indexOf(sign)).click()
      assert.equal(Math.sign(await startX('unknown')), sign)
      assert.equal(Math.sign(await startX('uses')), -1)
      assert.equal(await paths.count(), 2)
    }
    await page.locator('#canvas [data-action="relations"]').click()
    assert.equal(await details.locator('[data-action="edge"]').count(), 5)
    assert.equal(await details.locator('[data-action="edge"][data-id="shared"]').count(), 1)
  }

  const before = readFileSync(file)
  await collapsed()
  await expanded()
  assert.deepEqual(readFileSync(file), before)
  cli(['apply'], {
    baseRevision: 1,
    author: 'cross-level test',
    operations: ['qSwap', 'qTemp', 'bSwap', 'bTemp'].map((id) => {
      const item = items[id] as Placement
      return { op: 'update', id, item: { ...item, primary: !item.primary } }
    }),
  })
  const flipped = readFileSync(file)
  await collapsed()
  await expanded()
  assert.ok(await page.locator('[data-action="save"]').isDisabled())
  assert.deepEqual(readFileSync(file), flipped)
})
