// Spec 8.1.7. Exercised on a private copy, never on the investigation archive.
import assert from 'node:assert/strict'
import { cpSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { checks, cli, repo, root, run } from './driver.ts'

await run(async (page, url) => {
  const lab = process.env.TKLL_LAB || join(repo, 'target/longitudinal')
  cpSync(join(lab, 'src4', 'packages'), join(root, 'packages'), { recursive: true })
  cpSync(join(lab, 'C4/graph.json'), join(root, '.tekelili/graph.json'))
  const before = checks()
  assert.equal(before.length, 84)
  assert.equal(before.filter((c) => !c.matches).length, 22)
  const details = page.locator('#details')
  const go = async (id: string) => {
    await details.locator(`.line [data-id="${id}"]`).click()
  }
  // The full result list is windowed. Use the search field to bring the
  // intended entry into view and clear the filter before inspecting it.
  const visit = async (id: string) => {
    const search = page.getByRole('searchbox')
    await search.fill(id)
    await page.locator(`#results [data-id="${id}"]`).click()
    await search.clear()
  }
  const fromState = async () => {
    await visit('state')
    assert.equal(await page.locator('#edges .edge').count(), 10)
    assert.match(await details.innerText(), /LatestJobID.*LastSuccessfulJobID/)
  }
  async function open(id: string) {
    const ref = before.find((c) => c.id === id)!
    await details.locator(`.ref[data-id="${id}"]`).click()
    await page.getByRole('heading', { name: ref.at, exact: true }).waitFor()
    if (ref.matches) {
      const code = page.locator('#dialog pre')
      await code.waitFor()
      if (!ref.source.file_sha256) {
        assert.match(await page.locator('#dialog').innerText(), /仅选区匹配/)
        assert.equal(await code.locator('div').count(), 1)
      }
    } else assert.equal(await page.locator('#dialog pre').count(), 0)
    await page.keyboard.press('Escape')
  }
  await page.goto(url)
  await fromState()
  await open('state')
  await go('finish')
  await open('finish')
  await fromState()
  await go('dispatch4')
  await open('dispatch4')
  await go('report')
  await open('report')
  assert.match(await details.innerText(), /M-28/)
  await go('publish4')
  await open('publish4')
  assert.match(await details.innerText(), /M-44/)
  await go('contexts')
  await open('contexts')
  await go('naming4')
  await open('naming4')
  await fromState()
  await go('admit')
  await open('admit')
  await fromState()
  await go('failed')
  await open('failed')
  await go('diagnose4')
  await open('diagnose4')
  await go('failed')
  await go('check4')
  await open('check4')
  await fromState()
  await go('dispatch4')
  for (const id of ['gate4', 'fallback4', 'poll4']) {
    await go(id)
    await open(id)
    await go('dispatch4')
  }

  await go('report')
  await details.locator('[data-action=editNote][data-id=i17]').click()
  const input = page.getByLabel('内容')
  const content =
    (await input.inputValue()) + ' 补查未画分支：匹配的 PDF 缺失或重名会使导出失败，本轮提前返回。'
  await input.fill(content)
  await page.getByRole('button', { name: '预览更改' }).click()
  await page.getByRole('button', { name: '确认保存' }).click()
  await page.locator('dialog').waitFor({ state: 'hidden' })
  const next = cli(['show', 'i17'])
  assert.equal(next.items.i17.content, content)
  const ref = before.find((c) => c.id === 'report')!
  writeFileSync(join(root, ref.source.path), 'changed\n')
  await page.reload()
  await visit('report')
  assert.equal(await page.locator('#revision').innerText(), 'r' + next.revision)
  assert.equal(await details.locator('[data-note=i17] p').innerText(), content)
  assert.equal(checks().find((c) => c.id === 'report')?.matches, false)
  assert.match(await details.locator('.ref').first().innerText(), /失配/)
  console.log('C4 通过 · 84 处来源，22 处失配，两条状态路径、测试、约定、重开和依据变化')
})
