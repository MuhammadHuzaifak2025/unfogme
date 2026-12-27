import { type IpcRendererEvent, contextBridge, ipcRenderer } from 'electron'
import type { Bridge } from '../shared/types'

function subscribe<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_event: IpcRendererEvent, value: T): void => listener(value)
  ipcRenderer.on(channel, handler)
  return () => ipcRenderer.removeListener(channel, handler)
}

const bridge: Bridge = {
  getStatus: () => ipcRenderer.invoke('status:get'),
  onStatus: (listener) => subscribe('status:changed', listener),
  getTranscript: () => ipcRenderer.invoke('transcript:get'),
  onTranscript: (listener) => subscribe('transcript:event', listener),
  acceptConsent: () => ipcRenderer.invoke('consent:accept'),
  session: (action) => ipcRenderer.invoke('session', action),
  chooseRepo: () => ipcRenderer.invoke('repo:choose'),
  connectors: () => ipcRenderer.invoke('connectors:list'),
  models: (id) => ipcRenderer.invoke('connectors:models', id),
  onLevels: (listener) => subscribe('audio:levels', listener),
  signIn: (id) => ipcRenderer.invoke('connectors:sign-in', id),
  ask: (question) => ipcRenderer.invoke('query:ask', question),
  onQuery: (listener) => subscribe('query:event', listener),
  openRef: (ref) => ipcRenderer.invoke('ref:open', ref),
  share: (queryId) => ipcRenderer.invoke('query:share', queryId),
  updateSettings: (change) => ipcRenderer.invoke('settings:update', change),
  copy: (text) => ipcRenderer.invoke('clipboard:write', text),
  overlay: {
    onOpen: (listener) => subscribe('overlay:open', listener),
    close: () => ipcRenderer.invoke('overlay:close'),
    pin: (pinned) => ipcRenderer.invoke('overlay:pin', pinned),
    setHeight: (height) => ipcRenderer.invoke('overlay:height', height)
  }
}

contextBridge.exposeInMainWorld('unfogme', bridge)
