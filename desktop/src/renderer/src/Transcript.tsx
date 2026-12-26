import { useEffect, useRef, useState } from 'react'
import type { Segment } from '../../shared/types'
import { applyTranscript, recent } from './transcript-state'

export function Transcript() {
  const [segments, setSegments] = useState<Segment[]>([])
  const box = useRef<HTMLElement>(null)
  /** False while the user is reading older lines. */
  const following = useRef(true)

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

  // Moves only the transcript box. scrollIntoView would also drag the whole window back to it.
  useEffect(() => {
    if (following.current && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [segments])

  const onScroll = () => {
    const { scrollTop, scrollHeight, clientHeight } = box.current!
    following.current = scrollHeight - scrollTop - clientHeight < 24
  }

  return (
    <section ref={box} onScroll={onScroll} className="transcript" aria-live="polite">
      {segments.length === 0 && <p className="hint">Nothing heard in the last 90 seconds.</p>}
      {segments.map((segment) => (
        <p key={segment.id} className={segment.speaker}>
          <b>{segment.speaker === 'YOU' ? 'Mic' : 'Call audio'}</b> {segment.text}
        </p>
      ))}
    </section>
  )
}
