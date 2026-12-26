import { type ChildProcess, spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createInterface } from 'node:readline'

export interface SidecarOptions {
  command: string
  args: string[]
  cwd: string
  env?: Record<string, string>
  readyTimeoutMs?: number
  stopTimeoutMs?: number
}

export interface Connection {
  port: number
  token: string
}

/** Starts and stops one backend process. It has no Electron imports, so it can be tested in Node. */
export class Sidecar {
  private child: ChildProcess | null = null
  private stopping = false

  constructor(
    private readonly options: SidecarOptions,
    private readonly onUnexpectedExit: (code: number | null) => void = () => {}
  ) {}

  get pid(): number | undefined {
    return this.child?.pid
  }

  start(): Promise<Connection> {
    const { command, args, cwd, readyTimeoutMs = 15_000 } = this.options
    const token = randomBytes(32).toString('hex')
    this.stopping = false

    const child = spawn(command, args, {
      cwd,
      env: { ...process.env, ...this.options.env, UNFOGME_TOKEN: token, PYTHONUNBUFFERED: '1' },
      stdio: ['pipe', 'pipe', 'inherit'],
      windowsHide: true
    })
    this.child = child
    // Writing to a child that has already gone raises EPIPE; the exit handler covers it.
    child.stdin?.on('error', () => {})

    return new Promise((resolve, reject) => {
      let ready = false
      const fail = (message: string): void => {
        clearTimeout(timer)
        void this.stop()
        reject(new Error(message))
      }
      const timer = setTimeout(() => fail('Backend did not become ready in time'), readyTimeoutMs)

      createInterface({ input: child.stdout! }).on('line', (line) => {
        if (ready) return
        const port = parseReadyLine(line)
        if (port === null) return
        ready = true
        clearTimeout(timer)
        resolve({ port, token })
      })

      child.once('error', (error) => fail(`Could not start backend: ${error.message}`))
      child.once('exit', (code) => {
        if (this.child === child) this.child = null
        if (!ready) fail(`Backend exited during startup (code ${code})`)
        else if (!this.stopping) this.onUnexpectedExit(code)
      })
    })
  }

  /** Close stdin so the backend exits by itself; kill the process tree if it does not. */
  stop(): Promise<void> {
    const child = this.child
    this.stopping = true
    if (!child || child.exitCode !== null || child.pid === undefined) return Promise.resolve()

    return new Promise((resolve) => {
      const timer = setTimeout(() => killTree(child), this.options.stopTimeoutMs ?? 6_000)
      child.once('exit', () => {
        clearTimeout(timer)
        resolve()
      })
      child.stdin?.end()
    })
  }
}

export function parseReadyLine(line: string): number | null {
  try {
    const message = JSON.parse(line)
    return message?.ready === true && Number.isInteger(message.port) ? message.port : null
  } catch {
    return null
  }
}

function killTree(child: ChildProcess): void {
  if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'])
  else child.kill('SIGKILL')
}
