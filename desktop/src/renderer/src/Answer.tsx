import { useState } from 'react'
import type { ShareResult } from '../../shared/types'
import { Diagram } from './Diagram'
import type { QueryState } from './query-state'

function Ref({ value, verified }: { value: string; verified: boolean }) {
  if (!verified) {
    return (
      <span className="ref" title="This line was not in the code sent to the model">
        {value}?
      </span>
    )
  }
  return (
    <button className="ref link" title={`Open ${value} in VS Code`} onClick={() => void window.unfogme.openRef(value)}>
      {value}
    </button>
  )
}

function Share({ queryId }: { queryId: string }) {
  const [saving, setSaving] = useState(false)
  const [result, setResult] = useState<ShareResult | null>(null)
  const share = async () => {
    setSaving(true)
    setResult(await window.unfogme.share(queryId))
    setSaving(false)
  }
  return (
    <p className="share">
      <button
        disabled={saving}
        title="Save this card and its code as a Markdown file. The transcript is not included."
        onClick={() => void share()}
      >
        Share
      </button>
      {result?.path && (
        <span className="hint" title={result.path}>
          Saved {result.path.split(/[\\/]/).pop()}
        </span>
      )}
      {result?.error && <span className="error">{result.error}</span>}
    </p>
  )
}

/** One question's progress and card. Used by the overlay and the control window. */
export function Answer({ query }: { query: QueryState }) {
  const { shown, partial } = query
  const card = shown?.card
  return (
    <>
      {query.stage === 'searching' && <p className="hint">Listening back…</p>}
      {query.stage === 'answering' && !partial && (
        <p className="hint">{shown ? 'Prepared earlier. Updating…' : 'Found code. Waiting for the model…'}</p>
      )}
      {query.message && <p className="notice bad error">{query.message}</p>}
      {partial && <p className="answer">{partial}</p>}

      {card && (
        <article className={shown.cached ? 'answer-card cached' : 'answer-card'}>
          {shown.stale && <p className="stale">The code has changed since this was prepared.</p>}
          <h2>{card.topic}</h2>
          <p className="answer">{card.direct_answer}</p>
          <ul className="refs">
            {card.implemented.map((item) => (
              <li key={item.ref + item.summary} className="done">
                <span>{item.summary}</span>
                <Ref value={item.ref} verified={item.verified} />
              </li>
            ))}
            {card.not_implemented.map((item) => (
              <li key={item.summary} className="todo">
                <span>{item.summary}</span>
              </li>
            ))}
          </ul>
          <Diagram source={card.mermaid_diagram} />
          <p className="ask">
            <span>
              <b>Ask:</b> {card.clarifying_question}
            </span>
            <button onClick={() => void window.unfogme.copy(card.clarifying_question)}>Copy</button>
          </p>
          <Share key={shown.query_id} queryId={shown.query_id} />
          <small className="hint">
            {shown.cached ? `Prepared ${shown.age_s} s ago` : `${(shown.latency_ms / 1000).toFixed(1)} s`}
          </small>
        </article>
      )}

      {!card && query.hits.length > 0 && (
        <ul className="refs">
          {query.hits.map((hit) => (
            <li key={`${hit.path}:${hit.line}`}>
              <span>{hit.symbol ?? 'match'}</span>
              <Ref value={`${hit.path}:${hit.line}`} verified />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
