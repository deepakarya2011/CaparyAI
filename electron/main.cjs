'use strict';

const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');

const APP_NAME = 'CaparyAI';
const APP_VERSION = app.getVersion() || '2.0.0';
const BACKEND_HOST = '127.0.0.1';
const HEALTH_TIMEOUT_MS = 45000;

let splashWindow = null;
let mainWindow = null;
let backendProc = null;
let backendPort = null;
let backendUrl = null;
let isQuitting = false;
let startupInProgress = false;
let healthTimer = null;
let lastBackendStderr = [];

function getUserDataRoot() {
  if (process.platform === 'win32' && process.env.LOCALAPPDATA) {
    return path.join(process.env.LOCALAPPDATA, APP_NAME);
  }
  return app.getPath('userData');
}

const USER_DATA_ROOT = getUserDataRoot();
const DATA_DIR = path.join(USER_DATA_ROOT, 'data');
const STORAGE_DIR = path.join(USER_DATA_ROOT, 'storage');
const LOGS_DIR = path.join(USER_DATA_ROOT, 'logs');
const ENV_PATH = path.join(USER_DATA_ROOT, '.env');
const CONFIG_PATH = path.join(USER_DATA_ROOT, 'config.json');
const DESKTOP_LOG = path.join(LOGS_DIR, 'desktop.log');
const BACKEND_LOG = path.join(LOGS_DIR, 'backend.log');

function ensureDirs() {
  for (const dir of [USER_DATA_ROOT, DATA_DIR, STORAGE_DIR, LOGS_DIR]) {
    fs.mkdirSync(dir, { recursive: true });
  }
}

function logDesktop(msg) {
  try {
    ensureDirs();
    const line = `[${new Date().toISOString()}] ${msg}\n`;
    fs.appendFileSync(DESKTOP_LOG, line, 'utf8');
  } catch {
    // ignore logging failure
  }
}

function appendBackendLog(chunk) {
  try {
    fs.appendFileSync(BACKEND_LOG, chunk);
  } catch {
    // ignore
  }
}

function getAppRoot() {
  return app.isPackaged ? process.resourcesPath : path.resolve(__dirname, '..');
}

function getBackendDir() {
  return path.join(getAppRoot(), 'backend');
}

function getFrontendDistDir() {
  return path.join(getAppRoot(), 'frontend', 'dist');
}

function getIconPath() {
  const candidates = [
    path.join(app.isPackaged ? process.resourcesPath : path.resolve(__dirname, '..'), 'build', 'icon.ico'),
    path.resolve(__dirname, '..', 'build', 'icon.ico'),
    path.resolve(__dirname, '..', 'frontend', 'public', 'favicon.ico'),
  ];
  return candidates.find((p) => fs.existsSync(p));
}

function loadDesktopConfig() {
  try {
    if (fs.existsSync(CONFIG_PATH)) {
      return JSON.parse(fs.readFileSync(CONFIG_PATH, 'utf8'));
    }
  } catch {
    // ignore corrupt config
  }
  return {};
}

function sendSplashStatus(payload) {
  if (splashWindow && !splashWindow.isDestroyed()) {
    splashWindow.webContents.send('capary:status', payload);
  }
}

function findFreePort() {
  const pinned = Number(process.env.CAPARY_BACKEND_PORT || 0);
  if (pinned > 0 && pinned < 65536) {
    return Promise.resolve(pinned);
  }
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, BACKEND_HOST, () => {
      const addr = server.address();
      const port = addr && typeof addr === 'object' ? addr.port : 8000;
      server.close(() => resolve(port));
    });
  });
}

function canImportBackendDeps(pythonExe, extraArgs = []) {
  try {
    const res = spawnSync(
      pythonExe,
      [...extraArgs, '-c', 'import fastapi, uvicorn'],
      { windowsHide: true, timeout: 8000, stdio: 'ignore' },
    );
    return res.status === 0;
  } catch {
    return false;
  }
}

