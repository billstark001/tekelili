// Real pointer input on a private copy of the bootstrap map.
import assert from 'node:assert/strict'
import { copyFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { repo, root, run } from './driver.ts'

await run(async (page, url) => {
  const file = join(root, '.tekelili/graph.json')
  copyFileSync(join(repo, 'map/tekelili.json'), file)
  const before = readFileSync(file)
  const nodes = page.locator('#nodes .node')
  const node = (id: string) => page.locator(`#nodes .node[data-id="${id}"]`)
  const edge = (id: string) => page.locator(`#edges .edge[data-id="${id}"] .edge-label`)
  const summary = (id: string) => page.locator(`#edges .summary[data-ids~="${id}"] .edge-label`)
  const details = page.locator('#details')
  const identity = () => details.locator('.identity').first().textContent()
  const originals = () => details.locator('.original').evaluateAll((rows) => rows.map((r) => r.dataset.id))
  const local = () => page.locator('#modes [data-action=focus]').click()
  const full = () => page.locator('#modes [data-action=map]').click()
  const level = (n: number) =>
    page.locator(`#level option[value="${n}"]:checked`).waitFor({ state: 'attached' })
  await page.goto(url)
  await node('map').waitFor()

  // At this zoom the static legend overlaps the write card. Measure the
  // overlap since the width of the legend depends on the platform font.
  await edge('cli-kernel').click()
  await node('kernel').hover()
  await page.mouse.wheel(0, -445)
  await level(1)
  const card = await node('write').boundingBox()
  const legend = await page.locator('#legend').boundingBox()
  assert.ok(card && legend)
  const x = Math.max(card.x, legend.x)
  const y = Math.max(card.y, legend.y)
  const right = Math.min(card.x + card.width, legend.x + legend.width)
  const bottom = Math.min(card.y + card.height, legend.y + legend.height)
  assert.ok(right > x && bottom > y)
  await page.mouse.click((x + right) / 2, (y + bottom) / 2)
  assert.match((await identity())!, /ID write$/)
  await full()

  // Deliver the last scrolling event between a real mouse press and release.
  // Switching levels here would detach the pressed summary and lose its click.
  const wheelAtMap = () =>
    page.locator('#canvas').evaluate((canvas) => {
      const r = canvas.querySelector('.node[data-id="map"]')!.getBoundingClientRect()
      canvas.dispatchEvent(
        new WheelEvent('wheel', {
          deltaY: -710,
          clientX: r.x + r.width / 2,
          clientY: r.y + r.height / 2,
          cancelable: true,
          bubbles: true,
        }),
      )
    })
  await edge('serve').click()
  await summary('policy-submit').hover()
  await page.mouse.down()
  await wheelAtMap()
  await page.mouse.up()
  await level(0)
  const group = ['policy-refresh', 'policy-submit', 'policy-undo']
  assert.deepEqual(await originals(), group)

  // Wheel zoom after release preserves the inspected group, then a fresh
  // click replaces it with the requested concept or original relation.
  await node('map').hover()
  await page.mouse.wheel(0, -710)
  await level(1)
  assert.deepEqual(await originals(), group)
  await node('map-commit').click()
  assert.match((await identity())!, /ID map-commit$/)
  await edge('map-submit').click()
  assert.equal(await identity(), 'map-submit')
  await node('map-commit').click()
  await local()
  assert.deepEqual(
    (await nodes.evaluateAll((rows) => rows.map((r) => r.dataset.id))).sort(),
    ['display-policy', 'map', 'map-commit'],
  )
  assert.equal(await page.locator('.region, .offscreen, .edge.summary, .edge.trunk').count(), 0)
  await full()
  assert.equal(await page.locator('.node.temporary, .node .expand').count(), 0)

  // A summary has a different origin from the last individually selected card.
  await node('map').click()
  await summary('dispatch').click()
  await local()
  assert.match((await identity())!, /ID cli$/)
  await full()
  await node('map').click()
  await details.locator('[data-action=path]').click()
  await local()
  assert.ok(await page.locator('#trail').isHidden())
  assert.ok((await nodes.count()) > 1)
  await details.locator('[data-action=path]').click()
  await full()
  await node('cli').click()
  assert.ok(await page.locator('#trail').isHidden())
  assert.equal(await page.locator('.node.selected').count(), 1)

  // A cancelled drag must leave the card, selection, and save state intact.
  const origin = await node('map').boundingBox()
  assert.ok(origin)
  const down = page.evaluate(
    () =>
      new Promise<number>((resolve) =>
        document.addEventListener('pointerdown', (e) => resolve(e.pointerId), { once: true }),
      ),
  )
  await node('map').hover()
  await page.mouse.down()
  await page.mouse.move(origin.x + 26, origin.y + 24, { steps: 4 })
  await page.locator('#canvas.drag').waitFor()
  await wheelAtMap()
  await level(0)
  await page.locator('#canvas').dispatchEvent('pointercancel', { pointerId: await down })
  await page.mouse.up()
  assert.deepEqual(await node('map').boundingBox(), origin)
  assert.match((await identity())!, /ID cli$/)
  assert.ok(await page.locator('[data-action=save]').isDisabled())
  // Losing window focus can consume the release outside the page.
  await summary('policy-submit').hover()
  await page.mouse.down()
  await page.evaluate(() => window.dispatchEvent(new FocusEvent('blur')))
  await wheelAtMap()
  await level(1)
  await page.mouse.up()
  assert.deepEqual(readFileSync(file), before)
})
