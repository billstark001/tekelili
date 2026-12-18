// After building the map, run node map/tests/zoom-routes.ts [target/latexmk-c4].
import assert from 'node:assert/strict'
import { copyFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from 'playwright'
import { repo, root, run } from './driver.ts'

// Read the rendered SVG, including strokes shared by several original edges.
// A label can have no private path if the entire line is shared.
const snapshot = (page: Page) =>
  page.locator('#edges .edge').evaluateAll((edges) =>
    edges.map((edge) => ({
      ids: (edge.getAttribute('data-id') ?? edge.getAttribute('data-ids') ?? '').split(' '),
      trunk: edge.classList.contains('trunk'),
      d: edge.querySelector('.curve')?.getAttribute('d') ?? '',
    })),
  )
type Snapshot = Awaited<ReturnType<typeof snapshot>>

function pieces(scene: Snapshot) {
  const result = new Map<string, Set<string>>()
  for (const { ids, trunk, d } of scene) {
    if (trunk) assert.ok(ids.length > 1 && d)
    for (const id of ids) {
      assert.ok(id)
      const parts = result.get(id) ?? new Set<string>()
      for (const part of d.split(/(?=M)/)) {
        if (!part) continue
        assert.match(part, /^M[^C]+C/)
        // Opening a card replaces its short, straight stem M a C a b b.
        const pts = part.slice(1).split(/[C ]/)
        if (pts.length === 4 && pts[0] === pts[1] && pts[2] === pts[3]) continue
        assert.ok(!parts.has(part), `${id} 重复绘制同一段`)
        parts.add(part)
      }
      result.set(id, parts)
    }
  }
  for (const [id, parts] of result) assert.ok(parts.size, `${id} 缺少可读路径`)
  return result
}

function compare(coarse: Snapshot, fine: Snapshot, expected: number, noGap: string[]) {
  const before = pieces(coarse)
  const after = pieces(fine)
  assert.equal(before.size, expected)
  let n = 0
  for (const [id, parts] of before) {
    for (const part of parts) {
      // Require all control points in their original order, including the
      // frame-to-interior edges with no gap for a transverse section.
      const expanded = part.replace(/-?[\d.]+(?:e[+-]?\d+)?/gi, (x) => String(Number(x) * 4))
      assert.ok(after.get(id)?.has(expanded), `${id} 缺失原方向的公共段 ${expanded}`)
      n++
    }
  }
  for (const id of noGap) assert.ok(before.has(id), id)
  return { preserved: before.size, segments: n, noGap: noGap.length }
}

async function checkInk(page: Page) {
  const sizes = await page.locator('#edges .curve').evaluateAll((paths) =>
    paths.map((node) => {
      const path = node as SVGPathElement
      const k = path.getScreenCTM()!.a
      const style = getComputedStyle(path)
      return {
        width: parseFloat(style.strokeWidth) * k,
        emphasized: path.closest('.edge')!.matches('.selected,.matched'),
        dashes:
          style.strokeDasharray === 'none'
            ? []
            : style.strokeDasharray.split(',').map((value) => parseFloat(value) * k),
      }
    }),
  )
  assert.ok(sizes.length)
  for (const { width, emphasized, dashes } of sizes) {
    assert.ok(Math.abs(width - (emphasized ? 2.7 : 1.7)) < 0.01)
    if (dashes.length) assert.deepEqual(dashes.map(Math.round), [6, 4])
  }
}

async function pan(page: Page) {
  const point = await page.locator('#canvas').evaluate((canvas) => {
    const { x, y, width, height } = canvas.getBoundingClientRect()
    for (let j = y + 100; j < y + height - 100; j += 25) {
      for (let i = x + 50; i < x + width - 100; i += 25) {
        if (document.elementFromPoint(i, j) === canvas) return { x: i, y: j }
      }
    }
  })
  assert.ok(point)
  const world = page.locator('#world')
  const start = await world.getAttribute('style')
  const paths = await snapshot(page)
  await page.mouse.move(point.x, point.y)
  for (const dx of [32, 0]) {
    await page.mouse.down()
    await page.mouse.move(point.x + dx, point.y, { steps: 3 })
    await page.mouse.up()
    assert.equal((await world.getAttribute('style')) === start, dx === 0)
    assert.deepEqual(await snapshot(page), paths, '平移不改变路径')
  }
}

// Sample the SVG's actual screen geometry. For a click, also check that the
// chosen point is exposed and won't hit a label, card, or overlapping line.
async function visibleStroke(page: Page, selector: string, clickable: boolean) {
  const found = await page.locator(selector).evaluateAll((edges, click) => {
    const box = document.getElementById('canvas')!.getBoundingClientRect()
    for (const edge of edges) {
      if (!click && Number(getComputedStyle(edge).opacity) >= 1) continue
      const path = edge.querySelector<SVGPathElement>('.curve')
      if (!path?.getAttribute('d')) continue
      const matrix = path.getScreenCTM()!
      const length = path.getTotalLength()
      for (let i = 1; i < 64; i++) {
        const { x, y } = path.getPointAtLength((length * i) / 64).matrixTransform(matrix)
        if (x < box.left || x >= box.right || y < box.top || y >= box.bottom) continue
        if (click && document.elementFromPoint(Math.floor(x), Math.floor(y))?.closest('.edge') !== edge)
          continue
        const ids = (edge.getAttribute('data-id') ?? edge.getAttribute('data-ids')!).split(' ')
        return { x, y, ids, index: edge.getAttribute('data-index') }
      }
    }
  }, clickable)
  assert.ok(found, `视口内未找到 ${selector}`)
  return found
}

async function inspect(page: Page) {
  const trunk = await visibleStroke(page, '#edges .edge.trunk', true)
  await page.mouse.click(trunk.x, trunk.y)
  const list = page.locator('#details [data-kind="trunk"] .original')
  await list.first().waitFor()
  assert.deepEqual(
    await list.evaluateAll((rows) => rows.map((r) => r.getAttribute('data-id')).sort()),
    trunk.ids.sort(),
  )
  await page.mouse.move(1, 1)
  const through = await visibleStroke(page, '#edges .edge.through', false)
  const edge = page.locator(`#edges .edge.through[data-index="${through.index}"]`)
  const opacity = () => edge.evaluate((el) => Number(getComputedStyle(el).opacity))
  const faded = await opacity()
  assert.ok(faded < 1)
  const search = page.getByRole('searchbox')
  await search.fill(through.ids[0])
  assert.equal(await opacity(), 1)
  await search.clear()
  assert.equal(await opacity(), faded)
}

await run(async (page, url) => {
  const graph = join(root, '.tekelili/graph.json')
  const level = (n: number) =>
    page.locator(`#level option[value="${n}"]:checked`).waitFor({ state: 'attached' })
  const search = page.getByRole('searchbox')
  const noGap = ['map-load', 'map-open-undo', 'map-submit', 'show-map-search', 'show-map-zoom', 'snapshots']
  for (const c4 of process.argv[2] ? [false, true] : [false]) {
    const input = c4 ? join(process.argv[2], 'shared.json') : join(repo, 'map/tekelili.json')
    const focus = c4 ? ['area-live', 'area-recover', 'failed'] : ['kernel', 'write', 'publish']
    copyFileSync(input, graph)
    const before = readFileSync(graph)
    if (c4) await page.reload()
    else await page.goto(url)
    const scenes: Snapshot[] = []
    const cursor: { x: number; y: number }[] = []
    const deltas = [420, 693]
    const wheel = async (n: number, direction: number) => {
      await page.mouse.move(cursor[n].x, cursor[n].y)
      await page.mouse.wheel(0, deltas[n] * direction)
    }
    for (const [n, id] of focus.entries()) {
      await level(n)
      const card = page.locator(`#nodes .node[data-id="${id}"]`)
      await card.waitFor()
      const initial = await snapshot(page)
      scenes.push(initial)
      await card.click()
      assert.deepEqual(await snapshot(page), initial, '选择单位置概念不改变路径')
      await search.fill(c4 ? 'e21' : 'dispatch')
      await checkInk(page)
      assert.deepEqual(await snapshot(page), initial, '查询不改变路径')
      await search.clear()
      if (n === 1) await inspect(page)
      assert.deepEqual(await snapshot(page), initial)
      await pan(page)
      if (n < 2) {
        const box = await card.boundingBox()
        assert.ok(box)
        // Aim into the lower part of the kernel, where the write card opens above the legend.
        cursor.push({ x: box.x + box.width / 2, y: box.y + box.height * (id === 'kernel' ? 0.8 : 0.5) })
        await wheel(n, -1)
      }
    }
    for (const n of [1, 0]) {
      await wheel(n, 1)
      await level(n)
      assert.deepEqual(await snapshot(page), scenes[n], `缩回第 ${n} 层时恢复相同路径`)
    }
    assert.deepEqual(readFileSync(graph), before)
    console.log(input, {
      '0→1': compare(scenes[0], scenes[1], c4 ? 30 : 26, []),
      '1→2': compare(scenes[1], scenes[2], c4 ? 57 : 35, c4 ? [] : noGap),
    })
  }
})
