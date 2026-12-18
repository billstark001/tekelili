import { render } from 'preact'
import { batch } from '@preact/signals'
import { mountCanvas, map } from './canvas.js'
import { live, modal, connectEditor } from './editor.js'
import { libraryOpen, detailsOpen, narrow, pathStart, view, layoutBase } from './state.js'
import { localizeDocument, t } from './i18n.js'
import { settingsOpen, readPreferences } from './preferences.js'
import { Settings } from './settings.js'
import { Dialog } from './dialogs.js'
import { Inspector } from './inspector.js'
import { Library, Header, Tools, Message } from './shell.js'

function App() {
  const panels = [libraryOpen.value ? '' : 'hide-library', detailsOpen.value ? '' : 'hide-details'].join(' ')
  return (
    <>
      <Header />
      <main class={panels}>
        <Library />
        <section id="canvas" aria-label={t('mapTitle')}>
          <div id="world" />
          <div id="outside" />
          <Tools />
        </section>
        <Inspector />
      </main>
      {modal.value && <Dialog />}
      {settingsOpen.value && <Settings />}
      <Message />
    </>
  )
}

function keyboard(e: KeyboardEvent) {
  if (modal.value || settingsOpen.value || !live.displayed.value || e.isComposing) return
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    libraryOpen.value = true
    if (narrow()) detailsOpen.value = false
    requestAnimationFrame(() => {
      const input = document.querySelector<HTMLInputElement>('#search')!
      input.focus()
      input.select()
    })
  } else if ((e.target as Element).matches('input,select,textarea')) return
  else if (e.key === 'f') map.fit()
  else if (e.key === 'Escape') {
    if (pathStart.value || view.value.path) map.clearPath()
    else if (narrow()) libraryOpen.value = detailsOpen.value = false
    else if (innerWidth <= 1100) libraryOpen.value = false
  }
}
async function start() {
  await readPreferences()
  localizeDocument()
  connectEditor(map)
  libraryOpen.value = innerWidth > 1100
  detailsOpen.value = !narrow()
  render(<App />, document.body)
  mountCanvas(document.querySelector('#canvas')!, () => live.resume())
  document.addEventListener('keydown', (e) => batch(() => keyboard(e)))
  window.addEventListener('beforeunload', (e) => {
    const kind = modal.value?.kind
    if (layoutBase.value || kind === 'edit' || kind === 'preview') e.preventDefault()
  })
  live.start()
}
void start()
