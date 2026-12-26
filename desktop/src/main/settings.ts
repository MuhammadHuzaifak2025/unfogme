import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { acceleratorProblem } from '../shared/accelerator'
import type { Settings } from '../shared/types'

export const DEFAULTS: Settings = {
  repoPath: null,
  hotkey: 'Alt+M',
  mouseButton: null,
  warmEnabled: true,
  provider: null,
  model: null
}

export type Saved = Settings & { overlayPosition?: { x: number; y: number } }

/** Anything missing or unusable in the file falls back to the default. */
export function parseSettings(json: string): Saved {
  let raw: Record<string, unknown> = {}
  try {
    raw = JSON.parse(json) ?? {}
  } catch {
    // a damaged file is the same as no file
  }
  const position = raw.overlayPosition as { x?: unknown; y?: unknown } | undefined
  return {
    repoPath: typeof raw.repoPath === 'string' && existsSync(raw.repoPath) ? raw.repoPath : null,
    hotkey: typeof raw.hotkey === 'string' && !acceleratorProblem(raw.hotkey) ? raw.hotkey : DEFAULTS.hotkey,
    mouseButton: raw.mouseButton === 'x1' || raw.mouseButton === 'x2' ? raw.mouseButton : null,
    warmEnabled: raw.warmEnabled !== false,
    provider: typeof raw.provider === 'string' ? raw.provider : null,
    model: typeof raw.provider === 'string' && typeof raw.model === 'string' ? raw.model : null,
    ...(typeof position?.x === 'number' &&
      typeof position.y === 'number' && { overlayPosition: { x: position.x, y: position.y } })
  }
}

export function loadSettings(file: string): Saved {
  return parseSettings(existsSync(file) ? readFileSync(file, 'utf-8') : '{}')
}

export function saveSettings(file: string, settings: Saved): void {
  writeFileSync(file, JSON.stringify(settings, null, 2))
}
