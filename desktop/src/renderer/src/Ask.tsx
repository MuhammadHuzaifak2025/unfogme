import { type FormEvent, useEffect, useState } from 'react'
import { Answer } from './Answer'
import { applyQuery, idle, type QueryState, searching } from './query-state'

export function Ask({ repoPath }: { repoPath: string | null }) {
  const [question, setQuestion] = useState('')
  const [query, setQuery] = useState<QueryState>(idle)

  useEffect(() => window.unfogme.onQuery((event) => setQuery((q) => applyQuery(q, event))), [])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setQuery(searching)
    const failure = await window.unfogme.ask(question.trim())
    if (failure) setQuery({ ...idle, stage: 'failed', message: failure })
  }

  return (
    <section>
      <p className="row">
        <span className="grow">{repoPath ?? 'No repository chosen'}</span>
        <button onClick={() => void window.unfogme.chooseRepo()}>{repoPath ? 'Change' : 'Choose repository'}</button>
      </p>
      <form onSubmit={(event) => void submit(event)}>
        <input
          value={question}
          maxLength={500}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Type a question, or leave empty to use what was just said"
          aria-label="Question"
        />
        <button disabled={!repoPath}>Ask</button>
      </form>
      <Answer query={query} />
    </section>
  )
}
