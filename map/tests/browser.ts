// Run after cargo build --locked and pnpm --dir map build. Requires local Chrome.
import assert from 'node:assert/strict'
import { writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from 'playwright'
import { root, run, cli } from './driver.ts'
import { cardSize, index, type Items, type Placement } from '../layout.ts'

function create(baseRevision: number, items: Items) {
  const operations = Object.entries(items).map(([id, item]) => ({ op: 'create', id, item }))
  cli(['apply'], { baseRevision, author: 'browser test', operations })
}
const find = (): { revision: number; items: Items } => cli(['find', '--full-digests'])
const place = (target: string, x: number, y: number): Placement => ({
  type: 'placement',
  target,
  center: [x, y],
  size: cardSize,
  primary: true,
  level: 0,
})

async function check(page: Page, url: string) {
  cli(['init'])
  const file = join(root, 'sort.md')
  writeFileSync(file, '排序示例\n')
  create(0, {
    quick: {
      type: 'abstraction',
      name: '快速排序',
      description: '',
      sources: [cli(['anchor', 'sort.md'])],
    },
    bubble: { type: 'abstraction', name: '冒泡排序', description: '' },
    swap: { type: 'abstraction', name: '交换元素', description: '' },
    q: { type: 'relation', from: 'quick', to: 'swap', predicate: '使用', description: '' },
    b: { type: 'relation', from: 'bubble', to: 'swap', predicate: '使用', description: '' },
    left: place('quick', -300, 0),
    lower: place('bubble', -300, 260),
    first: place('swap', 0, 0),
  })
  writeFileSync(file, '改写原文\n')
  const initial = find()
  const action = (name: string) => page.locator(`[data-action="${name}"]`).click()
  const confirm = page.getByRole('button', { name: '确认保存' })
  const revision = (n: number) =>
    page
      .locator('#revision')
      .getByText('r' + n, { exact: true })
      .waitFor()
  async function save(before: typeof initial, count = 1) {
    await confirm.waitFor()
    assert.equal(await page.locator('#dialog .change').count(), count)
    assert.deepEqual(find(), before, '预览不写入图')
    await confirm.click()
    await revision(before.revision + 1)
    return find()
  }
  async function edit(op: string, name: string) {
    await action(op)
    await page.getByLabel('名称').fill(name)
    await page.getByRole('button', { name: '预览更改' }).click()
  }
  page.setDefaultTimeout(5000)
  await page.goto(url)
  await revision(1)
  assert.match(await page.locator('#health').innerText(), /1 处失配/)
  const swap = page.locator('#nodes [data-id="swap"].node')
  await action('position')
  await action('duplicate')
  assert.equal(await swap.count(), 2)
  const geometry = () => swap.last().evaluate(({ style }) => [style.left, style.top])
  const duplicated = await geometry()
  // A position form and the search box own their native undo shortcuts.
  await action('position')
  await page.keyboard.press('Control+z')
  assert.equal(await swap.count(), 2)
  await page.keyboard.press('Escape')
  await page.locator('#search').press('Control+z')
  assert.equal(await swap.count(), 2)

  // A level change and a primary switch form one edit. A drag from the
  // previous state starts a new branch, so the promotion cannot be replayed.
  await action('position')
  await page.locator('#dialog input[name=primary]').check()
  await page.locator('#dialog input[name=level]').fill('1')
  await page.locator('#dialog [type=submit]').click()
  await page.locator('#dialog').waitFor({ state: 'hidden' })
  assert.equal(await page.locator('#level').inputValue(), '1')
  assert.match(await page.locator('#save-label').innerText(), /布局 · 2/)
  await action('undoStep')
  assert.equal(await page.locator('#level').inputValue(), '0')
  assert.deepEqual(await geometry(), duplicated)
  const box = await swap.last().boundingBox()
  assert.ok(box)
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 60, y + 130, { steps: 8 })
  await page.keyboard.press('Control+z')
  await page.mouse.up()
  const dragged = await geometry()
  assert.ok(await page.locator('[data-action=redoStep]').isDisabled())
  assert.notDeepEqual(dragged, duplicated)
  await action('undoStep')
  assert.deepEqual(await geometry(), duplicated)
  await page.keyboard.press('Control+z')
  assert.equal(await swap.count(), 1)
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  await page.keyboard.press('Control+y')
  assert.deepEqual(await geometry(), duplicated)
  await page.keyboard.press('Control+Shift+z')
  assert.deepEqual(await geometry(), dragged)
  await action('save')
  const placed = await save(initial)
  assert.equal(await page.locator('[data-action=undoStep]').count(), 0)
  await page.keyboard.press('Control+z')
  assert.equal(await page.locator('#dialog').count(), 0)
  const copy = index(placed.items).positions.find((p) => p.target === 'swap' && !p.primary)
  assert.ok(copy && copy.center[0] > 0 && copy.center[1] > 200, '副位置应随拖动移到冒泡排序附近')
  assert.deepEqual(placed.items, {
    ...initial.items,
    [copy.id]: { ...initial.items.first, center: copy.center, primary: false },
  })
  assert.equal(cli(['status', 'quick']).checks[0].matches, false)

  await edit('edit', '交换两项')
  const renamed = await save(placed)
  assert.deepEqual(await swap.locator('.text span').allTextContents(), ['交换两项', '交换两项'])
  await page.reload()
  await revision(renamed.revision)
  const edges = page.locator('#edges .edge:visible')
  const edgeIds = () => edges.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-id')).sort())
  assert.deepEqual(await edgeIds(), ['b', 'q'])
  await swap.first().getByTitle('折叠').click()
  assert.equal(await page.locator('#nodes .node').count(), 2)
  assert.equal(await edges.count(), 0)
  await swap.last().getByTitle('展开相邻概念').click()
  assert.deepEqual(await edgeIds(), ['b', 'q'])
  assert.deepEqual(find(), renamed, '折叠和展开不改动图')

  await swap.first().click()
  await action('position')
  await action('remove')
  await action('undoStep')
  assert.equal(await swap.count(), 2)
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  await action('redoStep')
  await action('save')
  const promoted = await save(renamed, 2)
  assert.ok(!promoted.items.first)
  assert.equal(index(promoted.items).primary('swap')?.id, copy.id)
  await action('position')
  await action('remove')
  await action('save')
  const unplaced = await save(promoted)
  const expected = { ...initial.items }
  delete expected.first
  assert.deepEqual(unplaced.items, { ...expected, swap: { ...expected.swap, name: '交换两项' } })
  await action('unplaced')
  await page.locator('#results [data-id="swap"]').click()
  assert.equal(await page.locator('#details .verb').count(), 2)
  assert.equal(await page.locator('#details h1').innerText(), '交换两项')

  await edit('new', '归并排序')
  const added = await save(unplaced)
  assert.ok(index(added.items).concepts.some((c) => c.name === '归并排序'))
  assert.deepEqual(index(added.items).positions, index(unplaced.items).positions)
  // A stale local undo releases the base. Its redo must not cross a CLI edit.
  await action('place')
  create(added.revision, { peer: { type: 'abstraction', name: '并行修改', description: '' } })
  await page.locator('#sync').filter({ hasText: '工作区已更新' }).waitFor()
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  await action('undoStep')
  await revision(added.revision + 1)
  assert.equal(await page.locator('[data-action=redoStep]').count(), 0)
  await page.keyboard.press('Control+y')
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  assert.deepEqual(index(find().items).positions, index(unplaced.items).positions)
  await edit('edit', '并发改名')
  await confirm.waitFor()
  create(added.revision + 1, { other: { type: 'abstraction', name: '外部修改', description: '' } })
  const concurrent = find()
  await page.locator('#dialog .sync-notice').filter({ hasText: '工作区已更新' }).waitFor()
  assert.ok(await confirm.isDisabled(), '过期预览应禁止发布')
  assert.deepEqual(find(), concurrent, '预览后的外部修改不能被覆盖')
}

await run(check)
