// Compare the unmodified C4 projection with the isolated label experiment.
// node map/tests/spatial.ts target/latexmk-c4 [new screenshot directory]
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { chromium, type Browser, type Page } from 'playwright'

const [, , workspace, shots] = process.argv
if (!workspace) throw Error('Expected a workspace created by experiments/longitudinal/spatial/spatial.py')
const file = join(workspace, 'shared.json')
const before = readFileSync(file)
if (shots) mkdirSync(shots)
const script = resolve(import.meta.dirname, '../../experiments/longitudinal/spatial/spatial.py')
const server = spawn('python3', [script, workspace, '--serve'], { stdio: ['ignore', 'pipe', 'inherit'] })
let browser: Browser | undefined
try {
  const { value: url } = await createInterface({ input: server.stdout })[Symbol.asyncIterator]().next()
  assert.match(url ?? '', /^http:\/\/127\.0\.0\.1:\d+\/$/)
  browser = await chromium.launch({ channel: 'chrome' })
  const paths = new Map<string, string[]>()
  for (const mode of ['original', 'pilot']) {
    const page: Page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.setDefaultTimeout(5000)
    await page.goto(url + '#' + mode)
    const card = (id: string) => page.locator('#nodes .node[data-id="' + id + '"]')
    const enter = (id: string) =>
      card('area-' + id)
        .locator('.drill')
        .click()
    const home = () => page.locator('[data-action="map"]').click()
    const inspect = async (name: string) => {
      await page.mouse.move(1, 1)
      const canvas = page.locator('#canvas')
      const result = await canvas.evaluate((canvas) => {
        const rects = (selector: string) =>
          [...canvas.querySelectorAll(selector)].map((c) => c.getBoundingClientRect())
        const overlap = (a: DOMRect, b: DOMRect) =>
          a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
        const nodes = rects('.node'),
          labels = rects('.edge-label rect')
        const pairs = labels.flatMap((a, i) => labels.slice(i + 1).filter((b) => overlap(a, b))).length
        const blocked = rects('.offscreen').flatMap((h) => nodes.filter((n) => overlap(h, n))).length
        const view = canvas.getBoundingClientRect()
        const curves = [...canvas.querySelectorAll<SVGPathElement>('.curve')]
        const visible = curves.filter((curve) => {
          const m = curve.getScreenCTM()!,
            length = curve.getTotalLength()
          for (let i = 0; i <= 100; i++) {
            const p = curve.getPointAtLength((i * length) / 100).matrixTransform(m)
            if (p.x > view.left && p.x < view.right && p.y > view.top && p.y < view.bottom) return true
          }
          return false
        })
        return { pairs, blocked, visible: visible.length, routes: curves.map((p) => p.getAttribute('d')!) }
      })
      const { routes, ...counts } = result
      if (mode === 'original') paths.set(name, routes)
      else assert.deepEqual(routes, paths.get(name))
      console.log(mode, name, counts)
      if (shots && ['overview', 'recover'].includes(name))
        await canvas.screenshot({ path: join(shots, mode + '-' + name + '.png') })
      return counts
    }
    await card('area-live').waitFor()
    assert.equal((await inspect('overview')).pairs, mode === 'original' ? 2 : 0)
    const search = page.getByRole('searchbox')
    await search.fill('LastSuccessfulJobID')
    const curves = await page.locator('.edge .curve').evaluateAll((ls) => ls.map((l) => l.getAttribute('d')))
    assert.deepEqual(curves, paths.get('overview'))
    await search.clear()
    await page.locator('.summary[data-ids~="e21"] .edge-label').click()
    const ids = await page
      .locator('#details .original')
      .evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')).sort())
    assert.deepEqual(ids, ['c4d', 'c4n', 'c4w', 'e19', 'e21', 'e25'])
    await page.locator('.original[data-id="e21"]').click()
    assert.match(await page.locator('#details').innerText(), /LastSuccessfulJobID/)
    await enter('live')
    assert.equal((await inspect('live')).pairs, mode === 'original' ? 4 : 0)
    await enter('recover')
    assert.equal((await inspect('recover')).blocked, mode === 'original' ? 2 : 0)
    await card('failed').click()
    await page.locator('#details [data-action="edge"][data-id="e26"]').click()
    assert.match(await page.locator('#details').innerText(), /DownloadLiveResult/)
    await home()
    await enter('live')
    await enter('release')
    await inspect('release')
    assert.equal(await card('bundle').count(), 2)
    await card('pointer').click()
    await page.locator('#details [data-action="edge"][data-id="e27"]').click()
    assert.match(await page.locator('#details').innerText(), /按结果 Success/)
    await home()
    await enter('resources')
    await enter('archives')
    await inspect('archives')
    await home()
    await enter('server')
    await enter('session')
    await card('state').click()
    assert.equal(await page.locator('#details .line').count(), 10)
    await page.locator('#details [data-id=e25]').click()
    assert.match(await page.locator('#details').innerText(), /LatestJobID/)
    assert.deepEqual(errors, [])
    await page.close()
  }
  assert.deepEqual(readFileSync(file), before)
} finally {
  server.kill('SIGINT')
  await browser?.close()
}
