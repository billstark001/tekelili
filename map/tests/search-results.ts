// Exercise long result lists without relying on machine-specific timings.
import assert from 'node:assert/strict'
import { cli, run } from './driver.ts'
import { cardSize, type Items } from '../layout.ts'

await run(async (page, url) => {
  cli(['init'])
  const items: Items = {
    place: { type: 'placement', target: 'c000', level: 0, primary: true, size: cardSize, center: [0, 0] },
  }
  for (let i = 0; i < 512; i++) {
    items['c' + String(i).padStart(3, '0')] = {
      type: 'abstraction',
      name: 'Card ' + i,
      description: i % 2 ? 'wide odd' : 'wide even',
    }
  }
  cli(['apply'], {
    author: 'search test',
    baseRevision: 0,
    operations: Object.entries(items).map(([id, item]) => ({ op: 'create', id, item })),
  })
  await page.goto(url)
  const results = page.locator('#results')
  const input = page.getByRole('searchbox')
  const row = (i: number) => results.locator(`[aria-posinset="${i}"] .result`)
  const count = async (n: number) => {
    await results.locator(`[aria-setsize="${n}"]`).first().waitFor({ state: 'attached' })
    assert.ok((await results.locator('.result').count()) < 48)
  }
  await count(512)
  await input.fill('Wide')
  await input.fill('wide odd')
  await count(256)
  assert.equal(await row(1).getAttribute('data-id'), 'c001')
  // Same size but a different set, then broaden by deleting text.
  await input.fill('wide even')
  await page.locator('#results .result[data-id=c000]').waitFor()
  await count(256)
  await input.fill('wide')
  await count(512)
  await page.locator('#unplaced').click()
  await count(511)
  await page.locator('#all').click()
  await count(512)

  // The focused item and its Tab neighbors survive a distant scroll.
  await row(1).focus()
  for (let i = 0; i < 30; i++) await page.keyboard.press('Tab')
  const active = () => page.locator('#results button:focus').getAttribute('data-id')
  assert.equal(await active(), 'c030')
  await results.evaluate((el) => (el.scrollTop = el.scrollHeight / 2))
  await row(257).waitFor()
  assert.equal(await active(), 'c030')
  await page.keyboard.press('Tab')
  assert.equal(await active(), 'c031')
  await page.keyboard.press('End')
  assert.equal(await active(), 'c511')
  await page.keyboard.press('Shift+Tab')
  assert.equal(await active(), 'c510')
  await page.keyboard.press('ArrowUp')
  assert.equal(await active(), 'c509')
  await page.keyboard.press('Home')
  assert.equal(await active(), 'c000')

  await page.setViewportSize({ width: 390, height: 720 })
  await page.reload()
  await page.locator('#canvas [data-action=library]').click()
  await count(512)
  await results.evaluate((el) => (el.scrollTop = el.scrollHeight))
  await row(508).waitFor()
  await input.fill('c450')
  await count(1)
  assert.equal(await results.evaluate((el) => el.scrollTop), 0)
  await page.keyboard.press('Enter')
  await page.locator('#nodes .node.selected[data-id=c450]').waitFor()
})
