import { type KeyboardEvent, useState } from 'react'
import { toAccelerator } from '../../shared/accelerator'
import type { MouseButton, Status } from '../../shared/types'

export function Settings({ status }: { status: Status }) {
  const { settings } = status
  const [recording, setRecording] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const save = async (change: Parameters<typeof window.unfogme.updateSettings>[0]) =>
    setFailure(await window.unfogme.updateSettings(change))

  const record = (event: KeyboardEvent) => {
    if (!recording) return
    event.preventDefault()
    if (event.code === 'Escape') return setRecording(false)
    const accelerator = toAccelerator(event)
    if (!accelerator) return // still holding only modifiers
    setRecording(false)
    void save({ hotkey: accelerator })
  }

  return (
    <section className="settings">
      <p className="row">
        <span className="grow">Show card</span>
        <button onClick={() => setRecording(true)} onKeyDown={record} onBlur={() => setRecording(false)}>
          {recording ? 'Press the keys… (Esc to cancel)' : settings.hotkey}
        </button>
      </p>
      <p className="row">
        <label className="grow" htmlFor="mouse">
          Mouse button
        </label>
        <select
          id="mouse"
          value={settings.mouseButton ?? ''}
          onChange={(e) => void save({ mouseButton: (e.target.value || null) as MouseButton })}
        >
          <option value="">None</option>
          <option value="x1">Side button, back</option>
          <option value="x2">Side button, forward</option>
        </select>
      </p>
      <p className="row">
        <label className="grow" htmlFor="warm">
          Prepare cards while listening
          <small className="hint">
            When a new technical topic comes up, sends that part of the transcript and matching code to the chosen model
            without being asked. At most once a minute.
          </small>
        </label>
        <input
          id="warm"
          type="checkbox"
          checked={settings.warmEnabled}
          onChange={(e) => void save({ warmEnabled: e.target.checked })}
        />
      </p>
      {(failure ?? status.triggerError) && <p className="error">{failure ?? status.triggerError}</p>}
      {status.preparedTopic && <p className="hint">Last prepared: {status.preparedTopic}</p>}
    </section>
  )
}
