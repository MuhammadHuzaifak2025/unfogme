import { BrowserWindow, screen } from 'electron'
import { load, webPreferences } from './window-options'

const WIDTH = 420
const MARGIN = 16
const HIDE_AFTER_MS = 60_000

type Point = { x: number; y: number }

/** The glance card window. It never takes focus, so typing and call audio carry on. */
export class Overlay {
  private readonly window: BrowserWindow
  private height = 140
  private pinned = false
  private timer: NodeJS.Timeout | null = null

  constructor(
    private position: Point | undefined,
    private readonly onMoved: (position: Point) => void,
    private readonly onHidden: () => void
  ) {
    this.window = new BrowserWindow({
      width: WIDTH,
      height: this.height,
      show: false,
      frame: false,
      resizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      focusable: false,
      title: 'unfogme card',
      webPreferences: webPreferences()
    })
    this.window.setAlwaysOnTop(true, 'screen-saver')
    // Stored as the bottom-left corner, because the card grows upwards.
    this.window.on('moved', () => {
      const { x, y, height } = this.window.getBounds()
      this.position = { x, y: y + height }
      this.onMoved(this.position)
    })
    load(this.window, 'overlay')
  }

  get visible(): boolean {
    return this.window.isVisible()
  }

  open(failure: string | null = null): void {
    this.pinned = false
    this.stopTimer()
    this.window.webContents.send('overlay:open', failure)
    this.place()
    this.window.showInactive()
  }

  send(channel: string, value: unknown): void {
    this.window.webContents.send(channel, value)
  }

  hide(): void {
    this.stopTimer()
    if (!this.visible) return
    this.window.hide()
    this.onHidden()
  }

  /** The answer is complete; put the card away after a while unless it is pinned. */
  settle(): void {
    this.stopTimer()
    if (!this.pinned) this.timer = setTimeout(() => this.hide(), HIDE_AFTER_MS)
  }

  setPinned(pinned: boolean): void {
    this.pinned = pinned
    if (pinned) this.stopTimer()
    else this.settle()
  }

  setHeight(height: number): void {
    this.height = Math.ceil(height)
    this.place()
  }

  private place(): void {
    const anchor = this.position
    const { workArea } = anchor
      ? screen.getDisplayNearestPoint(anchor)
      : screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
    const height = Math.min(this.height, workArea.height - MARGIN * 2)
    const clamp = (value: number, low: number, high: number): number => Math.round(Math.min(Math.max(value, low), high))
    const x = clamp(anchor?.x ?? workArea.x + workArea.width - WIDTH - MARGIN, workArea.x, workArea.x + workArea.width - WIDTH)
    const bottom = anchor?.y ?? workArea.y + workArea.height - MARGIN
    const y = clamp(bottom - height, workArea.y, workArea.y + workArea.height - height)
    this.window.setBounds({ x, y, width: WIDTH, height })
  }

  private stopTimer(): void {
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
  }
}
