const { contextBridge, ipcRenderer } = require("electron");

// The launch token is fetched synchronously over the private IPC channel,
// not passed in process argv where another local process could read it.
const runtime = ipcRenderer.sendSync("app:runtime") || {};

contextBridge.exposeInMainWorld("novelWriter", {
  apiBase: runtime.apiBase || "",
  token: runtime.token || "",
  version: runtime.version || "",
  platform: runtime.platform || process.platform,
  saveExport: (sourcePath, suggestedName) =>
    ipcRenderer.invoke("dialog:save-export", sourcePath, suggestedName),
  openDataDir: () => ipcRenderer.invoke("app:open-data-dir"),
});
