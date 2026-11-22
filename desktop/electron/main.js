const { app, BrowserWindow, Menu, dialog, ipcMain, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const REPO_ROOT = path.resolve(__dirname, "..", "..");
const PYTHON = process.env.NOVEL_WRITER_PYTHON || path.join(REPO_ROOT, ".venv", "bin", "python");
const DATA_DIR = process.env.NOVEL_WRITER_DATA_DIR || path.join(REPO_ROOT, ".temp", "sessions");
const LOG_DIR = process.env.NOVEL_WRITER_LOG_DIR || path.join(REPO_ROOT, ".temp", "logs");
const DEV_URL = process.env.VITE_DEV_SERVER_URL || "";
const IS_DEV = Boolean(DEV_URL);

// Keep Chromium profiles, caches and crash dumps inside the project runtime
// area. This also makes the app run in restricted local sandboxes where
// ~/Library is not writable.
const RUNTIME_DIR = path.join(REPO_ROOT, ".temp", "electron");
fs.mkdirSync(RUNTIME_DIR, { recursive: true });
app.setPath("userData", process.env.NOVEL_WRITER_PROFILE_DIR || path.join(RUNTIME_DIR, "profile"));
app.setPath("crashDumps", path.join(RUNTIME_DIR, "crashes"));

// A second window would share the same session directory but have its own
// backend process and job locks. Keep one writer per local library.
const GOT_SINGLE_INSTANCE_LOCK = app.requestSingleInstanceLock();
if (!GOT_SINGLE_INSTANCE_LOCK) {
  app.quit();
}
app.on("second-instance", () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
});

// The agent-development sandbox cannot initialize Chromium's setuid
// sandbox. Disable it only in that environment (or when explicitly asked);
// a normal packaged app keeps Chromium sandboxing enabled.
if (process.env.DSH_SESSION_ID || process.env.NOVEL_WRITER_NO_SANDBOX === "1") {
  app.commandLine.appendSwitch("no-sandbox");
  app.commandLine.appendSwitch("disable-gpu");
}

let mainWindow = null;
let backendProcess = null;
let backendPort = 0;
let backendToken = "";
let logStream = null;
let quitting = false;

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => resolve(address.port));
    });
  });
}

