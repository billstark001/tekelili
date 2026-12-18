import { batch, computed, signal } from '@preact/signals'
import { api, Failure } from './api.js'

export const languages = ['auto', 'en', 'zh-CN', 'ja'] as const
export const themes = ['system', 'light', 'dark'] as const
type Prefs = { language: (typeof languages)[number] | null; theme: (typeof themes)[number] | null }

export const settingsOpen = signal(false)
export const preferences = signal<Prefs>({ language: null, theme: null })
export const saving = signal(false)
export const settingsError = signal<Failure | null>(null)
const browser = signal(navigator.languages)
const media = matchMedia('(prefers-color-scheme: dark)')
const prefersDark = signal(media.matches)
media.addEventListener('change', (event) => (prefersDark.value = event.matches))
window.addEventListener('languagechange', () => (browser.value = navigator.languages))
export const theme = computed(() => {
  const choice = preferences.value.theme
  return !choice || choice === 'system' ? (prefersDark.value ? 'dark' : 'light') : choice
})
export const language = computed(() => {
  const choice = preferences.value.language
  if (choice && choice !== 'auto') return choice
  for (const locale of browser.value) {
    const code = locale.toLowerCase().split('-')[0]
    if (code === 'zh') return 'zh-CN'
    if (code === 'en' || code === 'ja') return code
  }
  return 'en'
})

// The visible choice may be local to this page if a save was rejected.
// Never use it as the next expected disk value.
let disk = preferences.value
const unsaved = new Map<keyof Prefs, Failure>()
export async function readPreferences() {
  if (saving.value) return
  saving.value = true
  try {
    disk = await api<Prefs>('preferences')
    unsaved.clear()
    preferences.value = disk
    settingsError.value = null
  } catch (err) {
    settingsError.value = err instanceof Failure ? err : new Failure('preferences_unavailable')
  } finally {
    saving.value = false
  }
}
export async function setPreference<K extends keyof Prefs>(instance: string, key: K, value: Prefs[K]) {
  if (saving.value) return
  batch(() => {
    preferences.value = { ...preferences.value, [key]: value }
    saving.value = true
  })
  try {
    const expected = disk
    disk = await api<Prefs>('preferences', { key: 'ui.' + key, expected: disk[key], value }, { instance })
    unsaved.delete(key)
    const other = key === 'language' ? 'theme' : 'language'
    if (unsaved.has(other)) {
      disk = { ...disk, [other]: expected[other] }
      preferences.value = { ...preferences.value, [key]: disk[key] }
    } else {
      preferences.value = disk
    }
  } catch (err) {
    unsaved.set(key, err instanceof Failure ? err : new Failure('preferences_unavailable'))
  } finally {
    settingsError.value = unsaved.values().next().value ?? null
    saving.value = false
  }
}
