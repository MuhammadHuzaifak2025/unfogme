import { useEffect, useState } from 'react'
import type { Bridge, Status } from '../../shared/types'
import logo from './assets/icon.png'
import { Live } from './Live'
import { Models } from './Models'
import { Settings } from './Settings'

declare global {
  interface Window {
    unfogme: Bridge
  }
}

const PAGES = [
  { id: 'live', label: 'Live', icon: 'M4 10v4M8 6v12M12 3v18M16 8v8M20 11v2' },
  { id: 'models', label: 'Models', icon: 'M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3zm0 9l8-4.5M12 12L4 7.5M12 12v9' },
  { id: 'settings', label: 'Settings', icon: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4' }
] as const

type Page = (typeof PAGES)[number]['id']

export function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [page, setPage] = useState<Page>('live')

  useEffect(() => {
    const unsubscribe = window.unfogme.onStatus(setStatus)
    void window.unfogme.getStatus().then(setStatus)
    return unsubscribe
  }, [])

  if (!status) return null

  const state = status.backend === 'running' ? (status.health?.state ?? 'idle') : status.backend
  const ready = Boolean(status.settings.provider && status.settings.model)

  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <img className="logo" src={logo} alt="" />
          unfogme
        </div>
        <nav>
          {PAGES.map(({ id, label, icon }) => (
            <button key={id} className="nav" aria-current={page === id ? 'page' : undefined} onClick={() => setPage(id)}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={icon} />
              </svg>
              {label}
              {id === 'models' && !ready && <span className="attention" title="No model chosen" />}
            </button>
          ))}
        </nav>
        <div className={`pill ${state}`}>
          <span className="dot" />
          {status.backend === 'running' ? state : `backend ${status.backend}`}
        </div>
      </aside>

      <main>
        {status.error && <p className="notice bad">{status.error}</p>}
        {/* Pages stay mounted, so the transcript and the last answer survive switching. */}
        <div hidden={page !== 'live'}>
          <Live status={status} chooseModel={() => setPage('models')} />
        </div>
        <div hidden={page !== 'models'}>
          <Models status={status} />
        </div>
        <div hidden={page !== 'settings'}>
          <Settings status={status} />
        </div>
      </main>
    </div>
  )
}
