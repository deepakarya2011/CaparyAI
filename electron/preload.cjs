'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('caparyDesktop', {
  isDesktop: true,
  getAppInfo: () => ipcRenderer.invoke('capary:get-app-info'),
  openExternal: (url) => ipcRenderer.invoke('capary:open-external', url),
  openUserDataDir: () => ipcRenderer.invoke('capary:open-user-data-dir'),
  openLogsDir: () => ipcRenderer.invoke('capary:open-logs-dir'),
  retryStartup: () => ipcRenderer.invoke('capary:retry-startup'),
  quitApp: () => ipcRenderer.invoke('capary:quit-app'),
  onStatus: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('capary:status', handler);
    return () => ipcRenderer.removeListener('capary:status', handler);
  },
});
