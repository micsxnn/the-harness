const { app, BrowserWindow, Menu, shell, dialog } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

let mainWindow = null;
let server = null;
let serverOutput = "";
let serverError = "";
let appUrl = "";
let quitting = false;

const isPackaged = app.isPackaged;

function pythonCommand() {
  if (isPackaged) {
    const command = path.join(process.resourcesPath, "python", "the-harness");
    return { command, args: ["--web", "--no-browser", "--port", "0"], cwd: path.dirname(command) };
  }
  return {
    command: process.env.PYTHON || "python3",
    args: ["-u", "-m", "the_harness", "--web", "--no-browser", "--port", "0"],
    cwd: path.join(__dirname, ".."),
  };
}

function startServer() {
  return new Promise((resolve, reject) => {
    const { command, args, cwd } = pythonCommand();
    if (isPackaged) {
      try { fs.chmodSync(command, 0o755); } catch { /* o AppImage já preserva o modo */ }
    }
    server = spawn(command, args, {
      cwd,
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    });
    const checkUrl = () => {
      const match = serverOutput.match(/https?:\/\/127\.0\.0\.1:\d+\/\?token=[A-Za-z0-9_-]+/);
      if (match && !appUrl) {
        appUrl = match[0];
        resolve(appUrl);
      }
    };
    server.stdout.on("data", (chunk) => {
      serverOutput += chunk.toString();
      checkUrl();
    });
    server.stderr.on("data", (chunk) => {
      serverError += chunk.toString();
      process.stderr.write(chunk);
    });
    server.on("error", reject);
    server.on("exit", (code, signal) => {
      if (!appUrl) {
        reject(new Error(`O servidor local encerrou (${code || signal}).\n${serverError || serverOutput}`));
        return;
      }
      if (!quitting) {
        dialog.showErrorBox("The Harness", "O servidor local encerrou. Feche o app e abra de novo.");
      }
    });
    setTimeout(() => {
      if (!appUrl) reject(new Error(`O servidor local não respondeu.\n${serverError || serverOutput}`));
    }, 20000);
  });
}

function createWindow(url) {
  const origin = new URL(url).origin;
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 960,
    minHeight: 640,
    show: false,
    backgroundColor: "#E2E3D9",
    title: "The Harness",
    icon: path.join(__dirname, "icon.png"),
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  mainWindow.loadURL(url);
  mainWindow.once("ready-to-show", () => mainWindow.show());
  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:/i.test(target)) shell.openExternal(target);
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, target) => {
    try {
      if (new URL(target).origin !== origin) {
        event.preventDefault();
        if (/^https?:/i.test(target)) shell.openExternal(target);
      }
    } catch {
      event.preventDefault();
    }
  });
  mainWindow.on("closed", () => { mainWindow = null; });
}

function stopServer() {
  quitting = true;
  if (!server || server.killed) return;
  try { server.kill("SIGTERM"); } catch { /* já saiu */ }
  setTimeout(() => {
    try { if (server && !server.killed) server.kill("SIGKILL"); } catch { /* já saiu */ }
  }, 3000);
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!mainWindow) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  });
  const fail = (error) => {
    const message = String((error && error.stack) || error);
    console.error(message);
    try { fs.writeFileSync(path.join(app.getPath("userData"), "crash.log"), message); } catch { /* sem log */ }
    dialog.showErrorBox("The Harness", message);
    app.quit();
  };
  process.on("uncaughtException", fail);
  process.on("unhandledRejection", fail);

  app.whenReady().then(async () => {
    app.setName("The Harness");
    Menu.setApplicationMenu(null);
    try {
      const url = await startServer();
      createWindow(url);
    } catch (error) {
      fail(error);
    }
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", stopServer);
  app.on("will-quit", stopServer);
}
