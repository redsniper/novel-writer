const { contextBridge, ipcRenderer } = require("electron");

function argValue(prefix) {
  const match = process.argv.find((value) => value.startsWith(prefix));
  return match ? match.slice(prefix.length) : "";
}

const apiBase = argValue("--novel-api=");
const token = argValue("--novel-token=");
const version = argValue("--novel-version=");

contextBridge.exposeInMainWorld("novelWriter", {
  apiBase,
  token,
  version,
  platform: process.platform,
  saveExport: (sourcePath, suggestedName) =>
    ipcRenderer.invoke("dialog:save-export", sourcePath, suggestedName),
  openDataDir: () => ipcRenderer.invoke("app:open-data-dir"),
});
