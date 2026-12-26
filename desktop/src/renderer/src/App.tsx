import { useEffect, useState } from 'react'
import type { Bridge, SessionAction, Status } from '../../shared/types'
import { Ask } from './Ask'
import { Connectors } from './Connectors'
import { Settings } from './Settings'
import { Transcript } from './Transcript'

declare global {
  interface Window {
    unfogme: Bridge
  }
}

const LABELS: Record<string, string> = {
  audio: 'Audio capture',
  stt: 'Speech to text',
  rg: 'ripgrep',
  git: 'git'
}

export function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const unsubscribe = window.unfogme.onStatus(setStatus)
    void window.unfogme.getStatus().then(setStatus)
    return unsubscribe
  }, [])

  if (!status) return null

  const run = async (action: SessionAction) => {
    setBusy(true)
    setFailure(await window.unfogme.session(action))
    setBusy(false)
  }

  const state = status.health?.state ?? 'idle'
  const listening = state === 'listening' || state === 'degraded'
  const components = Object.entries(status.health?.components ?? {})
  const loadingModel = status.health?.components.stt?.status === 'loading'

  return (
    <main>
      <header>
        <h1>unfogme</h1>
        <span className={`badge ${status.backend === 'running' ? state : status.backend}`}>
          {status.backend === 'running' ? state : `backend ${status.backend}`}
        </span>
      </header>
      {status.error && <p className="error">{status.error}</p>}
      {failure && <p className="error">{failure}</p>}

      {!status.consented ? (
        <section className="consent">
          <h2>Before you listen</h2>
          <p>
            unfogme transcribes your microphone and your computer&apos;s sound on this machine. Audio and transcript
            stay in memory and are not saved. Where the law or your company policy requires it, tell the other
            participants before you start.
          </p>
          <button onClick={() => void window.unfogme.acceptConsent()}>I understand</button>
        </section>
      ) : (
        <>
          <nav>
            {listening ? (
              <button disabled={busy} onClick={() => void run('pause')}>
                Pause
              </button>
            ) : (
              <button disabled={busy || status.backend !== 'running'} onClick={() => void run('start')}>
                {state === 'paused' ? 'Resume' : 'Start listening'}
              </button>
            )}
            <button disabled={busy || state === 'idle'} onClick={() => void run('stop')}>
              Stop
            </button>
            <button disabled={status.backend !== 'running'} onClick={() => void run('clear')}>
              Clear
            </button>
          </nav>
          {loadingModel && <p className="hint">Loading the speech model. The first run downloads about 150 MB.</p>}
          <Transcript />
        </>
      )}

      <h2>Model</h2>
      <Connectors status={status} />
      <h2>Ask</h2>
      <Ask repoPath={status.settings.repoPath} />
      <h2>Settings</h2>
      <Settings status={status} />

      <ul>
        {components.map(([name, component]) => (
          <li key={name}>
            <span>{LABELS[name] ?? name}</span>
            <span className={component.status}>{component.status.replace('_', ' ')}</span>
            {(name === 'audio' || component.status === 'error') && component.detail && (
              <small>{component.detail}</small>
            )}
          </li>
        ))}
      </ul>
    </main>
  )
}
