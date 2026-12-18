import { useState } from 'preact/hooks'
import { type Check, type Snapshot, type Excerpt } from './api.js'
import { type Source } from './layout.js'
import { diagnostic, t } from './i18n.js'
import { checks } from './state.js'
import { notify } from './feedback.js'
import { live, source, failure, modal } from './editor.js'
import { Glyph } from './controls.js'

export function Copy({ value }: { value: string }) {
  const [copied, set] = useState(false)
  return (
    <button
      class="plain"
      type="button"
      title={t(copied ? 'copied' : 'copy')}
      aria-label={t(copied ? 'copied' : 'copy')}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          set(true)
          window.setTimeout(() => set(false), 1400)
        } catch (err) {
          if (modal.value) failure.value = err
          else notify({ error: err })
        }
      }}
    >
      <Glyph name={copied ? 'check' : 'copy'} size={14} />
    </button>
  )
}
const original = (base: Snapshot, c: Check) => base.items[c.id].sources![c.sourceIndex]
const weak = (ref: Source) => ref.start !== undefined && !ref.context_sha256
export function Status({ check }: { check: Check }) {
  const mark = check.status
  return (
    <span class={'status ' + (mark === 'mismatch' ? 'danger' : mark === 'excerpt' ? 'warn' : '')}>
      <Glyph name={mark === 'matched' ? 'check' : 'warning'} size={13} />
      {t(mark)}
      {weak(original(live.displayed.value!, check)) && <span class="muted"> · {t('weak')}</span>}
    </span>
  )
}
export function Evidence({ id }: { id: string }) {
  const data = live.displayed.value!
  return (
    <>
      {checks(id).map((c) => (
        <button
          key={c.sourceIndex}
          class="ref"
          data-action="source"
          data-id={id}
          data-index={c.sourceIndex}
          onClick={() => source(c)}
        >
          <span class="row">
            <Glyph name={original(data, c).path.toLowerCase().endsWith('.md') ? 'file' : 'code'} size={15} />
            <code>{c.at}</code>
            <Glyph name="next" size={14} />
          </span>
          <Status check={c} />
        </button>
      ))}
    </>
  )
}
function Highlight({ line, range }: { line: string; range?: [number, number] }) {
  if (!range) return <>{line}</>
  const [a, b] = range
  const chars = Array.from(line)
  return (
    <>
      {chars.slice(0, a - 1).join('')}
      <mark>{chars.slice(a - 1, b).join('')}</mark>
      {chars.slice(b).join('')}
    </>
  )
}
export function SourceView({ base, check, excerpt }: { base: Snapshot; check: Check; excerpt?: Excerpt }) {
  const ref = original(base, check)
  const issue = check.problemCode ?? check.warningCode
  return (
    <>
      {issue && <p class="warn">{diagnostic(issue)}</p>}
      {check.status === 'mismatch' ? (
        <>
          <p>{t('unavailable')}</p>
          {check.candidateAt ? (
            <p>{t('candidate', { at: check.candidateAt })}</p>
          ) : (
            check.reasonCode && <p>{diagnostic(check.reasonCode)}</p>
          )}
        </>
      ) : excerpt ? (
        <>
          <p>
            {t(excerpt.excerptOnly ? 'excerptHelp' : 'verified')} · r{base.revision} · {check.id}
          </p>
          <pre>
            {excerpt.lines.map((line, i) => {
              const n = i + excerpt.first,
                active = n >= excerpt.start && n <= excerpt.end
              return (
                <div key={n} class={active ? 'range' : ''}>
                  <span>{n}</span>
                  <Highlight line={line} range={active ? excerpt.columns : undefined} />
                </div>
              )
            })}
          </pre>
          {excerpt.truncated && <p>{t('truncated')}</p>}
        </>
      ) : (
        !failure.value && <p>{t('verify')}</p>
      )}
      {weak(ref) && <p>{t('weakHelp')}</p>}
      <details class="hashes">
        <summary>
          {t('hash')} · {ref.sha256.slice(0, 12)}…
        </summary>
        {(['sha256', 'file_sha256', 'context_sha256'] as const).map(
          (key) =>
            ref[key] && (
              <div class="row" key={key}>
                <code>
                  {key} {ref[key]}
                </code>
                <Copy value={ref[key]} />
              </div>
            ),
        )}
      </details>
    </>
  )
}
