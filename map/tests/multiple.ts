// Spec §8.1.9. Run with node map/tests/multiple.ts target/latexmk-c4.
import assert from 'node:assert/strict'
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { root, run } from './driver.ts'

const input = join(process.argv[2] ?? 'target/latexmk-c4', 'stress.json')
await run(async (page, url) => {
  const graph = join(root, '.tekelili/graph.json')
  mkdirSync(join(root, '.tekelili'))
  copyFileSync(input, graph)
  const before = readFileSync(graph)
  const details = page.locator('#details')
  const open = (id: string) => details.locator(`.original[data-id="${id}"]`).click()
  const ids = () =>
    details.locator('.original').evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')).sort())
  const card = (id: string) => page.locator(`#nodes .node[data-id="${id}"]`)
  const relationList = page.locator('#canvas [data-action="relations"]')
  const multiple = details.locator('[data-action="multiple"]')
  const search = page.getByRole('searchbox')
  const checkTotal = async () => {
    await relationList.click()
    const all = await ids()
    assert.equal(all.length, 132)
    assert.equal(new Set(all).size, 132)
  }

  await page.goto(url)
  await card('area-live').waitFor()
  assert.match(await relationList.innerText(), /多处表达 10/)
  await checkTotal()
  await multiple.click()
  assert.equal((await ids()).length, 10)
  await card('area-live').click()
  assert.match(await multiple.innerText(), /多处表达 6/)
  await multiple.click()
  assert.deepEqual(await ids(), ['c4d', 'c4n', 'c4w', 'e19', 'e21', 'e25'])
  const locations = await details.locator('.other-place').allInnerTexts()
  assert.equal(locations.length, 6)
  for (const text of locations) assert.match(text, /会话与编译服务 .* 会话状态与调度 .* protocol.Session/)
  assert.match(await details.innerText(), /仅 nil 事件调用 GetSession/)
  await search.fill('LastSuccessfulJobID')
  assert.equal(await details.locator('.original.matched').getAttribute('data-id'), 'e21')
  await open('e21')
  assert.match(await details.innerText(), /仅状态路径从 LastSuccessfulJobID/)
  await details.locator('.alternatives [data-action="locate"][data-id="at-state"]').click()
  assert.match(await details.innerText(), /第 2 层 · 主位置 · at-state/)
  await page.locator('#back').click()
  assert.equal(await page.locator('#level').inputValue(), '0')
  assert.equal(await search.inputValue(), 'LastSuccessfulJobID')
  assert.match(await details.innerText(), /仅状态路径从 LastSuccessfulJobID/)
  await search.clear()

  await card('area-live').locator('.drill').click()
  await checkTotal()
  assert.equal(await details.locator('[data-kind="unresolved"] .original').count(), 5)
  await multiple.click()
  assert.equal((await ids()).length, 8)
  await open('e27')
  assert.match(await details.innerText(), /按结果 Success/)
  await details.locator('.alternatives [data-action="locate"][data-id="at-bundle-copy"]').click()
  assert.match(await details.innerText(), /第 2 层 · 副位置 · at-bundle-copy/)
  await checkTotal()
  await multiple.click()
  assert.equal((await ids()).length, 13)
  for (const [id, other] of [
    ['e22', '任务选择与诊断'],
    ['e26', '成功发布与命名'],
  ]) {
    assert.ok((await details.locator(`.original[data-id="${id}"] .other-place`).innerText()).includes(other))
  }
  assert.deepEqual(readFileSync(graph), before)
})
