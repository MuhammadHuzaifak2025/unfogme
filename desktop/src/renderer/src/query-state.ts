import type { CardData, CodeHit, QueryEvent } from '../../shared/types'

export interface QueryState {
  stage: 'idle' | 'searching' | 'answering' | 'done' | 'failed'
  hits: CodeHit[]
  /** The new answer, available before the rest of its card. */
  partial: string | null
  shown: CardData | null
  message: string | null
}

export const idle: QueryState = { stage: 'idle', hits: [], partial: null, shown: null, message: null }
export const searching: QueryState = { ...idle, stage: 'searching' }

export function applyQuery(state: QueryState, event: QueryEvent): QueryState {
  switch (event.type) {
    case 'query.context':
      return { ...idle, stage: 'answering', hits: event.data.hits }
    case 'query.partial':
      return { ...state, partial: event.data.direct_answer }
    case 'query.card':
      // A prepared card is shown while the fresh one is still on its way.
      return { ...state, stage: event.data.cached ? 'answering' : 'done', partial: null, shown: event.data }
    case 'query.error':
      // Hits and any prepared card stay: they are useful even when the model fails.
      return { ...state, stage: 'failed', message: event.data.message }
  }
}