function startBackend() {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.mkdirSync(LOG_DIR, { recursive: true });
  logStream = fs.createWriteStream(path.join(LOG_DIR, "backend.log"), { flags: "a" });
  logStream.write(`\n--- ${new Date().toISOString()} backend start ---\n`);
  const args = [
    "-m",
    "backend.app.main",
    "--port",
    String(backendPort),
    "--data-dir",
    DATA_DIR,
  ];
  if (IS_DEV && process.env.NOVEL_WRITER_FAKE_LLM !== "0") {
    // Dev UX: allow a deterministic demo if no key is configured. Real mode
    // remains the default in packaged builds.
    if (process.env.NOVEL_WRITER_FAKE_LLM === "1") args.push("--fake-llm");
  }
  backendProcess = spawn(PYTHON, args, {
    cwd: REPO_ROOT,
    env: {
      ...process.env,
      NOVEL_WRITER_DATA_DIR: DATA_DIR,
      NOVEL_WRITER_LOG_DIR: LOG_DIR,
      NOVEL_WRITER_TOKEN: backendToken,
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  backendProcess.stdout.on("data", (chunk) => logStream.write(chunk));
  backendProcess.stderr.on("data", (chunk) => logStream.write(chunk));
  backendProcess.on("error", (error) => {
    logStream.write(`backend spawn error: ${String(error)}\n`);
    if (!quitting) console.error("backend spawn error", error);
  });
  backendProcess.on("exit", (code, signal) => {
    if (quitting) return;
    const message = `Novel Writer 后端已退出（code=${code}, signal=${signal}）。日志：${path.join(LOG_DIR, "backend.log")}`;
    console.error(message);
    if (app.isReady()) dialog.showErrorBox("后端退出", message);
  });
}

async function waitForHealth(timeoutMs = 90000) {
  const start = Date.now();
  const url = `http://127.0.0.1:${backendPort}/health`;
  while (Date.now() - start < timeoutMs) {
    try {
      const response = await fetch(url);
      if (response.ok) return await response.json();
    } catch (_error) {
      // Backend is still starting.
    }
    await new Promise((resolve) => setTimeout(resolve, 350));
  }
  throw new Error(`后端未在 ${timeoutMs / 1000} 秒内就绪：${url}`);
}

function isInside(parent, candidate) {
  const relative = path.relative(parent, candidate);
  return relative && !relative.startsWith("..") && !path.isAbsolute(relative);
}

async function saveExport(sourcePath, suggestedName) {
  if (!sourcePath || !suggestedName) return { ok: false, error: "缺少导出文件信息。" };
  const resolved = path.resolve(sourcePath);
  const exportRoot = path.resolve(DATA_DIR);
  if (!isInside(exportRoot, resolved) || !resolved.includes(`${path.sep}exports${path.sep}`)) {
    return { ok: false, error: "拒绝访问项目导出目录之外的路径。" };
  }
  if (!fs.existsSync(resolved)) return { ok: false, error: "导出文件不存在。" };
  const result = await dialog.showSaveDialog(mainWindow, {
    title: "保存小说",
    defaultPath: path.join(app.getPath("documents"), suggestedName),
    filters: [
      { name: "文本", extensions: ["txt"] },
      { name: "PDF", extensions: ["pdf"] },
      { name: "EPUB", extensions: ["epub"] },
      { name: "所有文件", extensions: ["*"] },
    ],
  });
  if (result.canceled || !result.filePath) return { ok: false, canceled: true };
  fs.copyFileSync(resolved, result.filePath);
  return { ok: true, path: result.filePath };
}

function buildMenu() {
  const isMac = process.platform === "darwin";
  const template = [
    ...(isMac
      ? [
          {
            label: app.name,
            submenu: [
              { role: "about" },
              { type: "separator" },
              { role: "hide" },
              { role: "hideOthers" },
              { role: "unhide" },
              { type: "separator" },
              { role: "quit" },
            ],
          },
        ]
      : []),
    {
      label: "编辑",
      submenu: [
        { role: "undo", label: "撤销" },
        { role: "redo", label: "重做" },
        { type: "separator" },
        { role: "cut", label: "剪切" },
        { role: "copy", label: "复制" },
        { role: "paste", label: "粘贴" },
        { role: "selectAll", label: "全选" },
      ],
    },
    {
      label: "视图",
      submenu: [
        { role: "reload", label: "重新加载" },
        { role: "toggleDevTools", label: IS_DEV ? "开发者工具" : "调试工具" },
        { type: "separator" },
        { role: "resetZoom", label: "实际大小" },
        { role: "zoomIn", label: "放大" },
        { role: "zoomOut", label: "缩小" },
      ],
    },
    {
      label: "项目",
      submenu: [
        {
          label: "打开数据目录",
          click: () => shell.openPath(DATA_DIR),
        },
        {
          label: "打开后端日志",
          click: () => shell.openPath(path.join(LOG_DIR, "backend.log")),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

ipcMain.on("app:runtime", (event) => {
  event.returnValue = {
    apiBase: `http://127.0.0.1:${backendPort}/api`,
    token: backendToken,
    version: app.getVersion(),
    platform: process.platform,
  };
});

async function createWindow() {
  const preload = path.join(__dirname, "preload.js");
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 930,
    minWidth: 1120,
    minHeight: 720,
    show: false,
    backgroundColor: "#f3eee3",
    titleBarStyle: "hiddenInset",
    trafficLightPosition: { x: 18, y: 18 },
    webPreferences: {
      preload,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  mainWindow.once("ready-to-show", () => mainWindow.show());
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, url) => {
    const allowed = IS_DEV ? url.startsWith(DEV_URL) : url.startsWith("file://");
    if (!allowed) {
      event.preventDefault();
      if (/^https?:/i.test(url)) shell.openExternal(url);
    }
  });
  if (IS_DEV) {
    await mainWindow.loadURL(DEV_URL);
  } else {
    await mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
  if (IS_DEV && process.env.NOVEL_WRITER_DEVTOOLS === "1") {
    mainWindow.webContents.openDevTools({ mode: "detach" });
  }
}

async function bootstrap() {
  backendPort = await freePort();
  backendToken = crypto.randomBytes(24).toString("hex");
  startBackend();
  const health = await waitForHealth();
  console.log(`[novel-writer] backend ${health.version} on ${backendPort}, model=${health.model}`);
  buildMenu();
  await createWindow();
  app.on("activate", async () => {
    if (BrowserWindow.getAllWindows().length === 0) await createWindow();
  });
}

ipcMain.handle("dialog:save-export", async (_event, sourcePath, suggestedName) => {
  try {
    return await saveExport(sourcePath, suggestedName);
  } catch (error) {
    return { ok: false, error: String(error) };
  }
});

ipcMain.handle("app:open-data-dir", async () => shell.openPath(DATA_DIR));

if (GOT_SINGLE_INSTANCE_LOCK) {
  app.whenReady().then(bootstrap).catch((error) => {
    console.error(error);
    dialog.showErrorBox("Novel Writer 启动失败", String(error));
    app.quit();
  });
}

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  quitting = true;
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill("SIGTERM");
  }
  if (logStream) logStream.end();
});

process.on("uncaughtException", (error) => {
  console.error("uncaught exception", error);
});
