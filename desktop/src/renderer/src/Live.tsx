import { useEffect, useState } from 'react'
import type { Levels, SessionAction, Status } from '../../shared/types'
import { Ask } from './Ask'
import { Transcript } from './Transcript'

function Meter({ label, level, active, device }: { label: string; level: number; active: boolean; device: string }) {
  // A square root makes quiet speech visible.
  const width = active ? Math.min(100, Math.sqrt(level) * 130) : 0
  return (
    <div className="meter" title={device}>
      <span>{label}</span>
      <div className="track">
        <div className="fill" style={{ width: `${width}%` }} />
      </div>
      <small>{device}</small>
    </div>
  )
}

export function Live({ status, chooseModel }: { status: Status; chooseModel: () => void }) {
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [levels, setLevels] = useState<Levels>({ you: 0, peer: 0 })

  useEffect(() => window.unfogme.onLevels(setLevels), [])

  const run = async (action: SessionAction) => {
    setBusy(true)
    setFailure(await window.unfogme.session(action))
    setBusy(false)
  }

  const state = status.health?.state ?? 'idle'
  const listening = state === 'listening' || state === 'degraded'
  const running = status.backend === 'running'
  const audio = status.health?.components.audio
  const stt = status.health?.components.stt
  // "Mic: name\nColleague: name" while listening.
  const [mic = 'Not listening', system = 'Not listening'] =
    audio?.status === 'ready' ? (audio.detail ?? '').split('\n').map((line) => line.replace(/^\w+: /, '')) : []

  if (!status.consented) {
    return (
      <section className="card consent">
        <h2>Before you listen</h2>
        <p>
          unfogme transcribes your microphone and your computer&apos;s sound on this machine. Audio and transcript stay
          in memory and are not saved. When you ask a question, the text heard in the last 90 seconds and matching code
          from your repository are sent to the AI provider of the model you chose. If you turn on &quot;prepare
          cards&quot; (off by default), this also happens on its own while you listen. Where the law or your company
          policy requires it, tell the other participants before you start.
        </p>
        <button className="primary" onClick={() => void window.unfogme.acceptConsent()}>
          I understand
        </button>
      </section>
    )
  }

  return (
    <>
      <header className="page">
        <h1>Live</h1>
        <div className="actions">
          {listening ? (
            <button className="primary" disabled={busy} onClick={() => void run('pause')}>
              Pause
            </button>
          ) : (
            <button className="primary" disabled={busy || !running} onClick={() => void run('start')}>
              {state === 'paused' ? 'Resume' : 'Start listening'}
            </button>
          )}
          <button disabled={busy || state === 'idle'} onClick={() => void run('stop')}>
            Stop
          </button>
          <button disabled={!running} onClick={() => void run('clear')}>
            Clear
          </button>
        </div>
      </header>

      {!(status.settings.provider && status.settings.model) && (
        <p className="notice warn">
          No model chosen, so nothing can be answered yet.
          <button onClick={chooseModel}>Choose a model</button>
        </p>
      )}
      {failure && <p className="notice bad">{failure}</p>}
      {audio?.status === 'error' && <p className="notice bad">{audio.detail}</p>}
      {stt?.status === 'loading' && (
        <p className="notice">Loading the speech model. The first use of a model downloads it.</p>
      )}
      {stt?.status === 'error' && <p className="notice bad">{stt.detail}</p>}

      <section className="card">
        <Meter label="Mic" level={levels.you} active={listening} device={mic} />
        <Meter label="Call audio" level={levels.peer} active={listening} device={system} />
        <Transcript />
      </section>

      <section className="card">
        <h2>Ask</h2>
        <Ask repoPath={status.settings.repoPath} />
      </section>
    </>
  )
}
