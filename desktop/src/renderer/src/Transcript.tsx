import { useEffect, useRef, useState } from 'react'
import type { Segment } from '../../shared/types'
import { applyTranscript, recent } from './transcript-state'

export function Transcript() {
  const [segments, setSegments] = useState<Segment[]>([])
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const unsubscribe = window.unfogme.onTranscript((event) => setSegments((s) => applyTranscript(s, event)))
    void window.unfogme.getTranscript().then((loaded) =>
      setSegments((current) =>
        loaded.reduce((s, data) => applyTranscript(s, { type: 'transcript.segment', data }), current)
      )
    )
    const timer = setInterval(() => setSegments((s) => recent(s, Date.now() / 1000)), 2_000)
    return () => {
      unsubscribe()
      clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    // Braces matter: newer Chromium returns a Promise here, which React would call as cleanup.
    end.current?.scrollIntoView({ block: 'end' })
  }, [segments])

  return (
    <section className="transcript" aria-live="polite">
      {segments.length === 0 && <p className="hint">Nothing heard in the last 90 seconds.</p>}
      {segments.map((segment) => (
        <p key={segment.id} className={segment.speaker}>
          <b>{segment.speaker === 'YOU' ? 'You' : 'Colleague'}</b> {segment.text}
        </p>
      ))}
      <div ref={end} />
    </section>
  )
}
