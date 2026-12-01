'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('atsDesktop', {
  isDesktop: true,
  platform: process.platform,
  discover: (opts) => ipcRenderer.invoke('ats:discover', opts || {}),
});
