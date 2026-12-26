import { useEffect, useRef, useState } from 'react'
import { Answer } from './Answer'
import { applyQuery, idle, type QueryState, searching } from './query-state'

export function Overlay() {
  const [query, setQuery] = useState<QueryState>(idle)
  const [pinned, setPinned] = useState(false)
  const content = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const stopOpen = window.unfogme.overlay.onOpen((failure) => {
      setPinned(false)
      setQuery(failure ? { ...idle, stage: 'failed', message: failure } : searching)
    })
    const stopQuery = window.unfogme.onQuery((event) => setQuery((q) => applyQuery(q, event)))
    return () => {
      stopOpen()
      stopQuery()
    }
  }, [])

  // The window is sized to what is in it.
  useEffect(() => {
    const observer = new ResizeObserver(() => {
      // The extra 2 px are the border around the scroller.
      if (content.current) void window.unfogme.overlay.setHeight(content.current.offsetHeight + 2)
    })
    observer.observe(content.current!)
    return () => observer.disconnect()
  }, [])

  const togglePin = () => {
    setPinned(!pinned)
    void window.unfogme.overlay.pin(!pinned)
  }

  return (
    <div className="scroller">
      <div ref={content} className="overlay">
        <header className="drag">
          <span>unfogme</span>
          <button onClick={togglePin} aria-pressed={pinned}>
            {pinned ? 'Unpin' : 'Pin'}
          </button>
          <button onClick={() => void window.unfogme.overlay.close()} aria-label="Close">
            ✕
          </button>
        </header>
        <Answer query={query} />
      </div>
    </div>
  )
}
