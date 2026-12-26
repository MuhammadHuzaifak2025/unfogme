/** Turning key presses into Electron accelerator strings, and deciding which are usable. */

export interface KeyPress {
  code: string
  ctrlKey: boolean
  altKey: boolean
  shiftKey: boolean
  metaKey: boolean
}

function keyName(code: string): string | null {
  const match = /^(?:Key([A-Z])|Digit(\d)|(F(?:[1-9]|1\d|2[0-4])))$/.exec(code)
  if (match) return match[1] ?? match[2] ?? match[3]
  return ['Space', 'Insert', 'Home', 'End', 'PageUp', 'PageDown'].includes(code) ? code : null
}

export function toAccelerator(press: KeyPress): string | null {
  const key = keyName(press.code)
  if (!key) return null
  const parts = [press.ctrlKey && 'Ctrl', press.altKey && 'Alt', press.shiftKey && 'Shift', press.metaKey && 'Super']
  return [...parts.filter(Boolean), key].join('+')
}

/** Why this shortcut cannot be used, or null if it can. */
export function acceleratorProblem(accelerator: string): string | null {
  const parts = accelerator.split('+')
  const key = parts.pop() ?? ''
  if (!key || parts.some((p) => !['Ctrl', 'Alt', 'Shift', 'Super'].includes(p))) return 'Not a shortcut'
  if (!/^F\d+$/.test(key) && !parts.some((p) => p !== 'Shift')) return 'Include Ctrl or Alt, or use a function key'
  if (accelerator === 'Alt+Space') return 'Windows uses Alt+Space for the window menu'
  return null
}
