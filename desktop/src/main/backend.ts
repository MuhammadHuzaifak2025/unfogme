import { EventEmitter } from 'node:events'
import WebSocket from 'ws'
import { type Connector, type Health, type Levels, type ModelList, type QueryEvent, SESSION_ACTIONS, type Segment, type MouseButton, type SessionAction, type Status, type TranscriptEvent, type ShareResult } from '../shared/types'
import { type BackendEvent, applyEvent } from './events'
import { type Connection, Sidecar, type SidecarOptions } from './sidecar'

const RESTART_DELAYS_MS = [1_000, 2_000, 4_000]
const STABLE_AFTER_MS = 60_000

export type BackendStatus = Pick<Status, 'backend' | 'health' | 'error'>

/** Keeps the sidecar running and holds the only client of its API. */
export class Backend extends EventEmitter<{
  status: [BackendStatus]
  transcript: [TranscriptEvent]
  query: [QueryEvent]
  trigger: []
  warmed: [string]
  levels: [Levels]
  connected: []
}> {
  status: BackendStatus = { backend: 'starting', health: null, error: null }
  private connection: Connection | null = null
  private queryId: string | null = null
  private readonly sidecar: Sidecar
  private socket: WebSocket | null = null
  private restarts = 0
  private startedAt = 0
  private retry: NodeJS.Timeout | null = null
  private closed = false

  constructor(options: SidecarOptions) {
    super()
    this.sidecar = new Sidecar(options, (code) => this.recover(`Backend exited (code ${code})`))
  }

  async start(): Promise<void> {
    this.update({ backend: 'starting', health: null })
    try {
      const connection = await this.sidecar.start()
      if (this.closed) return await this.sidecar.stop()
      const health = await fetchHealth(connection)
      this.startedAt = Date.now()
      this.connection = connection
      this.emit('transcript', { type: 'transcript.cleared', data: {} })
      this.emit('connected')
      this.update({ backend: 'running', health, error: null })
      this.subscribe(connection)
    } catch (error) {
      await this.sidecar.stop()
      this.recover(error instanceof Error ? error.message : String(error))
    }
  }

  async close(): Promise<void> {
    this.closed = true
    if (this.retry) clearTimeout(this.retry)
    this.socket?.terminate()
    await this.sidecar.stop()
  }

  /** Resolves to an error message, or null on success. */
  async session(action: SessionAction): Promise<string | null> {
    const [method, path] = SESSION_ACTIONS[action]
    return this.command(method, path)
  }

  async ask(question: string): Promise<string | null> {
    this.queryId = null
    return this.command('POST', '/query', { question: question || null }, (body) => {
      this.queryId = (body as { query_id: string }).query_id
    })
  }

  cancelQuery(): void {
    if (this.queryId) void this.command('DELETE', `/query/${this.queryId}`)
    this.queryId = null
  }

  /** The backend writes the file and chooses where, so no path comes from a window. */
  async share(queryId: string): Promise<ShareResult> {
    let path = ''
    const error = await this.command('POST', '/share', { query_id: queryId }, (body) => {
      path = (body as { path: string }).path
    })
    return error === null ? { path, error } : { path: null, error }
  }

  /** Sends only the fields given. */
  configure(config: {
    repo_path?: string
    mouse_button?: MouseButton
    warm_enabled?: boolean
    provider?: string | null
    model?: string | null
    effort?: string | null
    speech_model?: string
  }): Promise<string | null> {
    return this.command('PUT', '/config', config)
  }

  connectors(): Promise<Connector[]> {
    return this.read<Connector[]>('/connectors', [])
  }

  models(id: string): Promise<ModelList> {
    return this.read<ModelList>(`/connectors/${encodeURIComponent(id)}/models`, { models: [], efforts: {} })
  }

  signIn(id: string): Promise<string | null> {
    return this.command('POST', `/connectors/${encodeURIComponent(id)}/login`)
  }

  private async read<T>(path: string, fallback: T): Promise<T> {
    try {
      const response = await this.request('GET', path)
      return response.ok ? ((await response.json()) as T) : fallback
    } catch {
      return fallback
    }
  }

  private async command(
    method: string,
    path: string,
    body?: unknown,
    onSuccess?: (body: unknown) => void
  ): Promise<string | null> {
    try {
      const response = await this.request(method, path, body)
      if (response.ok) {
        if (onSuccess) onSuccess(await response.json())
        return null
      }
      const failure = (await response.json().catch(() => null)) as { detail?: unknown } | null
      return typeof failure?.detail === 'string' ? failure.detail : `Request failed (${response.status})`
    } catch (error) {
      return error instanceof Error ? error.message : String(error)
    }
  }

  async transcript(): Promise<Segment[]> {
    try {
      const response = await this.request('GET', '/transcript')
      return response.ok ? ((await response.json()) as { segments: Segment[] }).segments : []
    } catch {
      return []
    }
  }

  private request(method: string, path: string, body?: unknown): Promise<Response> {
    if (!this.connection) return Promise.reject(new Error('Backend is not running'))
    return call(this.connection, method, path, body)
  }

  private recover(error: string): void {
    this.connection = null
    this.socket?.terminate()
    if (this.closed) return
    if (this.startedAt && Date.now() - this.startedAt > STABLE_AFTER_MS) this.restarts = 0
    this.startedAt = 0

    const delay = RESTART_DELAYS_MS[this.restarts]
    if (delay === undefined) return this.update({ backend: 'failed', health: null, error })
    this.restarts += 1
    this.update({ backend: 'starting', health: null, error })
    this.retry = setTimeout(() => void this.start(), delay)
  }

  private subscribe({ port, token }: Connection): void {
    const socket = new WebSocket(`ws://127.0.0.1:${port}/events`, {
      headers: { Authorization: `Bearer ${token}` }
    })
    this.socket = socket
    socket.on('message', (raw) => {
      const event = JSON.parse(raw.toString()) as BackendEvent
      if (event.type.startsWith('transcript.')) this.emit('transcript', event as TranscriptEvent)
      else if (event.type === 'query.trigger') this.emit('trigger')
      else if (event.type === 'audio.level') this.emit('levels', event.data)
      else if (event.type === 'topic.warmed') this.emit('warmed', event.data.topic)
      else if (event.type.startsWith('query.')) this.emit('query', event as QueryEvent)
      else if (this.status.health) this.update({ health: applyEvent(this.status.health, event) })
    })
    socket.on('error', (error) => console.error('event stream:', error.message))
  }

  private update(change: Partial<BackendStatus>): void {
    this.status = { ...this.status, ...change }
    this.emit('status', this.status)
  }
}

function call({ port, token }: Connection, method: string, path: string, body?: unknown): Promise<Response> {
  return fetch(`http://127.0.0.1:${port}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, ...(body !== undefined && { 'Content-Type': 'application/json' }) },
    body: body === undefined ? undefined : JSON.stringify(body),
    // Opening audio devices can take several seconds.
    signal: AbortSignal.timeout(20_000)
  })
}

async function fetchHealth(connection: Connection): Promise<Health> {
  const response = await call(connection, 'GET', '/health')
  if (!response.ok) throw new Error(`Health check failed (${response.status})`)
  return (await response.json()) as Health
}
