import { useState } from 'react'
import type { SpeechModel, Status } from '../../shared/types'
import { Connectors } from './Connectors'

// Measured on a 4-core laptop CPU (i5-8265U, no GPU) with synthesised technical sentences, clean and
// with noise. Real voices are harder, so treat these as a comparison between models.
const SPEECH: { id: SpeechModel; name: string; speed: string; note: string }[] = [
  { id: 'tiny.en', name: 'Tiny (English)', speed: '~0.7 s', note: 'Fastest, most mistakes. For slow machines.' },
  { id: 'base.en', name: 'Base (English)', speed: '~1.4 s', note: 'Recommended. The best balance for live use.' },
  { id: 'base', name: 'Base (any language)', speed: '~1.4 s', note: 'For other languages. A little less accurate in English.' },
  { id: 'small.en', name: 'Small (English)', speed: '~3.6 s', note: 'Fewest mistakes, but text can lag behind a fast conversation.' }
]

export function Models({ status }: { status: Status }) {
  const [failure, setFailure] = useState<string | null>(null)

  return (
    <>
      <header className="page">
        <h1>Models</h1>
      </header>

      <section className="card">
        <h2>Answers</h2>
        <p className="hint">The tool and model that read your code and write the card.</p>
        <Connectors status={status} />
      </section>

      <section className="card">
        <h2>Listening</h2>
        <p className="hint">
          Whisper turns speech into text on this computer; audio is never uploaded. Technical words from your repository
          are given to it as a hint. Times are per sentence, and a model is downloaded the first time it is used.
        </p>
        <div className="options">
          {SPEECH.map(({ id, name, speed, note }) => (
            <label key={id} className={status.settings.speechModel === id ? 'option selected' : 'option'}>
              <input
                type="radio"
                name="speech"
                checked={status.settings.speechModel === id}
                onChange={async () => setFailure(await window.unfogme.updateSettings({ speechModel: id }))}
              />
              <b>{name}</b>
              <span className="tag">{speed}</span>
              <small>{note}</small>
            </label>
          ))}
        </div>
        {failure && <p className="notice bad">{failure}</p>}
      </section>
    </>
  )
}
