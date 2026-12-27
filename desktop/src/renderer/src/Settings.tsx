import { type KeyboardEvent, useState } from 'react'
import { toAccelerator } from '../../shared/accelerator'
import type { HotkeySetting, MouseButton, Status } from '../../shared/types'

const CHECKS: Record<string, string> = { audio: 'Audio capture', stt: 'Speech to text', rg: 'ripgrep', git: 'git' }

const SHORTCUTS: { name: HotkeySetting; label: string; hint?: string; optional: boolean }[] = [
  { name: 'hotkey', label: 'Ask and show the card', optional: false },
  { name: 'recordHotkey', label: 'Start or pause listening', optional: true },
  { name: 'stopHotkey', label: 'Stop listening', hint: 'Also clears the transcript.', optional: true }
]

export function Settings({ status }: { status: Status }) {
  const { settings } = status
  const [recording, setRecording] = useState<HotkeySetting | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  const save = async (change: Parameters<typeof window.unfogme.updateSettings>[0]) =>
    setFailure(await window.unfogme.updateSettings(change))

  const record = (name: HotkeySetting) => (event: KeyboardEvent) => {
    if (recording !== name) return
    event.preventDefault()
    if (event.code === 'Escape') return setRecording(null)
    const accelerator = toAccelerator(event)
    if (!accelerator) return // still holding only modifiers
    setRecording(null)
    void save({ [name]: accelerator })
  }

  return (
    <>
      <header className="page">
        <h1>Settings</h1>
      </header>
      {(failure ?? status.triggerError) && <p className="notice bad">{failure ?? status.triggerError}</p>}

      <section className="card">
        <h2>Shortcuts</h2>
        <p className="hint">These work while any window has focus.</p>
        {SHORTCUTS.map(({ name, label, hint, optional }) => (
          <div className="field" key={name}>
            <span>
              {label}
              {hint && <small className="hint">{hint}</small>}
            </span>
            <span className="actions">
              <button
                onClick={() => setRecording(name)}
                onKeyDown={record(name)}
                onBlur={() => setRecording(null)}
              >
                {recording === name ? 'Press the keys… (Esc to cancel)' : (settings[name] ?? 'Off')}
              </button>
              {optional && settings[name] && <button onClick={() => void save({ [name]: null })}>Turn off</button>}
            </span>
          </div>
        ))}
        <div className="field">
          <label htmlFor="mouse">Mouse button</label>
          <select
            id="mouse"
            value={settings.mouseButton ?? ''}
            onChange={(e) => void save({ mouseButton: (e.target.value || null) as MouseButton })}
          >
            <option value="">None</option>
            <option value="x1">Side button, back</option>
            <option value="x2">Side button, forward</option>
          </select>
        </div>
      </section>

      <section className="card">
        <h2>Background preparation</h2>
        <div className="field">
          <label htmlFor="warm">
            Prepare cards while listening
            <small className="hint">
              When a new technical topic comes up, sends that part of the transcript and matching code to the chosen
              model without being asked. At most once a minute.
            </small>
          </label>
          <input
            id="warm"
            type="checkbox"
            className="switch"
            checked={settings.warmEnabled}
            onChange={(e) => void save({ warmEnabled: e.target.checked })}
          />
        </div>
        {status.preparedTopic && <p className="hint">Last prepared: {status.preparedTopic}</p>}
      </section>

      <section className="card">
        <h2>System check</h2>
        {Object.entries(status.health?.components ?? {}).map(([name, component]) => (
          <div className="field" key={name}>
            <span>{CHECKS[name] ?? name}</span>
            <span className={`tag ${component.status}`}>{component.status.replace('_', ' ')}</span>
          </div>
        ))}
      </section>
    </>
  )
}
