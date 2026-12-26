import { describe, expect, it } from 'vitest'
import { applyEvent } from '../src/main/events'
import { applyTranscript, recent } from '../src/renderer/src/transcript-state'
import type { Health, Segment } from '../src/shared/types'

const segment = (id: number, t: number): Segment => ({ id, speaker: 'PEER', text: 'x', t_start: t, t_end: t + 1 })

describe('transcript state', () => {
  it('orders by start time, removes echoes and clears', () => {
    let list = applyTranscript([], { type: 'transcript.segment', data: segment(2, 20) })
    list = applyTranscript(list, { type: 'transcript.segment', data: segment(1, 10) })
    expect(list.map((s) => s.id)).toEqual([1, 2])
    expect(applyTranscript(list, { type: 'transcript.removed', data: { ids: [1] } })).toHaveLength(1)
    expect(applyTranscript(list, { type: 'transcript.cleared', data: {} })).toEqual([])
  })

  it('forgets lines older than the buffer', () => {
    const fresh = [segment(3, 100)]
    expect(recent(fresh, 150)).toBe(fresh)
    expect(recent([segment(1, 0), segment(2, 100)], 150).map((s) => s.id)).toEqual([2])
  })
})

describe('applyEvent', () => {
  it('updates state and components', () => {
    const health: Health = { version: '1', state: 'idle', components: {} }
    expect(applyEvent(health, { type: 'state', data: { state: 'listening' } }).state).toBe('listening')
    const next = applyEvent(health, { type: 'component', data: { name: 'stt', status: 'ready', detail: null } })
    expect(next.components.stt).toEqual({ status: 'ready', detail: null })
  })
})
