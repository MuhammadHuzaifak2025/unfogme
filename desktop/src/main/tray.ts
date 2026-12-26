import { Menu, Tray, nativeImage } from 'electron'
import type { SessionAction, Status } from '../shared/types'

type Rgb = [number, number, number]
const GREY: Rgb = [140, 140, 140]
const GREEN: Rgb = [46, 160, 67]
const AMBER: Rgb = [210, 153, 34]
const RED: Rgb = [218, 54, 51]

/** A filled circle drawn in code, so there are no image assets to ship yet. */
function dot([r, g, b]: Rgb): Electron.NativeImage {
  const size = 32
  const pixels = Buffer.alloc(size * size * 4)
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (Math.hypot(x - 15.5, y - 15.5) > 13) continue
      pixels.set([b, g, r, 255], (y * size + x) * 4)
    }
  }
  return nativeImage.createFromBitmap(pixels, { width: size, height: size, scaleFactor: 2 })
}

function describe(status: Status): { label: string; colour: Rgb } {
  if (status.backend === 'failed') return { label: 'Backend failed', colour: RED }
  if (status.backend === 'starting') return { label: 'Starting…', colour: AMBER }
  const state = status.health?.state ?? 'idle'
  const colours = { idle: GREY, listening: GREEN, paused: AMBER, degraded: AMBER, error: RED }
  return { label: state[0].toUpperCase() + state.slice(1), colour: colours[state] }
}

function captureItems(
  status: Status,
  run: (action: SessionAction) => void
): Electron.MenuItemConstructorOptions[] {
  if (status.backend !== 'running') return []
  const state = status.health?.state
  const listening = state === 'listening' || state === 'degraded'
  return [
    listening
      ? { label: 'Pause listening', click: () => run('pause') }
      : { label: state === 'paused' ? 'Resume listening' : 'Start listening', click: () => run('start') },
    { label: 'Clear transcript', click: () => run('clear') },
    { type: 'separator' }
  ]
}

export function createTray(actions: {
  show: () => void
  quit: () => void
  card: () => void
  session: (action: SessionAction) => void
}): (status: Status) => void {
  const tray = new Tray(dot(AMBER))
  tray.on('click', actions.show)
  return (status) => {
    const { label, colour } = describe(status)
    tray.setImage(dot(colour))
    tray.setToolTip(`unfogme: ${label}`)
    tray.setContextMenu(
      Menu.buildFromTemplate([
        { label, enabled: false },
        { type: 'separator' },
        ...captureItems(status, actions.session),
        { label: 'Show card', click: actions.card },
        { label: 'Open', click: actions.show },
        { label: 'Quit', click: actions.quit }
      ])
    )
  }
}
