// Exercise the normal map build on the C4 shared and stress layouts.
// node map/tests/spatial.ts target/latexmk-c4 [new screenshot directory]
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { chromium, type Page } from 'playwright'

const [, , workspace, shots] = process.argv
if (!workspace) throw Error('Expected a workspace created by experiments/longitudinal/spatial/spatial.py')
if (shots) mkdirSync(shots)
const tkll = process.env.TKLL_BIN || resolve(import.meta.dirname, '../../target/debug/tkll')
const reads = ['c4d', 'c4n', 'c4w', 'e19', 'e21', 'e25']

async function inspect(page: Page, name: string) {
  await page.mouse.move(1, 1)
  const canvas = page.locator('#canvas')
  const counts = await canvas.evaluate((canvas) => {
    const rects = (selector: string) =>
      [...canvas.querySelectorAll(selector)]
        .map((c) => c.getBoundingClientRect())
        .filter((r) => r.width && r.height)
    const overlap = (a: DOMRect, b: DOMRect) =>
      a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
    const nodes = rects('.node'),
      labels = rects('.edge-label rect'),
      hints = rects('.offscreen'),
      tools = rects('.tools,#slice,#trail')
    // Count the whole projection independently of viewport culling. Each
    // drawn logical stroke must have a label, including fully shared routes.
    const routes = [...canvas.querySelectorAll('#edges .edge:not(.trunk)')]
    const drawn = routes.filter((edge) => getComputedStyle(edge).display !== 'none')
    const pairs = labels.flatMap((a, i) => labels.slice(i + 1).filter((b) => overlap(a, b))).length
    const cards = labels.flatMap((a) => nodes.filter((n) => overlap(a, n))).length
    const blocked = hints.flatMap((h) => nodes.filter((n) => overlap(h, n))).length
    const obscured = hints.flatMap((h) => [...labels, ...tools].filter((r) => overlap(h, r))).length
    return {
      routes: routes.length,
      drawn: drawn.length,
      labels: labels.length,
      pairs,
      cards,
      hints: hints.length,
      blocked,
      obscured,
    }
  })
  console.log(name, counts)
  assert.ok(counts.drawn > 0)
  assert.equal(counts.labels, counts.drawn)
  if (shots && ['overview', 'live', 'recover'].includes(name))
    await canvas.screenshot({ path: join(shots, name + '.png') })
  return counts
}

async function shared(page: Page) {
  const card = (id: string) => page.locator('#nodes .node[data-id="' + id + '"]')
  const enter = (id: string) =>
    card('area-' + id)
      .locator('.drill')
      .click()
  const home = () => page.locator('[data-action="map"]').click()
  const search = page.getByRole('searchbox')
  const summary = page.locator('.edge.summary[data-ids~="e21"]')
  const geometry = () =>
    page
      .locator('#edges .curve, #edges .edge-label')
      .evaluateAll((rows) => rows.map((r) => r.getAttribute('d') ?? r.getAttribute('transform')))
  for (const [name, count] of Object.entries({ overview: 19, live: 44 })) {
    if (name === 'live') await enter('live')
    const counts = await inspect(page, name)
    assert.equal(counts.routes, count)
    assert.equal(counts.pairs, 0)
    assert.equal(counts.cards, 0)
    const before = await geometry()
    await search.fill('LastSuccessfulJobID')
    const filtered = await inspect(page, name + '-query')
    assert.equal(filtered.routes, count)
    assert.equal(filtered.labels, counts.labels)
    assert.equal(filtered.pairs, 0)
    assert.equal(filtered.cards, 0)
    assert.deepEqual(await geometry(), before)
    if (name === 'overview') {
      assert.match((await summary.locator('.edge-label').textContent()) ?? '', /1\/6/)
      await summary.locator('.edge-label').click()
      const entries = page.locator('#details .original')
      const ids = await entries.evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')).sort())
      assert.deepEqual(ids, reads)
      await page.locator('#details .original.matched[data-id="e21"]').click()
      assert.match(await page.locator('#details').innerText(), /LastSuccessfulJobID/)
    }
    await search.clear()
    assert.deepEqual(await geometry(), before)
  }
  // Another curve's transparent hit area used to intercept this label.
  await page.locator('.edge.summary[data-ids~="c4x"] .edge-label').click()
  assert.match(await page.locator('#details .original[data-id="c4x"]').innerText(), /successID/)
  await enter('recover')
  const recover = await inspect(page, 'recover')
  assert.equal(recover.routes, 132)
  assert.equal(recover.cards, 0)
  assert.ok(recover.hints > 0)
  assert.equal(recover.blocked, 0)
  assert.equal(recover.obscured, 0)
  await card('failed').click()
  await page.locator('#details [data-action="edge"][data-id="e26"]').click()
  assert.match(await page.locator('#details').innerText(), /DownloadLiveResult/)
  await home()
  await enter('live')
  await enter('release')
  await inspect(page, 'release')
  assert.equal(await card('bundle').count(), 2)
  await card('report').click()
  await page.locator('#details [data-action="edge"][data-id="e22"]').click()
  assert.match(await page.locator('#details').innerText(), /DownloadLiveResult/)
  await card('pointer').click()
  await page.locator('#details [data-action="edge"][data-id="e27"]').click()
  assert.match(await page.locator('#details').innerText(), /按结果 Success/)
  await home()
  await enter('resources')
  await enter('archives')
  await inspect(page, 'archives')
  await home()
  await enter('server')
  await enter('session')
  await card('state').click()
  assert.equal(await page.locator('#details .line').count(), 10)
  await page.locator('#details [data-id=e25]').click()
  assert.match(await page.locator('#details').innerText(), /LatestJobID/)
}

async function stress(page: Page) {
  // Adding a client copy of the session must disclose the server copy,
  // without claiming that every local read causes a network request.
  await page.locator('#canvas [data-action="relations"]').click()
  const listed = page.locator('#details .original')
  const ids = await listed.evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')))
  assert.equal(ids.length, 132)
  assert.equal(new Set(ids).size, 132)
  for (const id of reads) {
    const row = page.locator('#details [data-kind="internal"] [data-id="' + id + '"]')
    assert.match(await row.locator('.other-place').innerText(), /会话与编译服务/)
    assert.equal(await page.locator('.edge.summary[data-ids~="' + id + '"]').count(), 0)
  }
}

const browser = await chromium.launch({ channel: 'chrome' })
try {
  for (const [mode, check] of Object.entries({ shared, stress })) {
    const file = join(workspace, mode + '.json')
    const before = readFileSync(file)
    const server = spawn(tkll, ['serve', '--no-open', '--root', workspace, '--graph', file], {
      stdio: ['ignore', 'pipe', 'inherit'],
      env: { ...process.env, HOME: resolve(workspace), XDG_CONFIG_HOME: resolve(workspace, '.config') },
    })
    try {
      const { value: url } = await createInterface({ input: server.stdout })[Symbol.asyncIterator]().next()
      assert.ok(url && /^http:\/\/127\.0\.0\.1:\d+\/$/.test(url))
      const page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1440, height: 900 } })
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      page.setDefaultTimeout(5000)
      await page.goto(url)
      await page.locator('#nodes .node[data-id="area-live"]').waitFor()
      await check(page)
      assert.deepEqual(errors, [])
      await page.close()
    } finally {
      server.kill('SIGINT')
      assert.deepEqual(readFileSync(file), before)
    }
  }
} finally {
  await browser.close()
}
