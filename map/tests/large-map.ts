// Check work done per interaction instead of relying on the CI machine's clock.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { cli, root, run } from './driver.ts'
import { cardSize, type Items } from '../layout.ts'

await run(async (page, url) => {
  cli(['init'])
  const items: Items = {
    home: { type: 'abstraction', name: 'Overview', description: '' },
    area: { type: 'placement', target: 'home', level: 0, center: [0, 0], size: [1060, 710], primary: true },
  }
  for (let i = 0; i < 117; i++) {
    const target = 'c' + i
    items[target] = { type: 'abstraction', name: 'Card ' + i, description: '' }
    items['p' + i] = {
      type: 'placement',
      target,
      level: 1,
      size: cardSize,
      primary: true,
      center: [((i % 13) - 6) * 308, (Math.floor(i / 13) - 4) * 176],
    }
    for (const step of [1, 13]) {
      if (i < step || (step === 1 && i % 13 === 0)) continue
      items['e' + i + '-' + step] = {
        type: 'relation',
        from: 'c' + (i - step),
        predicate: 'uses',
        to: target,
        description: '',
      }
    }
  }
  cli(['apply'], {
    author: 'large map',
    baseRevision: 0,
    operations: Object.entries(items).map(([id, item]) => ({ op: 'create', id, item })),
  })
  const file = join(root, '.tekelili/graph.json')
  const before = readFileSync(file)
  await page.addInitScript(() => {
    // Give each stage a deterministic idle period, independent of CI load.
    let periods = 0
    window.requestIdleCallback = (work) =>
      window.setTimeout(() => {
        work({ didTimeout: false, timeRemaining: () => 50 })
        document.documentElement.dataset.idle = String(++periods)
      })
    const measure = SVGGeometryElement.prototype.getPointAtLength
    SVGGeometryElement.prototype.getPointAtLength = function (n) {
      document.documentElement.dataset.sampled = 'yes'
      return measure.call(this, n)
    }
  })
  await page.goto(url)
  const level = page.locator('#level')
  await page.locator('.node[data-id=home]').waitFor()
  await page.waitForFunction(() => Number(document.documentElement.dataset.idle) >= 2)
  assert.equal(await level.inputValue(), '0')
  assert.equal(await page.locator('#nodes .node').count(), 1)
  await level.selectOption('1')
  const card = page.locator('.node[data-id=c58]')
  const line = page.locator('.edge[data-id=e58-1] .curve')
  const distant = page.locator('.edge[data-id=e1-1]')
  await card.waitFor()
  const original = await line.elementHandle()
  const path = await line.getAttribute('d')
  assert.ok(original && path)
  assert.equal(await page.locator('html').getAttribute('data-sampled'), null)
  assert.equal(await distant.evaluate((el) => getComputedStyle(el).display), 'none')
  assert.equal(await distant.locator('.edge-label, .hit').count(), 0)
  const farCard = page.locator('.node[data-id=c0]')
  assert.match(await farCard.ariaSnapshot(), /Card 0/)
  assert.equal(await farCard.locator('.text').isVisible(), false)

  await card.click()
  const search = page.locator('#search')
  await search.fill('e58-1')
  await page.locator('.edge.matched[data-id=e58-1]').waitFor({ state: 'attached' })
  await search.clear()
  assert.ok(await original.evaluate((el) => el.isConnected))
  assert.equal(await line.getAttribute('d'), path)

  // A pan/zoom can expose previously distant ink. Fit brings every card
  // back, and returning to the detailed level reuses the same projection.
  await search.fill('e1-1')
  await card.focus()
  await page.keyboard.press('f')
  await page.waitForFunction(
    () => getComputedStyle(document.querySelector('.edge[data-id=e1-1]')!).display !== 'none',
  )
  assert.equal(await distant.locator('.edge-label, .hit').count(), 2)
  assert.equal(await distant.locator('.curve').getAttribute('marker-end'), 'url(#arrow-selected)')
  assert.ok(await farCard.locator('.text').isVisible())
  await search.clear()
  assert.notEqual(await distant.locator('.curve').getAttribute('marker-end'), 'url(#arrow-selected)')
  await level.selectOption('0')
  await level.selectOption('1')
  assert.ok(await original.evaluate((el) => el.isConnected))
  assert.equal(await line.getAttribute('d'), path)
  await card.hover()
  await page.mouse.wheel(0, -68)
  await page.waitForFunction(() => {
    const p = document.querySelector<SVGPathElement>('.edge[data-id=e58-1] .curve')!
    const k = p.getScreenCTM()!.a
    return k > 1.1 && Math.abs(parseFloat(getComputedStyle(p).strokeWidth) * k - 1.7) < 0.01
  })

  const start = await card.boundingBox()
  assert.ok(start)
  const pointer = page.evaluate(
    () =>
      new Promise<number>((resolve) => {
        document.addEventListener('pointerdown', (e) => resolve(e.pointerId), { once: true })
      }),
  )
  await card.hover()
  await page.mouse.down()
  await page.mouse.move(start.x + start.width / 2 + 36, start.y + start.height / 2 + 17, { steps: 5 })
  assert.ok(await original.evaluate((el) => el.isConnected))
  assert.notEqual(await line.getAttribute('d'), path)
  assert.equal(
    await line.getAttribute('d'),
    await page.locator('.edge[data-id=e58-1] .hit').getAttribute('d'),
  )
  await page.locator('#canvas').dispatchEvent('pointercancel', { pointerId: await pointer })
  await page.mouse.up()
  assert.equal(await line.getAttribute('d'), path)
  assert.deepEqual(await card.boundingBox(), start)
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  assert.deepEqual(readFileSync(file), before)
})
