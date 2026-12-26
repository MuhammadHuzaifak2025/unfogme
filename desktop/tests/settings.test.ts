import { describe, expect, it } from 'vitest'
import { diagramLabels } from '../src/renderer/src/Diagram'
import { applyQuery, searching } from '../src/renderer/src/query-state'
import { DEFAULTS, parseSettings } from '../src/main/settings'
import { acceleratorProblem, toAccelerator } from '../src/shared/accelerator'
import type { CardData } from '../src/shared/types'

const press = { code: 'KeyM', ctrlKey: false, altKey: true, shiftKey: false, metaKey: false }

describe('shortcuts', () => {
  it('are built from key presses', () => {
    expect(toAccelerator(press)).toBe('Alt+M')
    expect(toAccelerator({ ...press, ctrlKey: true, altKey: false, shiftKey: true, code: 'F9' })).toBe('Ctrl+Shift+F9')
    expect(toAccelerator({ ...press, code: 'AltLeft' })).toBeNull()
  })

  it('must not swallow ordinary typing', () => {
    expect(acceleratorProblem('M')).not.toBeNull()
    expect(acceleratorProblem('Shift+M')).not.toBeNull()
    expect(acceleratorProblem('Alt+Space')).not.toBeNull()
    expect(acceleratorProblem('F8')).toBeNull()
    expect(acceleratorProblem('Alt+M')).toBeNull()
  })
})

describe('settings', () => {
  it('has no connector or model until one is chosen', () => {
    expect(parseSettings('{}')).toMatchObject({ provider: null, model: null })
    expect(parseSettings('{"model":"haiku"}')).toMatchObject({ provider: null, model: null })
    expect(parseSettings('{"provider":"claude","model":"sonnet"}')).toMatchObject({ provider: 'claude', model: 'sonnet' })
  })

  it('keeps recording shortcuts apart from each other, and off stays off', () => {
    expect(parseSettings('{"recordHotkey":null,"stopHotkey":"Ctrl+Shift+F9"}')).toMatchObject({
      recordHotkey: null,
      stopHotkey: 'Ctrl+Shift+F9'
    })
    expect(parseSettings('{"hotkey":"F8","recordHotkey":"F8","stopHotkey":"F8"}')).toMatchObject({
      hotkey: 'F8',
      recordHotkey: null,
      stopHotkey: null
    })
  })

  it('keeps a known speech model only', () => {
    expect(parseSettings('{"speechModel":"small.en"}').speechModel).toBe('small.en')
    expect(parseSettings('{"speechModel":"large-v3"}').speechModel).toBe(DEFAULTS.speechModel)
  })

  it('falls back to defaults for anything unusable', () => {
    expect(parseSettings('not json')).toEqual(DEFAULTS)
    expect(parseSettings('{"hotkey":"M","mouseButton":"left","repoPath":"Z:/nope"}')).toEqual(DEFAULTS)
    expect(parseSettings('{"warmEnabled":false,"overlayPosition":{"x":1,"y":2}}')).toEqual({
      ...DEFAULTS,
      warmEnabled: false,
      overlayPosition: { x: 1, y: 2 }
    })
  })
})

describe('card state', () => {
  it('shows a prepared card until the fresh one replaces it', () => {
    const data = { cached: true, card: {} } as CardData
    const early = applyQuery(searching, { type: 'query.card', data })
    expect(early.stage).toBe('answering')
    const partial = applyQuery(early, { type: 'query.partial', data: { query_id: '1', direct_answer: 'new' } })
    expect(partial.shown).toBe(data)
    const done = applyQuery(partial, { type: 'query.card', data: { ...data, cached: false } })
    expect(done).toMatchObject({ stage: 'done', partial: null })
  })
})

it('keeps the diagram readable when it does not parse', () => {
  expect(diagramLabels('flowchart LR\n A["one"] --> B["two"]\n B["two"] --> C{"three"}')).toEqual(['one', 'two', 'three'])
})
