import { useLayoutEffect, useRef } from 'preact/hooks'
import {
  language,
  languages,
  themes,
  preferences,
  saving,
  settingsOpen,
  settingsError,
  readPreferences,
  setPreference,
} from './preferences.js'
import { t, problem } from './i18n.js'
import { Button, Glyph } from './controls.js'
import { live } from './editor.js'

const languageNames = { en: 'English', 'zh-CN': '简体中文', ja: '日本語' }
export function SettingsButton() {
  return (
    <Button
      action="settings"
      title={t('settings')}
      style={settingsError.value ? 'warn' : 'plain'}
      symbol="settings"
      click={() => (settingsOpen.value = true)}
    />
  )
}
export function Settings() {
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    dialog.current!.showModal()
  }, [])
  const close = () => (settingsOpen.value = false)
  const instance = live.instance.value
  const disabled = !instance || saving.value
  const prefs = preferences.value
  const err = settingsError.value
  return (
    <dialog
      id="settings"
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      aria-labelledby="settings-title"
    >
      <div class="row">
        <h2 id="settings-title">{t('settings')}</h2>
        <button class="plain cancel" aria-label={t('close')} onClick={close}>
          <Glyph name="close" />
        </button>
      </div>
      <div class="setting">
        <label for="language">{t('language')}</label>
        <select
          id="language"
          value={prefs.language ?? 'auto'}
          disabled={disabled}
          onChange={(e) =>
            setPreference(instance!, 'language', e.currentTarget.value as (typeof languages)[number])
          }
        >
          {languages.map((v) => (
            <option value={v} key={v} lang={v === 'auto' ? language.value : v}>
              {v === 'auto' ? t('auto') : languageNames[v]}
            </option>
          ))}
        </select>
        <Button
          action="resetLanguage"
          title={t('resetLanguage')}
          disabled={disabled}
          click={() => setPreference(instance!, 'language', null)}
        >
          {t('reset')}
        </Button>
      </div>
      <div class="setting">
        <label for="theme">{t('theme')}</label>
        <select
          id="theme"
          value={prefs.theme ?? 'system'}
          disabled={disabled}
          onChange={(e) =>
            setPreference(instance!, 'theme', e.currentTarget.value as (typeof themes)[number])
          }
        >
          {themes.map((v) => (
            <option key={v} value={v}>
              {t(v)}
            </option>
          ))}
        </select>
        <Button
          action="resetTheme"
          title={t('resetTheme')}
          disabled={disabled}
          click={() => setPreference(instance!, 'theme', null)}
        >
          {t('reset')}
        </Button>
      </div>
      <p>{t('settingsHelp')}</p>
      {err && (
        <>
          <p class="problem" role="alert">
            {problem(err)} {t('notSaved')}
          </p>
          <button type="button" disabled={saving.value} onClick={readPreferences}>
            {t('readSettings')}
          </button>
        </>
      )}
    </dialog>
  )
}
