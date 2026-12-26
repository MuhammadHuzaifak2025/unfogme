import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { Sidecar, parseReadyLine } from '../src/main/sidecar'

const backend = join(__dirname, '..', '..', 'backend')
const venv = join(backend, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = existsSync(venv) ? venv : 'python'

const isAlive = (pid: number): boolean => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

describe('parseReadyLine', () => {
  it('accepts only the ready message', () => {
    expect(parseReadyLine('{"ready": true, "port": 5000}')).toBe(5000)
    expect(parseReadyLine('INFO: starting')).toBeNull()
    expect(parseReadyLine('{"ready": false, "port": 5000}')).toBeNull()
  })
})

describe('Sidecar', () => {
  it('starts the real backend, serves health, and leaves no process after stop', async () => {
    const sidecar = new Sidecar({ command: python, args: ['-m', 'app'], cwd: backend })
    const { port, token } = await sidecar.start()
    const pid = sidecar.pid!

    const response = await fetch(`http://127.0.0.1:${port}/health`, {
      headers: { Authorization: `Bearer ${token}` }
    })
    expect(response.status).toBe(200)

    await sidecar.stop()
    expect(isAlive(pid)).toBe(false)
  }, 30_000)

  it('rejects when the backend exits during startup', async () => {
    const sidecar = new Sidecar({ command: python, args: ['-c', 'raise SystemExit(3)'], cwd: backend })
    await expect(sidecar.start()).rejects.toThrow('code 3')
  }, 30_000)
})
