import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { chromium, type Browser, type Page } from 'playwright'
import type { Source } from '../layout.ts'

export const repo = resolve(import.meta.dirname, '../..')
export const root = mkdtempSync(join(tmpdir(), 'tkll-map-'))
const binary = process.env.TKLL_BIN || join(repo, 'target/debug/tkll')
export function cli(args: string[], batch?: object) {
  return JSON.parse(
    execFileSync(binary, ['--root', root, '--json', ...args], {
      cwd: root,
      encoding: 'utf8',
      input: JSON.stringify(batch),
    }),
  )
}

export async function run(check: (page: Page, url: string) => Promise<void>) {
  mkdirSync(join(root, '.tekelili'))
  const server = spawn(binary, ['serve', '--no-open', '--root', root], {
    cwd: repo,
    env: { ...process.env, HOME: root, XDG_CONFIG_HOME: join(root, '.config') },
  })
  let browser: Browser | undefined
  try {
    await once(server, 'spawn')
    const lines = createInterface({ input: server.stdout })
    const { value: url } = await lines[Symbol.asyncIterator]().next()
    assert.ok(url, server.stderr.read()?.toString() || '地图服务未启动')
    server.stderr.resume()
    browser = await chromium.launch({ channel: 'chrome' })
    const page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1440, height: 900 } })
    page.setDefaultTimeout(5000)
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('request', (r) => {
      if (!r.url().startsWith(url)) errors.push(r.url())
    })
    await check(page, url)
    assert.deepEqual(errors, [])
  } finally {
    server.kill()
    await browser?.close()
    rmSync(root, { recursive: true, force: true })
  }
}
export function checks(): { id: string; source: Source; matches: boolean; at: string }[] {
  return cli(['status', '--candidates']).checks
}
