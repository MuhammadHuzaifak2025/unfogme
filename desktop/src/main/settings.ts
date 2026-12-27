import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { acceleratorProblem } from '../shared/accelerator'
import { DEFAULT_SPEECH_MODEL, SPEECH_MODELS, type Settings, type SpeechModel } from '../shared/types'

export const DEFAULTS: Settings = {
  repoPath: null,
  hotkey: 'Alt+M',
  recordHotkey: 'Ctrl+Alt+R',
  stopHotkey: 'Ctrl+Alt+S',
  mouseButton: null,
  warmEnabled: false,
  provider: null,
  model: null,
  effort: null,
  speechModel: DEFAULT_SPEECH_MODEL
}

export type Saved = Settings & { overlayPosition?: { x: number; y: number } }

const usable = (value: unknown): value is string => typeof value === 'string' && !acceleratorProblem(value)

/** Null is "off" and is kept. A shortcut another action already has is dropped. */
function optionalShortcut(value: unknown, fallback: string | null, taken: (string | null)[]): string | null {
  const chosen = value === null ? null : usable(value) ? value : fallback
  return taken.includes(chosen) ? null : chosen
}

/** Anything missing or unusable in the file falls back to the default. */
export function parseSettings(json: string): Saved {
  let raw: Record<string, unknown> = {}
  try {
    raw = JSON.parse(json) ?? {}
  } catch {
    // a damaged file is the same as no file
  }
  const position = raw.overlayPosition as { x?: unknown; y?: unknown } | undefined
  const hotkey = usable(raw.hotkey) ? raw.hotkey : DEFAULTS.hotkey
  const recordHotkey = optionalShortcut(raw.recordHotkey, DEFAULTS.recordHotkey, [hotkey])
  const stopHotkey = optionalShortcut(raw.stopHotkey, DEFAULTS.stopHotkey, [hotkey, recordHotkey])
  return {
    repoPath: typeof raw.repoPath === 'string' && existsSync(raw.repoPath) ? raw.repoPath : null,
    hotkey,
    recordHotkey,
    stopHotkey,
    mouseButton: raw.mouseButton === 'x1' || raw.mouseButton === 'x2' ? raw.mouseButton : null,
    warmEnabled: raw.warmEnabled === true,
    provider: typeof raw.provider === 'string' ? raw.provider : null,
    model: typeof raw.provider === 'string' && typeof raw.model === 'string' ? raw.model : null,
    effort: typeof raw.effort === 'string' ? raw.effort : null,
    speechModel: SPEECH_MODELS.includes(raw.speechModel as SpeechModel)
      ? (raw.speechModel as SpeechModel)
      : DEFAULT_SPEECH_MODEL,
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
