import type { AppState, Component, Health, QueryEvent, TranscriptEvent } from '../shared/types'

export type BackendEvent =
  | TranscriptEvent
  | QueryEvent
  | { type: 'query.trigger'; data: Record<string, never> }
  | { type: 'topic.warmed'; data: { topic: string; files: string[] } }
  | { type: 'state'; data: { state: AppState } }
  | { type: 'component'; data: Component & { name: string } }

export function applyEvent(health: Health, event: BackendEvent): Health {
  if (event.type === 'state') return { ...health, state: event.data.state }
  if (event.type === 'component') {
    const { name, ...component } = event.data
    return { ...health, components: { ...health.components, [name]: component } }
  }
  return health
}
