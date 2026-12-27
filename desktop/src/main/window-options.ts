import { join } from 'node:path'
import type { BrowserWindow } from 'electron'

// Beside the built files: out/main -> resources.
export const APP_ICON = join(__dirname, '../../resources/icon.png')

export const webPreferences = (): Electron.WebPreferences => ({
  preload: join(__dirname, '../preload/index.js'),
  contextIsolation: true,
  sandbox: true,
  nodeIntegration: false
})

export function load(window: BrowserWindow, page: 'index' | 'overlay'): void {
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  const devUrl = process.env.ELECTRON_RENDERER_URL
  if (devUrl) void window.loadURL(`${devUrl}/${page}.html`)
  else void window.loadFile(join(__dirname, `../renderer/${page}.html`))
}
