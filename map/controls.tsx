import { batch } from '@preact/signals'
import type { ComponentChildren } from 'preact'
import { shapes, type Icon } from './icons.js'

export function Glyph({ name, size = 17 }: { name: Icon; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linejoin="round"
      stroke-linecap="round"
    >
      <path d={shapes[name]} />
    </svg>
  )
}

type Control = {
  action: string
  click: () => void
  title?: string
  id?: string
  symbol?: Icon
  disabled?: boolean
  active?: boolean
  children?: ComponentChildren
  style?: string
}
export function Button({ action, click, title, id, symbol, disabled, active, children, style }: Control) {
  return (
    <button
      type="button"
      data-action={action}
      data-id={id}
      class={[style ?? (symbol && !children ? 'plain' : ''), active ? 'active' : ''].join(' ')}
      title={title}
      aria-label={title}
      disabled={disabled}
      onClick={() => batch(click)}
    >
      {symbol && <Glyph name={symbol} />}
      {children}
    </button>
  )
}