function findPythonExecutable() {
  const cfg = loadDesktopConfig();
  const candidates = [];

  if (process.env.CAPARY_PYTHON_PATH) {
    candidates.push({ exe: process.env.CAPARY_PYTHON_PATH, args: [] });
  }
  if (cfg.pythonPath) {
    candidates.push({ exe: cfg.pythonPath, args: [] });
  }

  candidates.push({ exe: 'python', args: [] });

  if (process.platform === 'win32') {
    const localApp = process.env.LOCALAPPDATA || '';
    const pyRoot = path.join(localApp, 'Programs', 'Python');
    if (fs.existsSync(pyRoot)) {
      try {
        for (const entry of fs.readdirSync(pyRoot).sort().reverse()) {
          const exe = path.join(pyRoot, entry, 'python.exe');
          if (fs.existsSync(exe)) candidates.push({ exe, args: [] });
        }
      } catch {
        // ignore
      }
    }
    for (const ver of ['Python313', 'Python312', 'Python311', 'Python310']) {
      const exe = path.join('C:\\', ver, 'python.exe');
      if (fs.existsSync(exe)) candidates.push({ exe, args: [] });
    }
    candidates.push({ exe: 'py', args: ['-3'] });
  } else {
    candidates.push({ exe: 'python3', args: [] });
  }

  const seen = new Set();
  for (const cand of candidates) {
    const key = `${cand.exe}|${cand.args.join(' ')}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (canImportBackendDeps(cand.exe, cand.args)) {
      logDesktop(`Selected Python runtime: ${cand.exe} ${cand.args.join(' ')}`);
      return cand;
    }
  }
  return null;
}

function httpGetJson(url, timeoutMs = 2000) {
  return new Promise((resolve, reject) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      let body = '';
      res.on('data', (d) => { body += d; });
      res.on('end', () => {
        if (res.statusCode && res.statusCode >= 200 && res.statusCode < 300) {
          try {
            resolve(JSON.parse(body));
          } catch {
            resolve({ status: 'ok' });
          }
        } else {
          reject(new Error(`HTTP ${res.statusCode}`));
        }
      });
    });
    req.on('timeout', () => {
      req.destroy(new Error('timeout'));
    });
    req.on('error', reject);
  });
}

async function waitForBackend(url, timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (isQuitting) return false;
    if (!backendProc || backendProc.exitCode !== null) {
      throw new Error(
        `Backend exited unexpectedly (code ${backendProc ? backendProc.exitCode : 'unknown'}).\n` +
        (lastBackendStderr.slice(-6).join('\n') || 'Check backend.log for details.')
      );
    }
    try {
      const data = await httpGetJson(`${url}/api/system/health`, 1500);
      if (data && data.status === 'ok') return true;
    } catch {
      // retry shortly
    }
    await new Promise((r) => setTimeout(r, 350));
  }
  throw new Error(
    `Timed out waiting for backend at ${url} after ${Math.round(timeoutMs / 1000)}s.\n` +
    (lastBackendStderr.slice(-6).join('\n') || 'Check backend.log for details.')
  );
}

function killBackendProcessTree() {
  if (healthTimer) {
    clearInterval(healthTimer);
    healthTimer = null;
  }
  const proc = backendProc;
  backendProc = null;
  if (!proc || !proc.pid) return;
  const pid = proc.pid;
  logDesktop(`Stopping backend process tree (PID ${pid})`);
  try {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], {
        windowsHide: true,
        stdio: 'ignore',
        timeout: 8000,
      });
    } else {
      proc.kill('SIGTERM');
    }
  } catch (err) {
    logDesktop(`Error stopping backend PID ${pid}: ${err.message}`);
  }
}

function startHealthMonitor() {
  if (healthTimer) clearInterval(healthTimer);
  let failures = 0;
  healthTimer = setInterval(async () => {
    if (isQuitting || !backendUrl || !mainWindow || mainWindow.isDestroyed()) return;
    try {
      await httpGetJson(`${backendUrl}/api/system/health`, 2500);
      failures = 0;
    } catch {
      failures += 1;
      if (failures >= 4 && (!backendProc || backendProc.exitCode !== null)) {
        clearInterval(healthTimer);
        healthTimer = null;
        logDesktop('Backend health check failed and process is no longer running.');
        const choice = await dialog.showMessageBox(mainWindow, {
          type: 'error',
          title: 'CaparyAI Backend Stopped',
          message: 'The local CaparyAI engine stopped unexpectedly.',
          detail: `Logs are available at:\n${BACKEND_LOG}`,
          buttons: ['Restart Engine', 'Quit'],
          defaultId: 0,
          cancelId: 1,
        });
        if (choice.response === 0) {
          startApplication();
        } else {
          app.quit();
        }
      }
    }
  }, 5000);
}

function createSplashWindow() {
  if (splashWindow && !splashWindow.isDestroyed()) return splashWindow;
  splashWindow = new BrowserWindow({
    width: 460,
    height: 360,
    frame: false,
    transparent: false,
    resizable: false,
    center: true,
    show: true,
    backgroundColor: '#040808',
    icon: getIconPath(),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
    },
  });
  splashWindow.loadFile(path.join(__dirname, 'splash.html'));
  splashWindow.on('closed', () => { splashWindow = null; });
  return splashWindow;
}

function createMainWindow(url) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadURL(url);
    return mainWindow;
  }
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    show: false,
    title: APP_NAME,
    backgroundColor: '#040808',
    autoHideMenuBar: true,
    icon: getIconPath(),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:\/\//i.test(target) && !target.startsWith(backendUrl)) {
      shell.openExternal(target);
      return { action: 'deny' };
    }
    return { action: 'allow' };
  });

  mainWindow.once('ready-to-show', () => {
    if (splashWindow && !splashWindow.isDestroyed()) {
      splashWindow.close();
    }
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  mainWindow.loadURL(url);
  return mainWindow;
}

async function startApplication() {
  if (startupInProgress) return;
  startupInProgress = true;
  lastBackendStderr = [];

  try {
    ensureDirs();
    createSplashWindow();
    sendSplashStatus({ message: 'Checking Python AI runtime…' });

    const python = findPythonExecutable();
    if (!python) {
      throw new Error(
        'Could not find a Python runtime with CaparyAI backend packages (fastapi, uvicorn).\n\n' +
        'Install Python 3.10+ and run:\n  pip install -r backend/requirements.txt\n' +
        `Or configure "pythonPath" in:\n  ${CONFIG_PATH}`
      );
    }

    const backendDir = getBackendDir();
    const runServerScript = path.join(backendDir, 'run_server.py');
    const distDir = getFrontendDistDir();

    if (!fs.existsSync(runServerScript)) {
      throw new Error(`Backend launcher not found: ${runServerScript}`);
    }
    if (!fs.existsSync(path.join(distDir, 'index.html'))) {
      throw new Error(`Built frontend not found: ${distDir}\nRun "npm run build" before launching.`);
    }

    sendSplashStatus({ message: 'Selecting secure local port…' });
    killBackendProcessTree();
    backendPort = await findFreePort();
    backendUrl = `http://${BACKEND_HOST}:${backendPort}`;

    const childEnv = {
      ...process.env,
      CAPARY_DATA_DIR: DATA_DIR,
      CAPARY_STORAGE_DIR: STORAGE_DIR,
      CAPARY_ENV_PATH: ENV_PATH,
      CAPARY_FRONTEND_DIST: distDir,
      CAPARY_SERVE_FRONTEND: '1',
      PYTHONUNBUFFERED: '1',
    };

    const hfDefault = path.join(os.homedir(), '.cache', 'huggingface');
    if (!childEnv.HF_HOME && fs.existsSync(hfDefault)) {
      childEnv.HF_HOME = hfDefault;
    }

    const logHeader = `\n=== CaparyAI backend start ${new Date().toISOString()} port=${backendPort} ===\n`;
    appendBackendLog(logHeader);
    logDesktop(`Spawning backend: ${python.exe} ${[...python.args, runServerScript, '--host', BACKEND_HOST, '--port', String(backendPort)].join(' ')}`);

    sendSplashStatus({ message: 'Starting local CaparyAI engine…' });
    backendProc = spawn(
      python.exe,
      [...python.args, runServerScript, '--host', BACKEND_HOST, '--port', String(backendPort)],
      {
        cwd: backendDir,
        env: childEnv,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
      },
    );

    backendProc.stdout.on('data', (buf) => {
      appendBackendLog(buf);
    });
    backendProc.stderr.on('data', (buf) => {
      const text = buf.toString('utf8');
      appendBackendLog(buf);
      for (const line of text.split(/\r?\n/)) {
        if (line.trim()) {
          lastBackendStderr.push(line.trim());
          if (lastBackendStderr.length > 30) lastBackendStderr.shift();
        }
      }
    });
    backendProc.on('exit', (code, signal) => {
      logDesktop(`Backend exited (code=${code}, signal=${signal})`);
    });

    sendSplashStatus({ message: 'Waiting for engine health check…' });
    await waitForBackend(backendUrl, HEALTH_TIMEOUT_MS);

    sendSplashStatus({ message: 'Opening CaparyAI Studio…' });
    logDesktop(`Backend ready at ${backendUrl}`);
    createMainWindow(backendUrl);
    startHealthMonitor();
  } catch (err) {
    logDesktop(`Startup failed: ${err.message}`);
    sendSplashStatus({
      message: 'Startup failed',
      error: err.message || String(err),
    });
  } finally {
    startupInProgress = false;
  }
}

