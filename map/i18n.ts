import i18next from 'i18next'
import { effect } from '@preact/signals'
import { messages } from './messages.js'
import { language, theme } from './preferences.js'
import { Failure } from './api.js'

export type Key = keyof typeof messages
const dictionary = (column: number) => ({
  translation: Object.fromEntries(Object.entries(messages).map(([key, row]) => [key, row[column]])),
})
const i18n = i18next.createInstance()
void i18n.init({
  lng: 'en',
  fallbackLng: 'en',
  initAsync: false,
  resources: { en: dictionary(0), 'zh-CN': dictionary(1), ja: dictionary(2) },
  interpolation: { escapeValue: false },
})
export function t(key: Key, params: Record<string, number | string> = {}) {
  return i18n.t(key, { lng: language.value, replace: params })
}
export function localizeDocument() {
  effect(() => {
    document.documentElement.lang = language.value
    document.title = 'Tekelili · ' + t('mapTitle')
    document.documentElement.dataset.theme = theme.value
  })
}
export function diagnostic(code: string) {
  return t(code === 'internal' ? 'internalError' : Object.hasOwn(messages, code) ? (code as Key) : 'error')
}
export function problem(error: unknown) {
  if (!(error instanceof Failure)) return t('error') + ' ' + String(error)
  const message = diagnostic(error.code)
  if (error.code === 'undo_conflict') return message + ' · ' + error.params.id + ' · r' + error.params.revision
  const { at, expected, current } = error.params
  if (typeof at === 'string') return message + ' · ' + at
  if (typeof expected === 'number' && typeof current === 'number')
    return message + ' · r' + expected + ' → r' + current
  const detail = [
    'invalid',
    'storage',
    'invalid_request',
    'preferences_unavailable',
    'preferences_invalid',
  ].includes(error.code)
    ? error.message
    : ''
  return message + (detail ? ' ' + detail : '')
}

// The workspace sends canonical predicate keys. Decoding here is only for
// display. Projection, sorting and exact identity use the canonical strings.
const builtins = new Map<string, Key>([['tkll:contains', 'contains']])
export const isBuiltin = (key: string) => builtins.has(key)
export function predicate(key: string) {
  const message = builtins.get(key)
  if (message) return t(message)
  return key.startsWith('text:') ? key.slice(5) : key
}
