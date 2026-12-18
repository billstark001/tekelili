// Two services share one user configuration and have independent graph histories.
import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { once } from 'node:events'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { chromium, type Page } from 'playwright'

const binary = process.env.TKLL_BIN || resolve(import.meta.dirname, '../../target/debug/tkll')
const sandbox = mkdtempSync(join(tmpdir(), 'tkll-preferences-'))
const env = { ...process.env, HOME: sandbox, XDG_CONFIG_HOME: join(sandbox, '.config') }
const config = join(
  sandbox,
  process.platform === 'darwin'
    ? 'Library/Application Support/Tekelili/config.json5'
    : '.config/tekelili/config.json5',
)
const servers = new Set<ChildProcess>()
const errors: string[] = []

async function serve(project: string, port = 0) {
  const cwd = join(sandbox, project)
  if (!port) {
    mkdirSync(cwd)
    execFileSync(binary, ['init'], { cwd, env })
    execFileSync(binary, ['apply'], {
      cwd,
      env,
      input: JSON.stringify({
        baseRevision: 0,
        author: 'fixture',
        operations: [{ op: 'create', id: 'entry', item: { type: 'abstraction', name: 'Entry' } }],
      }),
    })
  }
  const child = spawn(binary, ['serve', '--no-open', '--port', String(port)], { cwd, env })
  servers.add(child)
  child.stderr.pipe(process.stderr, { end: false })
  const lines = createInterface({ input: child.stdout })
  const { value: url } = await lines[Symbol.asyncIterator]().next()
  assert.ok(url, 'Expected a local map address')
  return { child, url, graph: join(cwd, '.tekelili', 'graph.json') }
}

async function stop(server: ChildProcess) {
  if (server.exitCode == null && server.signalCode == null) {
    const done = once(server, 'exit')
    server.kill()
    await done
  }
  servers.delete(server)
}

async function appearance(page: Page, language: string, theme: string) {
  await page.waitForFunction(
    ([lang, mode]) => {
      const html = document.documentElement
      return html.lang === lang && html.dataset.theme === mode
    },
    [language, theme],
  )
}

async function change(page: Page, key: 'language' | 'theme', value: string | null, status = 200) {
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith('/api/preferences') && response.request().postDataJSON().key === 'ui.' + key,
  )
  const dialog = page.locator('#settings')
  if (value == null) {
    await dialog
      .locator(key === 'language' ? '[data-action=resetLanguage]' : '[data-action=resetTheme]')
      .click()
  } else {
    await dialog.locator('#' + key).selectOption(value)
  }
  const result = await saved
  assert.equal(result.status(), status)
  await result.finished()
  if (status !== 200) await dialog.locator('.problem').waitFor()
}

const browser = await chromium.launch({ channel: 'chrome' })
async function open(url: string, locale: string, colorScheme: 'light' | 'dark') {
  const page = await browser.newPage({ locale, colorScheme, viewport: { width: 1440, height: 900 } })
  page.setDefaultTimeout(5000)
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('request', (request) => {
    if (!request.url().startsWith(url)) errors.push(request.url())
  })
  await page.goto(url)
  await page.locator('#revision').getByText('r1', { exact: true }).waitFor()
  return page
}
const settings = (page: Page) => page.locator('header [data-action=settings]').click()
const close = (page: Page) => page.locator('#settings .cancel').first().click()

try {
  const a = await serve('a')
  const b = await serve('b')
  assert.notEqual(a.url, b.url)
  const original = readFileSync(a.graph)
  const other = readFileSync(b.graph)
  const page = await open(a.url, 'ja-JP', 'dark')
  const peer = await open(b.url, 'fr-FR', 'light')
  await appearance(page, 'ja', 'dark')
  await appearance(peer, 'en', 'light')

  // Both pages read absent preferences. Concurrent writes affect different keys.
  await Promise.all([settings(page), settings(peer)])
  await Promise.all([change(page, 'language', 'zh-CN'), change(peer, 'theme', 'dark')])
  await close(page)
  await peer.reload()
  await appearance(peer, 'zh-CN', 'dark')

  // Changing the language from a nested settings dialog keeps the active text edit.
  await page.locator('#details [data-action=edit]').click()
  const draft = page.locator('#dialog input[name=first]')
  await draft.fill('変更中 · 临时名称')
  await page.locator('#dialog [data-action=settings]').click()
  await change(page, 'language', 'en')
  await close(page)
  await appearance(page, 'en', 'dark')
  assert.equal(await draft.inputValue(), '変更中 · 临时名称')
  assert.ok(await page.locator('#dialog [type=submit]').isEnabled())

  // A stale writer keeps its local selection but cannot overwrite the saved one.
  const disk = readFileSync(config)
  await settings(peer)
  await change(peer, 'language', 'ja', 409)
  await appearance(peer, 'ja', 'dark')
  assert.deepEqual(readFileSync(config), disk)
  await close(peer)

  // Keep the old document alive. Neither the URL nor r1 identifies this process.
  await peer.locator('#details [data-action=edit]').click()
  const pending = peer.locator('#dialog input[name=first]')
  await pending.fill('編集中')
  const writes: string[] = []
  peer.on('request', (request) => {
    if (/\/api\/(preview|apply|undo)$/.test(request.url())) writes.push(request.url())
  })
  await stop(b.child)
  const restarted = await serve('b', Number(new URL(b.url).port))
  await peer.locator('#dialog .sync-notice').filter({ hasText: '再起動' }).waitFor({ timeout: 12000 })
  assert.equal(await pending.inputValue(), '編集中')
  assert.ok(await peer.locator('#dialog [type=submit]').isDisabled())
  await pending.press('Enter')
  await peer.locator('#dialog form').dispatchEvent('submit')
  await peer.keyboard.press('Escape')
  await peer.locator('header [data-action=reload]').click()
  await peer.locator('#sync').waitFor({ state: 'hidden' })
  assert.deepEqual(writes, [])
  await peer.close()
  const fresh = await open(restarted.url, 'ja-JP', 'light')
  await appearance(fresh, 'en', 'dark')
  await settings(fresh)
  await change(fresh, 'language', null)
  await change(fresh, 'theme', null)
  await appearance(fresh, 'ja', 'light')

  // An invalid edit on disk is reported and survives an attempted UI save.
  writeFileSync(config, '{ ui: {')
  await fresh.reload()
  await fresh.locator('#revision').getByText('r1', { exact: true }).waitFor()
  await settings(fresh)
  await change(fresh, 'theme', 'dark', 422)
  await appearance(fresh, 'ja', 'dark')
  assert.equal(readFileSync(config, 'utf8'), '{ ui: {')
  assert.deepEqual(readFileSync(a.graph), original)
  assert.deepEqual(readFileSync(b.graph), other)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
  await Promise.all([...servers].map(stop))
  rmSync(sandbox, { recursive: true, force: true })
}
