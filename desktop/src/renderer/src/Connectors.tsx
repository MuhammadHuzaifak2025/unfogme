import { useCallback, useEffect, useState } from 'react'
import type { Connector, ModelList, Status } from '../../shared/types'

function state(connector: Connector): string {
  if (!connector.installed) return 'not installed'
  if (!connector.supported) return 'not supported yet'
  if (connector.signed_in === false) return 'not signed in'
  return [connector.signed_in ? 'signed in' : 'installed', connector.detail].filter(Boolean).join(' · ')
}

const title = (effort: string) => (effort === 'xhigh' ? 'Extra high' : effort[0].toUpperCase() + effort.slice(1))

export function Connectors({ status }: { status: Status }) {
  const { provider, model, effort } = status.settings
  const [connectors, setConnectors] = useState<Connector[] | null>(null)
  const [models, setModels] = useState<(ModelList & { provider: string }) | null>(null)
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
    void window.unfogme.models(provider).then((list) => setModels({ provider, ...list }))
  }, [provider, status.backend, connectors])

  const save = async (change: { provider?: string; model?: string; effort?: string | null }) =>
    setFailure(await window.unfogme.updateSettings(change))

  if (!connectors) return <p className="hint">Looking for installed tools…</p>

  const list = models?.provider === provider ? models.models : []
  const efforts = (models?.provider === provider && model && models.efforts[model]) || []
  // Claude Code has no "unset": low is what runs when nothing is picked.
  const chosenEffort = effort ?? (provider === 'claude' ? 'low' : null)

  return (
    <>
      <div className="options">
        {connectors.map((connector) => {
          const usable = connector.installed && connector.supported
          const selected = provider === connector.id
          return (
            <div key={connector.id} className={['option', selected && 'selected', !usable && 'off'].filter(Boolean).join(' ')}>
              <input
                type="radio"
                name="connector"
                id={`connector-${connector.id}`}
                disabled={!usable}
                checked={selected}
                onChange={() => void save({ provider: connector.id })}
              />
              <label htmlFor={`connector-${connector.id}`}>
                <b>{connector.label}</b>
              </label>
              <span className="tag">{state(connector)}</span>
              <small>{connector.note}</small>
              {usable && (
                <button
                  className="small"
                  onClick={async () => setFailure(await window.unfogme.signIn(connector.id))}
                  title="Opens the tool's own sign-in in a terminal"
                >
                  {connector.signed_in ? 'Change account' : 'Sign in'}
                </button>
              )}
            </div>
          )
        })}
      </div>

      {provider && (
        <div className="field">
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
        </div>
      )}

      {model && (
        <div className="field">
          <span>Reasoning effort</span>
          {efforts.length ? (
            <div className="segmented" role="radiogroup" aria-label="Reasoning effort">
              {provider !== 'claude' && (
                <button role="radio" aria-checked={chosenEffort === null} onClick={() => void save({ effort: null })}>
                  Default
                </button>
              )}
              {efforts.map((level) => (
                <button key={level} role="radio" aria-checked={chosenEffort === level} onClick={() => void save({ effort: level })}>
                  {title(level)}
                </button>
              ))}
            </div>
          ) : (
            <span className="hint">This model has no effort levels.</span>
          )}
        </div>
      )}
      {model && efforts.length > 0 && (
        <p className="hint">Higher effort thinks longer before answering. Low is the one that fits a live call.</p>
      )}

      <button className="small" onClick={() => void refresh()}>
        Refresh tools
      </button>
      {failure && <p className="notice bad">{failure}</p>}
    </>
  )
}
