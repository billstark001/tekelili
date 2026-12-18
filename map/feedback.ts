import { signal } from '@preact/signals'
import type { Key } from './i18n.js'
type Feedback = { key: Key } | { error: unknown } | { revision: number; current: number }
export const toast = signal<Feedback | null>(null)
let timer: ReturnType<typeof setTimeout>
export function notify(message: Feedback) {
  toast.value = message
  clearTimeout(timer)
  timer = setTimeout(() => {
    toast.value = null
  }, 4300)
}
