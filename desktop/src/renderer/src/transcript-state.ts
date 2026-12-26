import type { Segment, TranscriptEvent } from '../../shared/types'

/** The backend forgets after 90 s, so the screen must too. */
export const WINDOW_SECONDS = 90

export function recent(segments: Segment[], nowSeconds: number): Segment[] {
  const kept = segments.filter((s) => s.t_end >= nowSeconds - WINDOW_SECONDS)
  // The same array when nothing expired, so React does not redraw.
  return kept.length === segments.length ? segments : kept
}

export function applyTranscript(segments: Segment[], event: TranscriptEvent): Segment[] {
  switch (event.type) {
    case 'transcript.cleared':
      return []
    case 'transcript.removed':
      return segments.filter((s) => !event.data.ids.includes(s.id))
    case 'transcript.segment':
      return [...segments.filter((s) => s.id !== event.data.id), event.data].sort((a, b) => a.t_start - b.t_start)
  }
}