// Single-instance lock
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const win = mainWindow || splashWindow;
    if (win && !win.isDestroyed()) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  ipcMain.handle('capary:get-app-info', () => ({
    name: APP_NAME,
    version: APP_VERSION,
    backendUrl,
    userDataDir: USER_DATA_ROOT,
    dataDir: DATA_DIR,
    storageDir: STORAGE_DIR,
    logsDir: LOGS_DIR,
    isPackaged: app.isPackaged,
  }));

  ipcMain.handle('capary:open-external', (_e, url) => {
    if (typeof url === 'string' && /^https?:\/\//i.test(url)) {
      return shell.openExternal(url);
    }
    return null;
  });

  ipcMain.handle('capary:open-user-data-dir', () => {
    ensureDirs();
    return shell.openPath(USER_DATA_ROOT);
  });

  ipcMain.handle('capary:open-logs-dir', () => {
    ensureDirs();
    return shell.openPath(LOGS_DIR);
  });

  ipcMain.handle('capary:retry-startup', () => {
    startApplication();
  });

  ipcMain.handle('capary:quit-app', () => {
    app.quit();
  });

  app.whenReady().then(startApplication);

  app.on('before-quit', () => {
    isQuitting = true;
    killBackendProcessTree();
  });

  app.on('window-all-closed', () => {
    isQuitting = true;
    killBackendProcessTree();
    app.quit();
  });

  process.on('SIGINT', () => {
    isQuitting = true;
    killBackendProcessTree();
    app.quit();
  });

  process.on('SIGTERM', () => {
    isQuitting = true;
    killBackendProcessTree();
    app.quit();
  });
}
