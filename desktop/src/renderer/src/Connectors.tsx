import { useCallback, useEffect, useState } from 'react'
import type { Connector, Status } from '../../shared/types'

function state(connector: Connector): string {
  if (!connector.installed) return 'not installed'
  if (!connector.supported) return 'installed, not supported yet'
  if (connector.signed_in === false) return 'not signed in'
  return [connector.signed_in ? 'signed in' : 'installed', connector.detail].filter(Boolean).join(', ')
}

export function Connectors({ status }: { status: Status }) {
  const { provider, model } = status.settings
  const [connectors, setConnectors] = useState<Connector[] | null>(null)
  const [models, setModels] = useState<{ provider: string; list: string[] } | null>(null)
  const [failure, setFailure] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setConnectors(null)
    setConnectors(await window.unfogme.connectors())
  }, [])

  useEffect(() => {
    if (status.backend === 'running') void refresh()
  }, [status.backend, refresh])

  useEffect(() => {
    if (!provider || status.backend !== 'running') return
    void window.unfogme.models(provider).then((list) => setModels({ provider, list }))
  }, [provider, status.backend, connectors])

  const save = async (change: { provider?: string; model?: string }) =>
    setFailure(await window.unfogme.updateSettings(change))

  if (!connectors) return <p className="hint">Looking for installed tools…</p>

  const list = models?.provider === provider ? models.list : []

  return (
    <section>
      {!(provider && model) && (
        <p className="stale">Choose a tool and a model to get answers. Nothing is sent until you do.</p>
      )}
      {connectors.map((connector) => {
        const usable = connector.installed && connector.supported
        const selected = provider === connector.id
        return (
          <div key={connector.id} className={usable ? 'connector' : 'connector unavailable'}>
            <p className="row">
              <label className="grow">
                <input
                  type="radio"
                  name="connector"
                  disabled={!usable}
                  checked={selected}
                  onChange={() => void save({ provider: connector.id })}
                />{' '}
                <b>{connector.label}</b> <span className="hint">{state(connector)}</span>
              </label>
              {usable && (
                <button
                  onClick={async () => setFailure(await window.unfogme.signIn(connector.id))}
                  title="Opens the tool's own sign-in in a terminal"
                >
                  {connector.signed_in ? 'Change account' : 'Sign in'}
                </button>
              )}
            </p>
            {connector.note && <p className="hint">{connector.note}</p>}
            {selected && usable && (
              <p className="row">
                <label htmlFor="model">Model</label>
                <select id="model" value={model ?? ''} onChange={(e) => void save({ model: e.target.value })}>
                  <option value="" disabled>
                    {list.length ? 'Choose a model…' : 'Loading models…'}
                  </option>
                  {model && !list.includes(model) && <option value={model}>{model}</option>}
                  {list.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </p>
            )}
          </div>
        )
      })}
      <button onClick={() => void refresh()}>Refresh</button>
      {failure && <p className="error">{failure}</p>}
    </section>
  )
}
