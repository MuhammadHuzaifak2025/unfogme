/** Mirrors backend/app/schemas.py. */
export type AppState = 'idle' | 'listening' | 'paused' | 'degraded' | 'error'

export interface Component {
  status: 'found' | 'missing' | 'idle' | 'not_loaded' | 'loading' | 'ready' | 'error'
  detail: string | null
}

export interface Health {
  version: string
  state: AppState
  components: Record<string, Component>
}

export interface Segment {
  id: number
  speaker: 'YOU' | 'PEER'
  text: string
  t_start: number
  t_end: number
}

export type TranscriptEvent =
  | { type: 'transcript.segment'; data: Segment }
  | { type: 'transcript.removed'; data: { ids: number[] } }
  | { type: 'transcript.cleared'; data: Record<string, never> }

export interface GlanceCard {
  topic: string
  direct_answer: string
  implemented: { summary: string; ref: string; verified: boolean }[]
  not_implemented: { summary: string }[]
  mermaid_diagram: string
  clarifying_question: string
}

export interface CodeHit {
  path: string
  line: number
  symbol: string | null
}

export interface CardData {
  query_id: string
  card: GlanceCard
  latency_ms: number
  /** Prepared in the background before the question was asked. */
  cached: boolean
  /** The code has changed since it was prepared. */
  stale: boolean
  age_s: number
}

export type QueryEvent =
  | { type: 'query.context'; data: { query_id: string; terms: string[]; hits: CodeHit[] } }
  | { type: 'query.partial'; data: { query_id: string; direct_answer: string } }
  | { type: 'query.card'; data: CardData }
  | { type: 'query.error'; data: { query_id: string; code: string; message: string } }

export const SESSION_ACTIONS = {
  start: ['POST', '/session/start'],
  pause: ['POST', '/session/pause'],
  stop: ['POST', '/session/stop'],
  clear: ['DELETE', '/session/buffer']
} as const

export type SessionAction = keyof typeof SESSION_ACTIONS

export type MouseButton = 'x1' | 'x2' | null

/** The settings that hold a global shortcut. */
export const HOTKEYS = ['hotkey', 'recordHotkey', 'stopHotkey'] as const
export type HotkeySetting = (typeof HOTKEYS)[number]

export interface Settings {
  repoPath: string | null
  /** Shows the card and asks about what was just said. */
  hotkey: string
  /** Starts or pauses listening; null is off. */
  recordHotkey: string | null
  /** Stops listening, which also clears the transcript; null is off. */
  stopHotkey: string | null
  mouseButton: MouseButton
  warmEnabled: boolean
  /** No default: nothing is sent anywhere until the user has chosen both. */
  provider: string | null
  model: string | null
  /** Reasoning effort; null leaves it to the tool (Claude Code then uses low). */
  effort: string | null
  speechModel: SpeechModel
}

export const SPEECH_MODELS = ['tiny.en', 'base.en', 'base', 'distil-small.en', 'small.en', 'small'] as const
export type SpeechModel = (typeof SPEECH_MODELS)[number]
export const DEFAULT_SPEECH_MODEL: SpeechModel = 'base.en'

export interface ModelList {
  models: string[]
  efforts: Record<string, string[]>
}

/** Loudest sample of the last moment, 0 to 1. */
export interface Levels {
  you: number
  peer: number
}

export interface Connector {
  id: string
  label: string
  installed: boolean
  supported: boolean
  signed_in: boolean | null
  detail: string | null
  note: string | null
}

export type ShareResult = { path: string; error: null } | { path: null; error: string }

/** What the main process tells the renderer. */
export interface Status {
  backend: 'starting' | 'running' | 'failed'
  health: Health | null
  error: string | null
  /** The user has agreed to tell participants; capture cannot start before this. */
  consented: boolean
  settings: Settings
  /** A shortcut or mouse button that could not be set up. */
  triggerError: string | null
  preparedTopic: string | null
}

export interface Bridge {
  getStatus(): Promise<Status>
  onStatus(listener: (status: Status) => void): () => void
  getTranscript(): Promise<Segment[]>
  onTranscript(listener: (event: TranscriptEvent) => void): () => void
  acceptConsent(): Promise<void>
  /** Resolves to an error message, or null on success. */
  session(action: SessionAction): Promise<string | null>
  chooseRepo(): Promise<void>
  connectors(): Promise<Connector[]>
  models(connectorId: string): Promise<ModelList>
  onLevels(listener: (levels: Levels) => void): () => void
  /** Opens the tool's own sign-in in a terminal. Resolves to an error message, or null. */
  signIn(connectorId: string): Promise<string | null>
  /** Resolves to an error message, or null on success. */
  updateSettings(change: Partial<Omit<Settings, 'repoPath'>>): Promise<string | null>
  /** An empty question means "what was just said". Resolves to an error message, or null. */
  ask(question: string): Promise<string | null>
  onQuery(listener: (event: QueryEvent) => void): () => void
  openRef(ref: string): Promise<void>
  /** Saves the card of that question as Markdown and shows the file in its folder. */
  share(queryId: string): Promise<ShareResult>
  copy(text: string): Promise<void>
  overlay: {
    /** The overlay was just opened for a new question; an argument means it failed to start. */
    onOpen(listener: (failure: string | null) => void): () => void
    close(): Promise<void>
    pin(pinned: boolean): Promise<void>
    setHeight(height: number): Promise<void>
  }
}
