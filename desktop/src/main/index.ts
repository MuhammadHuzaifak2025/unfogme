import { rgPath } from '@vscode/ripgrep'
import { BrowserWindow, app, clipboard, dialog, globalShortcut, ipcMain, nativeTheme, session, shell } from 'electron'
import { existsSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { acceleratorProblem } from '../shared/accelerator'
import {
  HOTKEYS,
  SESSION_ACTIONS,
  type HotkeySetting,
  type SessionAction,
  type Settings,
  type Status
} from '../shared/types'
import { Backend } from './backend'
import { Overlay } from './overlay'
import { editorUrl } from './refs'
import { loadSettings, saveSettings } from './settings'
import { shareCard } from './share'
import type { SidecarOptions } from './sidecar'
import { createTray } from './tray'
import { load, webPreferences } from './window-options'

let window: BrowserWindow | null = null
let quitting = false

function backendOptions(): SidecarOptions {
  // Development layout only. The packaged sidecar arrives with the installer in Phase 5.
  const cwd = join(app.getAppPath(), '..', 'backend')
  const venv = join(cwd, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  const command = process.env.UNFOGME_PYTHON ?? (existsSync(venv) ? venv : 'python')
  return { command, args: ['-m', 'app'], cwd, env: { UNFOGME_RG: rgPath } }
}

function showWindow(): void {
  if (window) {
    window.show()
    window.focus()
    return
  }
  window = new BrowserWindow({
    width: 980,
    height: 700,
    minWidth: 760,
    minHeight: 520,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#101114' : '#f6f7f9',
    title: 'unfogme',
    autoHideMenuBar: true,
    webPreferences: webPreferences()
  })
  // Closing the window leaves the app in the tray.
  window.on('close', (event) => {
    if (quitting) return
    event.preventDefault()
    window?.hide()
  })
  load(window, 'index')
}

function main(): void {
  const backend = new Backend(backendOptions())
  let stopped = false

  app.on('second-instance', showWindow)
  app.on('window-all-closed', () => {})
  app.on('before-quit', (event) => {
    quitting = true
    if (stopped) return
    event.preventDefault()
    void backend.close().finally(() => {
      stopped = true
      app.quit()
    })
  })

  void app.whenReady().then(() => {
    session.defaultSession.setPermissionRequestHandler((_contents, _permission, allow) => allow(false))
    const consentFile = join(app.getPath('userData'), 'consent.json')
    let consented = existsSync(consentFile)
    const settingsFile = join(app.getPath('userData'), 'settings.json')
    const settings = loadSettings(settingsFile)
    const hotkeyErrors = new Map<HotkeySetting, string>()
    let mouseError: string | null = null
    let preparedTopic: string | null = null

    const status = (): Status => ({
      ...backend.status,
      consented,
      settings: {
        repoPath: settings.repoPath,
        hotkey: settings.hotkey,
        recordHotkey: settings.recordHotkey,
        stopHotkey: settings.stopHotkey,
        mouseButton: settings.mouseButton,
        warmEnabled: settings.warmEnabled,
        provider: settings.provider,
        model: settings.model,
        effort: settings.effort,
        speechModel: settings.speechModel
      },
      triggerError: [...hotkeyErrors.values()][0] ?? mouseError,
      preparedTopic
    })

    // The one path that can start capture, so the consent rule is enforced here.
    const runSession = async (action: SessionAction): Promise<string | null> => {
      if (action === 'start' && !consented) {
        showWindow()
        return 'Accept the consent notice first'
      }
      if (action === 'stop' || action === 'clear') preparedTopic = null
      const failure = await backend.session(action)
      publish()
      return failure
    }

    const overlay = new Overlay(
      settings.overlayPosition,
      (overlayPosition) => {
        settings.overlayPosition = overlayPosition
        saveSettings(settingsFile, settings)
      },
      () => backend.cancelQuery()
    )

    /** The hotkey and mouse button: open the card and ask about what was just said, or close it. */
    const trigger = async (): Promise<void> => {
      if (overlay.visible) return overlay.hide()
      overlay.open()
      const failure = await backend.ask('')
      if (failure) {
        overlay.open(failure)
        overlay.settle()
      }
    }

    const toggleListening = (): void => {
      const state = backend.status.health?.state
      void runSession(state === 'listening' || state === 'degraded' ? 'pause' : 'start')
    }

    const shortcutActions: Record<HotkeySetting, () => void> = {
      hotkey: () => void trigger(),
      recordHotkey: toggleListening,
      stopHotkey: () => void runSession('stop')
    }

    const registerHotkey = (name: HotkeySetting, accelerator: string): string | null => {
      const problem = acceleratorProblem(accelerator)
      if (problem) return problem
      // globalShortcut would report success and keep only the first action.
      if (HOTKEYS.some((other) => other !== name && settings[other] === accelerator)) {
        return `${accelerator} is already used by another shortcut`
      }
      if (!globalShortcut.register(accelerator, shortcutActions[name])) {
        return `${accelerator} is in use by another program`
      }
      return null
    }

    /** Keeps the previous shortcut if the new one cannot be registered. */
    const changeHotkey = (name: HotkeySetting, accelerator: string | null): string | null => {
      const previous = settings[name]
      if (accelerator === previous && !hotkeyErrors.has(name)) return null
      if (accelerator !== null) {
        const failure = registerHotkey(name, accelerator)
        if (failure) return failure
      }
      if (previous && previous !== accelerator) globalShortcut.unregister(previous)
      if (name !== 'hotkey') settings[name] = accelerator
      else if (accelerator) settings.hotkey = accelerator
      hotkeyErrors.delete(name)
      return null
    }

    const updateSettings = async (change: Partial<Settings>): Promise<string | null> => {
      for (const name of HOTKEYS) {
        const accelerator = change[name]
        // Only the two recording shortcuts can be turned off.
        if (typeof accelerator !== 'string' && !(accelerator === null && name !== 'hotkey')) continue
        const failure = changeHotkey(name, accelerator)
        if (failure) return failure
      }
      if (change.mouseButton === null || change.mouseButton === 'x1' || change.mouseButton === 'x2') {
        const failure = await backend.configure({ mouse_button: change.mouseButton })
        if (failure) return failure
        settings.mouseButton = change.mouseButton
        mouseError = null
      }
      if (typeof change.warmEnabled === 'boolean') {
        settings.warmEnabled = change.warmEnabled
        await backend.configure({ warm_enabled: change.warmEnabled })
      }
      if (change.provider !== undefined || change.model !== undefined || change.effort !== undefined) {
        const provider = typeof change.provider === 'string' ? change.provider : settings.provider
        // A model belongs to one connector and an effort level to one model, so a switch clears them.
        const sameProvider = provider === settings.provider
        const model = typeof change.model === 'string' ? change.model : sameProvider ? settings.model : null
        const sameModel = sameProvider && model === settings.model
        const effort = change.effort !== undefined ? change.effort : sameModel ? settings.effort : null
        const failure = await backend.configure({ provider, model, effort })
        if (failure) return failure
        Object.assign(settings, { provider, model, effort })
        preparedTopic = null
      }
      if (change.speechModel !== undefined) {
        const failure = await backend.configure({ speech_model: change.speechModel })
        if (failure) return failure
        settings.speechModel = change.speechModel
      }
      saveSettings(settingsFile, settings)
      publish()
      return null
    }

    const updateTray = createTray({
      show: showWindow,
      quit: () => app.quit(),
      card: () => void trigger(),
      session: (action) => void runSession(action)
    })
    const publish = (): void => {
      updateTray(status())
      window?.webContents.send('status:changed', status())
    }
    const broadcast = (channel: string, value: unknown): void => {
      window?.webContents.send(channel, value)
      overlay.send(channel, value)
    }

    ipcMain.handle('status:get', status)
    ipcMain.handle('transcript:get', () => backend.transcript())
    ipcMain.handle('consent:accept', () => {
      writeFileSync(consentFile, JSON.stringify({ acceptedAt: new Date().toISOString() }))
      consented = true
      publish()
    })
    ipcMain.handle('session', (_event, action: string) =>
      // The renderer is not trusted to name arbitrary API paths.
      Object.hasOwn(SESSION_ACTIONS, action) ? runSession(action as SessionAction) : 'Unknown action'
    )
    ipcMain.handle('repo:choose', async () => {
      const picked = await dialog.showOpenDialog({ title: 'Choose a repository', properties: ['openDirectory'] })
      if (picked.canceled || !picked.filePaths[0]) return
      settings.repoPath = picked.filePaths[0]
      preparedTopic = null
      saveSettings(settingsFile, settings)
      await backend.configure({ repo_path: settings.repoPath })
      publish()
    })
    ipcMain.handle('connectors:list', () => backend.connectors())
    ipcMain.handle('connectors:models', (_event, id: unknown) => backend.models(String(id)))
    ipcMain.handle('connectors:sign-in', (_event, id: unknown) => backend.signIn(String(id)))
    ipcMain.handle('settings:update', (_event, change: Partial<Settings>) => updateSettings(change ?? {}))
    ipcMain.handle('query:ask', (_event, question: unknown) =>
      backend.ask(typeof question === 'string' ? question.slice(0, 500) : '')
    )
    ipcMain.handle('ref:open', async (_event, ref: unknown) => {
      // Refs come from model output, so only files inside the chosen repo are opened.
      const url = settings.repoPath && typeof ref === 'string' ? editorUrl(settings.repoPath, ref) : null
      if (url) await shell.openExternal(url)
    })
    ipcMain.handle('query:share', (_event, queryId: unknown) =>
      shareCard(
        queryId,
        (id) => backend.share(id),
        (path) => shell.showItemInFolder(path)
      )
    )
    ipcMain.handle('clipboard:write', (_event, text: unknown) => {
      if (typeof text === 'string') clipboard.writeText(text.slice(0, 2_000))
    })
    ipcMain.handle('overlay:close', () => overlay.hide())
    ipcMain.handle('overlay:pin', (_event, pinned: unknown) => overlay.setPinned(pinned === true))
    ipcMain.handle('overlay:height', (_event, height: unknown) => {
      if (typeof height === 'number' && Number.isFinite(height)) overlay.setHeight(height)
    })

    // The backend keeps no settings, so tell it again after every (re)start.
    backend.on('connected', () => {
      void (async () => {
        if (settings.repoPath) await backend.configure({ repo_path: settings.repoPath })
        mouseError = await backend.configure({
          mouse_button: settings.mouseButton,
          warm_enabled: settings.warmEnabled
        })
        // Fails if the tool was uninstalled since; queries then ask the user to choose again.
        const { provider, model, effort, speechModel } = settings
        await backend.configure({ provider, model, effort })
        await backend.configure({ speech_model: speechModel })
        publish()
      })()
    })
    backend.on('query', (event) => {
      broadcast('query:event', event)
      const final = event.type === 'query.error' || (event.type === 'query.card' && !event.data.cached)
      if (final && overlay.visible) overlay.settle()
    })
    backend.on('trigger', () => void trigger())
    backend.on('levels', (levels) => window?.webContents.send('audio:levels', levels))
    backend.on('warmed', (topic) => {
      preparedTopic = topic
      publish()
    })
    backend.on('status', publish)
    backend.on('transcript', (event) => window?.webContents.send('transcript:event', event))
    app.on('will-quit', () => globalShortcut.unregisterAll())

    for (const name of HOTKEYS) {
      const accelerator = settings[name]
      const failure = accelerator && registerHotkey(name, accelerator)
      if (failure) hotkeyErrors.set(name, failure)
    }
    updateTray(status())
    showWindow()
    void backend.start()
  })
}

if (app.requestSingleInstanceLock()) main()
else app.quit()
