// Three real clients share one graph and one isolated preference directory.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from 'playwright'
import { cli, root, run } from './driver.ts'

const file = join(root, '.tekelili', 'graph.json')
const action = (page: Page, id: string) => page.locator(`[data-action="${id}"]`)
const result = (page: Page, id: string) => page.locator(`#results [data-id="${id}"]`)
const revision = (page: Page, n: number) =>
  page
    .locator('#revision')
    .getByText('r' + n, { exact: true })
    .waitFor()
const editor = (page: Page) => page.locator('#dialog input[name=first]')
const submit = (page: Page) => page.locator('#dialog button[type=submit]')

async function settings(page: Page, language: string, theme: string) {
  const host = (await page.locator('#dialog').isVisible()) ? '#dialog' : 'header'
  await page.locator(host + ' [data-action=settings]').click()
  for (const [id, value] of [
    ['language', language],
    ['theme', theme],
  ]) {
    const select = page.locator('#' + id)
    if ((await select.inputValue()) === value) continue
    const saved = page.waitForResponse('**/api/preferences')
    await select.selectOption(value)
    assert.equal((await saved).status(), 200)
    await page.locator('#' + id + ':enabled').waitFor()
    assert.equal(await select.inputValue(), value)
  }
  await page.locator('#settings .cancel').click()
  await page.locator('#settings').waitFor({ state: 'hidden' })
}

function external(baseRevision: number) {
  cli(['apply'], {
    baseRevision,
    author: 'CLI',
    operations: [
      {
        op: 'update',
        id: 'part',
        item: { type: 'abstraction', name: '部品', description: 'CLI ' + (baseRevision + 1) },
      },
    ],
  })
}

await run(async (page, url) => {
  const source = join(root, 'module.ts')
  writeFileSync(source, 'before\nconst value = 1\nafter\nold\ntail\n')
  writeFileSync(join(root, 'guide.md'), '# 手順\n')
  const refs = [
    cli(['anchor', 'guide.md']),
    cli(['anchor', 'module.ts', '2']),
    cli(['anchor', 'module.ts', '4']),
  ]
  writeFileSync(source, 'before\nconst value = 1\nafter\nnew\ntail\n')
  const edge = (predicate: string) => ({ type: 'relation', from: 'whole', to: 'part', predicate })
  const items = {
    whole: { type: 'abstraction', name: '模块', sources: refs },
    part: { type: 'abstraction', name: '部品' },
    built: edge('tkll:contains'),
    literal: edge('包含'),
    escaped: edge('text:tkll:contains'),
  }
  writeFileSync(file, JSON.stringify({ current: { revision: 12, items } }))

  const browser = page.context().browser()!
  // Unsupported browser language falls back to English. No client needs an external dictionary.
  const tabs = [page, await browser.newPage({ locale: 'fr-FR' }), await browser.newPage({ locale: 'ja-JP' })]
  const languages = ['zh-CN', 'en', 'ja']
  const verbs = ['包含', 'contains', '含む']
  const reminders = ['请复制', 'Copy your draft', 'コピーして']
  const confirm = ['确认保存', 'Confirm save', '保存を確定']
  const errors: string[] = []
  const writes: string[] = []
  const all = (task: (tab: Page, i: number) => Promise<void>) => Promise.all(tabs.map(task))
  await all(async (tab, i) => {
    tab.setDefaultTimeout(5000)
    tab.on('pageerror', (error) => errors.push(error.message))
    tab.on('request', (request) => {
      if (!request.url().startsWith(url)) errors.push(request.url())
      if (/\/api\/(preview|apply|undo)$/.test(request.url())) writes.push(request.url())
    })
    await tab.goto(url)
    await revision(tab, 12)
    assert.equal(await tab.locator('html').getAttribute('lang'), languages[i])
    await result(tab, 'whole').click()
    assert.equal(await tab.locator('#edges [data-id=built] text').textContent(), verbs[i])
    assert.equal(await tab.locator('#edges [data-id=literal] text').textContent(), '包含')
    await action(tab, 'review').click()
    const statuses = tab.locator('#dialog .ref .status')
    await statuses.first().waitFor()
    assert.deepEqual(
      await statuses.allTextContents(),
      [
        ['失配', '仅选区匹配', '匹配'],
        ['Mismatch', 'Excerpt matches', 'Match'],
        ['不一致', '選択範囲のみ一致', '一致'],
      ][i],
    )
    await tab.keyboard.press('Escape')
    await tab.locator('#details .ref[data-index="1"]').click()
    assert.match(await tab.locator('#dialog pre').innerText(), /const value = 1/)
    assert.equal(await tab.locator('#dialog pre > div').count(), 1)
    await tab.locator('#dialog .hashes summary').click()
    const hashes = await tab.locator('#dialog .hashes code').allInnerTexts()
    for (const key of ['sha256', 'file_sha256', 'context_sha256']) {
      assert.ok(hashes.includes(key + ' ' + refs[1][key]))
    }
    await tab.keyboard.press('Escape')
    await result(tab, 'part').click()
  })

  // The first CLI write interrupts typing at r12. The next interrupts an accepted preview.
  for (const base of [12, 13]) {
    await all(async (tab, i) => {
      await action(tab, 'edit').click()
      await editor(tab).fill('draft ' + i)
      if (base === 13) {
        await submit(tab).click()
        await tab.locator('#dialog .change').waitFor()
        assert.equal(await submit(tab).innerText(), confirm[i])
      }
    })
    const attempts = writes.length
    external(base)
    const published = readFileSync(file)
    await all(async (tab, i) => {
      const warning = tab.locator('#dialog .sync-notice')
      await warning.filter({ hasText: 'r' + (base + 1) }).waitFor()
      assert.ok((await warning.innerText()).includes(reminders[i]))
      await revision(tab, base)
      assert.ok(await submit(tab).isDisabled())
      if (i === 2) {
        await settings(tab, 'en', 'dark')
        assert.ok((await warning.innerText()).includes(reminders[1]))
        assert.ok(await submit(tab).isDisabled())
        await settings(tab, 'auto', 'system')
        assert.ok((await warning.innerText()).includes(reminders[2]))
        assert.ok(await submit(tab).isDisabled())
      }
      if (base === 12) {
        assert.equal(await editor(tab).inputValue(), 'draft ' + i)
        await editor(tab).press('Enter')
      } else {
        assert.match(await tab.locator('#dialog .change').innerText(), new RegExp('draft ' + i))
        await tab.keyboard.press('Enter')
      }
      // Exercise the command guard separately from the disabled button.
      await tab.locator('#dialog form').dispatchEvent('submit')
      await tab.keyboard.press('Escape')
      await revision(tab, base + 1)
      assert.ok(await action(tab, 'undo').isDisabled())
    })
    assert.equal(writes.length, attempts)
    assert.deepEqual(readFileSync(file), published)
  }

  // Each writer alone receives undo rights, even across language changes.
  for (const [i, tab] of tabs.entries()) {
    await action(tab, 'edit').click()
    const name = '部品 ' + i
    await editor(tab).fill(name)
    await submit(tab).click()
    await tab.locator('#dialog .change').waitFor()
    assert.equal(await submit(tab).innerText(), confirm[i])
    await submit(tab).click()
    await all(async (peer) => {
      await revision(peer, 15 + i)
      assert.equal(await peer.locator('#details h1').innerText(), name)
      assert.equal(await action(peer, 'undo').isEnabled(), peer === tab)
    })
  }
  const writer = tabs[2]
  const before = readFileSync(file)
  const search = writer.locator('#search')
  await result(writer, 'whole').click()
  await action(writer, 'path').click()
  await result(writer, 'part').click()
  await action(writer, 'plus').click()
  await writer.keyboard.press('Control+k')
  await writer.locator('#search:focus').waitFor()
  await search.fill('含む')
  await result(writer, 'built').waitFor()
  const geometry = () =>
    writer.locator('#world').evaluate((world) => ({
      camera: world.style.transform,
      routes: [...world.querySelectorAll('.curve')].map((path) => path.getAttribute('d')),
      nodes: [...world.querySelectorAll<HTMLElement>('.node')].map((n) => [
        n.dataset.id,
        n.style.left,
        n.style.top,
      ]),
    }))
  const original = await geometry()
  assert.ok(original.routes.length)
  const palette = () =>
    writer.locator('#canvas').evaluate((el) => ({
      background: getComputedStyle(el).backgroundColor,
      arrow: getComputedStyle(el.querySelector('#arrow-selected path')!).stroke,
      text: getComputedStyle(el.querySelector('.edge-label text')!).fill,
    }))
  await writer.emulateMedia({ colorScheme: 'dark' })
  await writer.locator('html[data-theme=dark]').waitFor()
  const dark = await palette()
  await settings(writer, 'en', 'light')
  const light = await palette()
  assert.notEqual(light.background, dark.background)
  assert.notEqual(light.arrow, dark.arrow)
  assert.notEqual(light.text, dark.text)
  assert.equal(await search.inputValue(), '含む')
  assert.equal(await result(writer, 'built').count(), 0)
  await search.fill('包含')
  await result(writer, 'literal').waitFor()
  assert.equal(await result(writer, 'built').count(), 0)
  await settings(writer, 'zh-CN', 'dark')
  await result(writer, 'built').waitFor()
  assert.equal(await search.inputValue(), '包含')
  assert.deepEqual(await palette(), dark)
  assert.deepEqual(await geometry(), original)
  assert.ok(await writer.locator('#trail').isVisible())
  assert.equal(await writer.locator('#details h1').innerText(), '部品 2')
  assert.ok(await action(writer, 'undo').isEnabled())
  await result(writer, 'literal').click()
  assert.equal(await writer.locator('#details h1').innerText(), '包含')
  assert.match(await writer.locator('#details').innerText(), /自由文本/)
  await search.fill('tkll:contains')
  for (const [id, title, tag, key] of [
    ['built', '包含', '内置', 'tkll:contains'],
    ['escaped', 'tkll:contains', '自由文本', 'text:tkll:contains'],
  ]) {
    await result(writer, id).click()
    assert.equal(await writer.locator('#details h1').innerText(), title)
    const identity = writer.locator('#details .identity').last()
    assert.equal(await identity.locator('small').innerText(), tag)
    assert.equal(await identity.locator('code').innerText(), key)
  }
  assert.deepEqual(readFileSync(file), before)
  await writer.reload()
  await revision(writer, 17)
  await writer.locator('html[lang="zh-CN"][data-theme=dark]').waitFor()
  assert.ok(await action(writer, 'undo').isDisabled())
  assert.deepEqual(errors, [])
})
