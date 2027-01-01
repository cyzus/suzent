/**
 * Suzent desktop: one window over the local Python backend.
 *
 * The frontend is served from the `suzent://app` scheme (or the Vite dev
 * server), finds the backend port through the bridge, and talks to it over
 * loopback HTTP. Closing the window hides to the tray on Windows and macOS
 * per the user's close preference; quitting stops a backend this app owns.
 */

import {
  BrowserWindow,
  Notification,
  app,
  dialog,
  globalShortcut,
  ipcMain,
  nativeTheme,
  net,
  protocol,
  shell,
  webContents,
  type IpcMainInvokeEvent,
  type OpenDialogOptions,
  type WebContents,
} from 'electron';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { AgentBrowser } from './agentBrowser';
import { AgentBrowserLink } from './agentBrowserLink';
import { Backend, StartupFailure, type StartupError } from './backend';
import { DesktopOverlay } from './desktopOverlay';
import { dictate } from './dictation';
import { buildOverlayHtml, OVERLAY_CSP } from './desktopOverlayPage';
import {
  decideClose,
  loadCloseAction,
  parseCloseAction,
  saveCloseAction,
  supportsTray,
  trayHostFor,
} from './closeAction';
import { EmbeddedPages, isWebUrl } from './embeddedPages';
import { fetchHealth, isSuzentOk, SERVICE_PORT } from './health';
import { installShim } from './cliShim';
import { bundledPythonEnv, resolveLayout, type Layout } from './layout';
import { dismissMigrationNotice, readMigrationNotice } from './migrationNotice';
import {
  NotificationCenter,
  parseNotificationActions,
  parseNotificationId,
  parseNotificationTarget,
} from './notifications';
import { extractJsonPayload, runServiceCli } from './service';
import { decideSecondInstance } from './secondInstance';
import { keepShellLog } from './shellLog';
import {
  runStartupTask,
  storeHelperPath,
  storeServiceStatus,
  type StartupTaskAction,
} from './storeStartup';
import { SuzentTray } from './tray';
import { resolveNativeThemeSource, windowsTitleBarOverlay } from './titleBarOverlay';
import { isPortableLinuxApp, PortableUpdater } from './portableUpdater';
import { DesktopUpdater, type UpdaterLike } from './updater';
import { verifyUser } from './userVerification';

const APP_ID = 'com.suzent.app';
const SCHEME = 'suzent';
const APP_ORIGIN = `${SCHEME}://app`;
const CLOSE_PROMPT_ACK_MS = 1500;
const NATIVE_WINDOWS_CONTROLS_FLAG = '--suzent-native-windows-controls';
const CSP = [
  "default-src 'self'",
  "connect-src 'self' blob: data: http://localhost:* ws://localhost:* http://127.0.0.1:* ws://127.0.0.1:*",
  "img-src 'self' data: blob: http://localhost:* http://127.0.0.1:*",
  "frame-src 'self' http://localhost:* http://127.0.0.1:*",
  "media-src 'self' blob: http://localhost:* http://127.0.0.1:*",
  "style-src 'self' 'unsafe-inline'",
  "font-src 'self' data:",
].join('; ');

protocol.registerSchemesAsPrivileged([
  {
    scheme: SCHEME,
    privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true },
  },
]);

const layout: Layout = resolveLayout({
  resourcesPath: process.resourcesPath,
  appPath: app.getAppPath(),
  isPackaged: app.isPackaged,
  platform: process.platform,
  env: process.env,
  home: os.homedir(),
});
const host = trayHostFor(process.platform);
const appVersion = app.getVersion();
keepShellLog(layout.dataDir);
console.log(`Suzent ${appVersion} (${layout.mode}) starting from ${process.execPath}`);

let mainWindow: BrowserWindow | null = null;
const chatWindows = new Set<BrowserWindow>();

function notifyMainWindowVisibility(visible: boolean): void {
  for (const win of chatWindows) {
    if (!win.isDestroyed()) win.webContents.send('suzent:event', 'main-window-visible', visible);
  }
}
const embedded = new WeakMap<BrowserWindow, EmbeddedPages>();

function senderWindow(event: IpcMainInvokeEvent): BrowserWindow {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win) throw new Error('Window has closed');
  return win;
}
let agentBrowser: AgentBrowser | null = null;
const browserPanels = new Map<BrowserWindow, Record<string, number> | undefined>();
let browserOwner: BrowserWindow | null = null;

function activateBrowserPanel(win: BrowserWindow): boolean {
  if (!agentBrowser || !browserPanels.has(win) || win.isDestroyed()) return false;
  browserOwner = win;
  agentBrowser.attachTo(win);
  return agentBrowser.show(browserPanels.get(win));
}

function releaseBrowserPanel(win: BrowserWindow): void {
  browserPanels.delete(win);
  if (browserOwner !== win) return;
  browserOwner = null;
  agentBrowser?.hide();
  if (!mainWindow || mainWindow.isDestroyed() || exiting) return;
  const next = [...browserPanels.keys()].find((candidate) => !candidate.isDestroyed());
  if (next) activateBrowserPanel(next);
  else agentBrowser?.attachTo(mainWindow);
}
let agentLink: AgentBrowserLink | null = null;
let desktopOverlay: DesktopOverlay | null = null;
let tray: SuzentTray | null = null;
let backend: Backend | null = null;
let startup: Promise<void> | null = null;
let startupError: StartupError | null = null;
let exiting = false;
/** A restart or update will open the app again once it has quit. */
let relaunching = false;
let backendStopped = false;
let promptSeq = 0;
let promptAcked = 0;
let notificationCenter: NotificationCenter | null = null;
const shortcuts = new Set<string>();

function iconPath(name: string): string {
  return path.join(app.getAppPath(), 'icons', name);
}

/** `suzent` in a terminal on macOS and Linux; the Windows installer does its own. */
function installCliCommand(): void {
  if (layout.mode !== 'bundled' || process.platform === 'win32') return;
  try {
    const result = installShim(
      path.join(app.getPath('home'), '.local', 'bin'),
      app.getPath('exe'),
      process.resourcesPath,
      process.env
    );
    if (result === 'skipped-foreign') {
      console.warn('~/.local/bin/suzent belongs to another install; leaving it as it is.');
    }
  } catch (error) {
    console.warn('Could not install the suzent command:', error);
  }
}

function frontendDir(): string {
  const packaged = path.join(app.getAppPath(), 'frontend');
  if (fs.existsSync(path.join(packaged, 'index.html'))) return packaged;
  return path.join(layout.sourceRoot ?? process.cwd(), 'frontend', 'dist');
}

function emit(name: string, payload?: unknown): void {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('suzent:event', name, payload);
  }
}

function ownsWebContents(win: BrowserWindow, target: WebContents): boolean {
  if (win.webContents === target) return true;
  const stack: unknown[] = [...(win.contentView?.children ?? [])];
  while (stack.length > 0) {
    const node = stack.pop() as { webContents?: WebContents; children?: unknown[] } | undefined;
    if (node?.webContents === target) return true;
    if (Array.isArray(node?.children)) stack.push(...node.children);
  }
  return false;
}

function isMainWindowForeground(): boolean {
  const win = mainWindow;
  if (!win || win.isDestroyed() || !win.isVisible() || win.isMinimized()) {
    return false;
  }
  if (win.isFocused() || BrowserWindow.getFocusedWindow() === win) {
    return true;
  }
  const focused = webContents.getFocusedWebContents();
  if (focused && !focused.isDestroyed()) {
    if (BrowserWindow.fromWebContents(focused) === win || ownsWebContents(win, focused)) {
      return true;
    }
  }
  return false;
}

function syncOverlayForeground(): void {
  desktopOverlay?.setAppForeground(isMainWindowForeground());
}

function reveal(window = mainWindow): void {
  if (!window) return;
  window.show();
  if (window.isMinimized()) window.restore();
  if (process.platform === 'darwin') app.focus({ steal: true });
  window.focus();
}

function quit(): void {
  exiting = true;
  app.quit();
}

/** Takes the window and tray away at once, so a quit waiting on the backend looks finished. */
function disappear(): void {
  desktopOverlay?.destroy();
  desktopOverlay = null;
  tray?.destroy();
  for (const window of BrowserWindow.getAllWindows()) {
    if (!window.isDestroyed()) window.hide();
  }
}

async function publishPort(port: number): Promise<void> {
  const window = mainWindow;
  if (!window || window.isDestroyed()) return;
  await window.webContents.executeJavaScript(
    `window.__SUZENT_BACKEND_PORT__ = ${port};
try { sessionStorage.setItem('SUZENT_PORT', '${port}'); } catch (e) {}
try { localStorage.removeItem('SUZENT_PORT'); } catch (e) {}`
  );
  emit('backend-ready', port);
  agentLink?.reconnect();
}

let startupAbort: AbortController | null = null;

/**
 * Starts (or attaches to) the backend. `restartPort` starts an owned backend
 * on the port the one that just asked to restart was using, so the window
 * and its open chats keep talking to the same address.
 */
function startBackend(restartPort?: number): Promise<void> {
  if (startup) return startup;
  startup = (async () => {
    if (backend && (await backend.isRunning())) return;
    backend = null;
    startupError = null;
    try {
      startupAbort = new AbortController();
      const options = { layout, appVersion, signal: startupAbort.signal };
      const next = restartPort
        ? await Backend.start(restartPort, options)
        : await Backend.connect(options);
      backend = next;
      next.onRestartRequested(() => {
        if (exiting || backend !== next) return;
        console.log(`Backend asked to restart; starting it again on port ${next.port}`);
        backend = null;
        void startBackend(next.port);
      });
      console.log(`Backend ${next.owned ? 'started' : 'attached'} on port ${next.port}`);
      await publishPort(next.port);
    } catch (error) {
      const failure =
        error instanceof StartupFailure
          ? error.toJSON()
          : { message: error instanceof Error ? error.message : String(error), recoverable: true };
      startupError = failure;
      console.error(`Failed to start backend: ${failure.message}`);
      emit('backend-error', failure);
    }
  })().finally(() => {
    startup = null;
    startupAbort = null;
  });
  return startup;
}

async function stopBackend(): Promise<void> {
  const current = backend;
  backend = null;
  await current?.stop();
}

function ensureNotificationCenter(): NotificationCenter {
  if (!notificationCenter) {
    notificationCenter = new NotificationCenter({
      iconPath: iconPath('128x128.png'),
      isSupported: () => Notification.isSupported(),
      createNotification: (options) => new Notification(options),
      registerWindowsActivation:
        process.platform === 'win32' && typeof Notification.handleActivation === 'function'
          ? (cb) => Notification.handleActivation(cb)
          : undefined,
      onClick: (target) => {
        reveal();
        if (target) emit('notification-clicked', target);
      },
      onAction: (payload) => {
        emit('notification-action', payload);
      },
    });
  }
  return notificationCenter;
}

async function serviceStatus(): Promise<string> {
  if (process.windowsStore) return storeStartup('status');
  return extractJsonPayload(await runServiceCli(layout, 'uv', ['status', '--json']));
}

/** The Store package starts at login through its StartupTask, not a service. */
async function storeStartup(action: StartupTaskAction): Promise<string> {
  const task = await runStartupTask(storeHelperPath(process.resourcesPath), action);
  if (action === 'enable' && !task.enabled) {
    throw new Error(task.error ?? 'Windows left start at login off.');
  }
  const ready = backend ? await backend.isRunning() : false;
  return storeServiceStatus(task, backend ? { port: backend.port, ready } : null, appVersion);
}

async function setServiceEnabled(enabled: boolean): Promise<string> {
  if (process.windowsStore) return storeStartup(enabled ? 'enable' : 'disable');
  if (enabled) {
    await runServiceCli(layout, 'uv', ['install']);
    return serviceStatus();
  }
  const wasAttached = backend !== null && !backend.owned;
  await runServiceCli(layout, 'uv', ['uninstall']);
  if (wasAttached) {
    // The window was using the service that was just removed: wait for its
    // port to close, then start an owned backend so the window keeps working.
    for (let attempt = 0; attempt < 30; attempt += 1) {
      if (!isSuzentOk(await fetchHealth(SERVICE_PORT))) break;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    backend = null;
    await startBackend();
  }
  return serviceStatus();
}

function desktopAbout(): Record<string, unknown> {
  const bundled = layout.mode === 'bundled';
  const distribution = process.windowsStore
    ? 'microsoft_store'
    : app.isPackaged
      ? 'github'
      : 'development';
  return {
    packaged: bundled,
    distribution,
    runtime: bundled ? 'bundled' : 'source',
    install_path: bundled ? path.dirname(app.getPath('exe')) : (layout.sourceRoot ?? ''),
    data_dir: layout.dataDir,
    app_version: appVersion,
  };
}

let updater: DesktopUpdater | null = null;

/** Installed builds update themselves; a development run is updated through git. */
function createUpdater(): DesktopUpdater | null {
  // The Microsoft Store updates its package itself.
  if (!app.isPackaged || layout.mode !== 'bundled' || process.windowsStore) return null;
  const engine: UpdaterLike = isPortableLinuxApp(app.getPath('exe'), process.platform, process.env)
    ? portableUpdater()
    : // Loaded only here: electron-updater reads app-update.yml on import.
      (require('electron-updater') as typeof import('electron-updater')).autoUpdater;
  return new DesktopUpdater(engine, {
    currentVersion: appVersion,
    dataDir: layout.dataDir,
    env: process.env,
    beforeInstall: async () => {
      exiting = true;
      // Before the first await: a launch while the backend stops must not
      // schedule a relaunch of the executable the installer is replacing.
      relaunching = true;
      // The service runs from this install's runtime, which the installer
      // replaces: stop it now and start it again from the new version.
      if (backend && !backend.owned) {
        try {
          await runServiceCli(layout, 'uv', ['stop']);
          fs.mkdirSync(path.dirname(restartServiceMarker()), { recursive: true });
          fs.writeFileSync(restartServiceMarker(), appVersion);
        } catch (error) {
          console.warn('Could not stop the background service before updating:', error);
        }
      }
      await stopBackend();
      backendStopped = true;
    },
    log: (message) => console.log(message),
  });
}

function portableUpdater(): PortableUpdater {
  if (!layout.python) throw new Error('The portable app has no bundled Python');
  return new PortableUpdater({
    python: layout.python,
    cwd: layout.dataDir,
    env: bundledPythonEnv(layout, process.env),
    relaunch: () => {
      app.relaunch();
      app.exit(0);
    },
    onQuit: (listener) => app.on('will-quit', listener),
  });
}

function restartServiceMarker(): string {
  return path.join(layout.dataDir, 'desktop', 'restart-service-after-update');
}

/** Starts the service an update stopped, before the window looks for a backend. */
async function restartServiceAfterUpdate(): Promise<void> {
  const marker = restartServiceMarker();
  if (!fs.existsSync(marker)) return;
  fs.rmSync(marker, { force: true });
  try {
    await runServiceCli(layout, 'uv', ['start']);
    const deadline = Date.now() + 30_000;
    while (Date.now() < deadline && !(await fetchHealth(SERVICE_PORT, 1000))) {
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  } catch (error) {
    console.warn('Could not restart the background service after updating:', error);
  }
}

function noUpdaterReason(): string {
  return process.windowsStore
    ? 'This Suzent is updated through the Microsoft Store.'
    : 'This build is updated through git: run `git pull`.';
}

async function updateStatus(): Promise<string> {
  if (!updater) return JSON.stringify({ current_version: appVersion, update_available: false });
  return JSON.stringify(await updater.check());
}

function stringArg(args: Record<string, unknown>, key: string): string {
  const value = args[key];
  if (typeof value !== 'string') throw new Error(`Missing ${key}`);
  return value;
}

async function openDialogFor(options: Record<string, unknown>): Promise<string | string[] | null> {
  const properties: OpenDialogOptions['properties'] = [
    options.directory ? 'openDirectory' : 'openFile',
  ];
  if (options.multiple) properties.push('multiSelections');
  const dialogOptions: OpenDialogOptions = {
    properties,
    title: typeof options.title === 'string' ? options.title : undefined,
    defaultPath: typeof options.defaultPath === 'string' ? options.defaultPath : undefined,
  };
  const result = mainWindow
    ? await dialog.showOpenDialog(mainWindow, dialogOptions)
    : await dialog.showOpenDialog(dialogOptions);
  if (result.canceled || result.filePaths.length === 0) return null;
  return options.multiple ? result.filePaths : result.filePaths[0];
}

function safeExternal(url: string): boolean {
  try {
    return ['http:', 'https:', 'mailto:', 'file:', 'obsidian:'].includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

type Handler = (args: Record<string, unknown>, event: IpcMainInvokeEvent) => unknown;

const commands: Record<string, Handler> = {
  dictation: (args, event) => dictate(
    path.join(app.isPackaged ? process.resourcesPath : path.join(app.getAppPath(), "resources"), "TinyASR"),
    event.sender, args, path.join(app.getPath('userData'), 'TinyASR'),
  ),
  // 0 until the backend passed its health check; the page keeps polling.
  get_backend_port: () => backend?.port ?? 0,
  verify_user: (args) => verifyUser(String(args.reason ?? '')),
  get_backend_startup_error: () => startupError,
  retry_backend_start: () => {
    startupError = null;
    void startBackend();
  },
  is_backend_starting: () => startup !== null,
  frontend_ready: (_, event) => reveal(senderWindow(event)),
  bootstrap_status: () => ({
    required: false,
    workspace_dir: layout.sourceRoot ?? layout.dataDir,
    installer_available: false,
    installer_path: null,
  }),
  restart_app: async () => {
    exiting = true;
    relaunching = true;
    await stopBackend();
    backendStopped = true;
    app.relaunch();
    app.exit(0);
  },
  check_for_update: () => updateStatus(),
  get_staged_update: () => updater?.stagedTag() ?? null,
  get_auto_update_enabled: () => updater?.autoUpdate ?? false,
  set_auto_update_enabled: (args) => {
    if (!updater) throw new Error(noUpdaterReason());
    updater.setAutoUpdate(Boolean(args.enabled));
  },
  start_update_and_restart: async () => {
    if (!updater) throw new Error(noUpdaterReason());
    await updater.installNow();
  },
  apply_staged_update_now: async (args, event) => {
    // Only the single remaining renderer can establish app-wide inactivity.
    if (args.automatic && (chatWindows.size || senderWindow(event) !== mainWindow)) {
      throw new Error('Automatic restart deferred while chat windows are open');
    }
    if (!updater) throw new Error('No update is ready to install');
    await updater.applyStaged();
  },
  get_service_status: () => serviceStatus(),
  set_service_enabled: (args) => setServiceEnabled(Boolean(args.enabled)),
  restart_background_service: async () => {
    if (!process.windowsStore) await runServiceCli(layout, 'uv', ['restart']);
    return serviceStatus();
  },
  get_service_log_path: () => path.join(layout.dataDir, 'runtime', 'server.log'),
  get_desktop_about: () => desktopAbout(),
  get_migration_notice: () => readMigrationNotice(layout.dataDir),
  dismiss_migration_notice: () => dismissMigrationNotice(layout.dataDir),
  show_notification: (args) =>
    ensureNotificationCenter().show({
      id: parseNotificationId(args.id),
      title: stringArg(args, 'title'),
      body: stringArg(args, 'body'),
      target: parseNotificationTarget(args.target),
      actions: parseNotificationActions(args.actions),
    }),
  dismiss_notification: (args) => {
    const id = parseNotificationId(args.id);
    if (id) notificationCenter?.dismiss(id);
  },
  set_tray_language: (args) => tray?.setLanguage(stringArg(args, 'language')),
  ack_close_prompt: (args) => {
    const seq = Number(args.seq);
    if (Number.isFinite(seq)) promptAcked = Math.max(promptAcked, seq);
  },
  get_close_action: () => (supportsTray(host) ? loadCloseAction(layout.dataDir, host) : null),
  set_close_action: (args) => {
    const action = parseCloseAction(stringArg(args, 'action'));
    if (!action) throw new Error(`Unknown close action: ${String(args.action)}`);
    saveCloseAction(layout.dataDir, action);
  },
  resolve_close: (args) => {
    const choice = parseCloseAction(stringArg(args, 'choice'));
    if (choice !== 'tray' && choice !== 'quit') {
      throw new Error(`Unknown close choice: ${String(args.choice)}`);
    }
    if (args.remember) saveCloseAction(layout.dataDir, choice);
    if (choice === 'quit') quit();
    else mainWindow?.hide();
  },
  window_set_titlebar_theme: (args, event) => {
    if (typeof args.dark !== 'boolean') return;
    const themeSource = resolveNativeThemeSource(args.dark, args.mode);
    if (nativeTheme.themeSource !== themeSource) {
      nativeTheme.themeSource = themeSource;
    }
    desktopOverlay?.setThemeDark(args.dark);
    if (process.platform === 'win32') {
      const color = typeof args.color === 'string' ? args.color : undefined;
      senderWindow(event).setTitleBarOverlay(windowsTitleBarOverlay(args.dark, color));
    }
  },
  open_chat_window: (args) => {
    const chatId = stringArg(args, 'chatId');
    if (!chatId) throw new Error('Missing chat ID');
    createWindow(chatId);
  },
  window_minimize: (_, event) => senderWindow(event).minimize(),
  window_is_maximized: (_, event) => senderWindow(event).isMaximized(),
  window_toggle_maximize: (_, event) => {
    const win = senderWindow(event);
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
    return win.isMaximized();
  },
  window_close: (_, event) => senderWindow(event).close(),
  window_show: (_, event) => reveal(senderWindow(event)),
  main_window_visible: () => mainWindow?.isVisible() ?? false,
  show_main_window: () => reveal(),
  open_external: async (args) => {
    const url = stringArg(args, 'url');
    if (!safeExternal(url)) throw new Error(`Refusing to open ${url}`);
    if (url.startsWith('file:')) {
      const error = await shell.openPath(fileURLToPath(url));
      if (error) throw new Error(error);
      return;
    }
    await shell.openExternal(url);
  },
  open_dialog: (args) => openDialogFor((args.options as Record<string, unknown>) ?? {}),
  register_shortcut: (args) => {
    const accelerator = stringArg(args, 'accelerator');
    if (shortcuts.has(accelerator)) return true;
    let ok = false;
    try {
      ok = globalShortcut.register(accelerator, () => emit('shortcut-pressed', accelerator));
    } catch {
      ok = false;
    }
    if (ok) shortcuts.add(accelerator);
    return ok;
  },
  unregister_shortcut: (args) => {
    const accelerator = stringArg(args, 'accelerator');
    if (shortcuts.delete(accelerator)) globalShortcut.unregister(accelerator);
  },
  embedded_page_open: (args, event) =>
    embedded.get(senderWindow(event))?.open(
      stringArg(args, 'id'),
      stringArg(args, 'url'),
      args.bounds as Record<string, number> | undefined
    ),
  embedded_page_bounds: (args, event) =>
    embedded.get(senderWindow(event))?.setBounds(stringArg(args, 'id'), args.bounds as Record<string, number> | undefined),
  embedded_page_close: (args, event) => embedded.get(senderWindow(event))?.close(stringArg(args, 'id')),
  agent_browser_show: (args, event) => {
    const win = senderWindow(event);
    browserPanels.set(win, args.bounds as Record<string, number> | undefined);
    if (browserOwner && browserOwner !== win && !win.isFocused()) return false;
    return activateBrowserPanel(win);
  },
  agent_browser_hide: (_, event) => releaseBrowserPanel(senderWindow(event)),
  agent_browser_state: () => agentBrowser?.state() ?? { tabs: [], selected: null },
  agent_browser_command: (args) =>
    agentBrowser?.command(stringArg(args, 'action'), {
      id: typeof args.id === 'string' ? args.id : undefined,
      url: typeof args.url === 'string' ? args.url : undefined,
    }),
  agent_browser_clear_data: () => agentBrowser?.clearData(),
};

function isAppFrame(event: IpcMainInvokeEvent): boolean {
  const url = event.senderFrame?.url ?? '';
  const devUrl = process.env.SUZENT_DEV_URL;
  return url.startsWith(`${APP_ORIGIN}/`) || (!!devUrl && url.startsWith(devUrl));
}

ipcMain.handle('suzent:invoke', async (event, command: string, args: Record<string, unknown>) => {
  if (!isAppFrame(event)) throw new Error('Desktop commands are only available to the app');
  const handler = commands[command];
  if (!handler) throw new Error(`Unknown desktop command: ${command}`);
  return handler(args ?? {}, event);
});

function contentType(file: string): string | undefined {
  return {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.mjs': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json',
    '.svg': 'image/svg+xml',
    '.wasm': 'application/wasm',
  }[path.extname(file).toLowerCase()];
}

function serveFrontend(): void {
  const root = frontendDir();
  protocol.handle(SCHEME, async (request) => {
    const url = new URL(request.url);
    if (url.host === 'overlay') {
      return new Response(buildOverlayHtml(), {
        status: 200,
        headers: {
          'Content-Type': 'text/html; charset=utf-8',
          'Content-Security-Policy': OVERLAY_CSP,
        },
      });
    }
    if (url.host !== 'app') return new Response('Not found', { status: 404 });
    const relative = decodeURIComponent(url.pathname).replace(/^\/+/, '');
    let file = path.resolve(root, relative || 'index.html');
    if (file !== root && !file.startsWith(root + path.sep)) {
      return new Response('Forbidden', { status: 403 });
    }
    if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      // Client-side routes all render the single page.
      file = path.join(root, 'index.html');
    }
    const response = await net.fetch(pathToFileURL(file).toString());
    const headers = new Headers(response.headers);
    const type = contentType(file);
    if (type) headers.set('Content-Type', type);
    if (file.endsWith('.html')) headers.set('Content-Security-Policy', CSP);
    return new Response(response.body, { status: response.status, headers });
  });
}

function onClose(event: Electron.Event): void {
  const decision = decideClose(
    host,
    tray?.ready ?? false,
    exiting,
    loadCloseAction(layout.dataDir, host),
    chatWindows.size > 0
  );
  if (decision === 'allow') return;
  event.preventDefault();
  if (decision === 'quit') {
    quit();
    return;
  }
  if (decision === 'hide') {
    mainWindow?.hide();
    return;
  }
  // Ask the page; if it does not acknowledge in time (still loading, hung),
  // hide so the close button never silently does nothing.
  const seq = ++promptSeq;
  emit('close-prompt', seq);
  setTimeout(() => {
    if (promptAcked < seq) mainWindow?.hide();
  }, CLOSE_PROMPT_ACK_MS);
}

// A packaged app takes its window and taskbar icon from its own executable;
// a source run is electron.exe, which carries Electron's icon.
function windowIcon(): string | undefined {
  if (process.platform === 'linux') return iconPath('icon.png');
  if (process.platform === 'win32' && !app.isPackaged) return iconPath('icon.ico');
  return undefined;
}

function createWindow(chatId?: string): BrowserWindow {
  const mac = process.platform === 'darwin';
  const windows = process.platform === 'win32';
  const window = new BrowserWindow({
    title: 'SUZENT - Your Personal Agent',
    width: 1040,
    height: 760,
    minWidth: 760,
    minHeight: 560,
    show: false,
    backgroundColor: '#fafafa',
    icon: windowIcon(),
    frame: mac || windows,
    titleBarStyle: mac || windows ? 'hidden' : undefined,
    titleBarOverlay: windows ? windowsTitleBarOverlay(nativeTheme.shouldUseDarkColors) : undefined,
    trafficLightPosition: mac ? { x: 16, y: 17 } : undefined,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      additionalArguments: windows ? [NATIVE_WINDOWS_CONTROLS_FLAG] : undefined,
    },
  });
  window.setMenuBarVisibility(false);
  window.webContents.on('console-message', (event) => {
    if (event.level === 'warning' || event.level === 'error') {
      console.log(`[page ${event.level}] ${event.message} (${event.sourceId}:${event.lineNumber})`);
    }
  });
  window.webContents.on('render-process-gone', (_event, details) => {
    console.error(`Page process gone: ${details.reason} (${details.exitCode})`);
  });
  embedded.set(window, new EmbeddedPages(window));
  window.on('focus', () => activateBrowserPanel(window));
  window.on('close', () => {
    if (chatId) releaseBrowserPanel(window);
  });
  if (chatId) {
    chatWindows.add(window);
  } else {
    window.on('close', onClose);
    window.on('hide', () => notifyMainWindowVisibility(false));
    window.on('show', () => notifyMainWindowVisibility(true));
  }
  window.on('closed', () => {
    if (chatWindows.delete(window)) {
      if (!exiting && !chatWindows.size && (!tray?.ready || !supportsTray(host)) &&
          mainWindow && !mainWindow.isVisible()) {
        mainWindow.close();
      }
      return;
    }
    mainWindow = null;
    agentLink?.stop();
    agentLink = null;
    agentBrowser = null;
    desktopOverlay?.destroy();
    desktopOverlay = null;
  });
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (safeExternal(url)) void shell.openExternal(url);
    return { action: 'deny' };
  });
  window.webContents.on('will-navigate', (event, url) => {
    const devUrl = process.env.SUZENT_DEV_URL;
    if (url.startsWith(`${APP_ORIGIN}/`) || (devUrl && url.startsWith(devUrl))) return;
    event.preventDefault();
    if (isWebUrl(url)) void shell.openExternal(url);
  });
  const devUrl = process.env.SUZENT_DEV_URL;
  const url = new URL(devUrl || `${APP_ORIGIN}/index.html`);
  if (chatId) url.searchParams.set('openChat', chatId);
  void window.loadURL(url.href);
  return window;
}

function systemLanguage(): string {
  return process.env.LC_ALL || process.env.LANG || app.getLocale();
}

// Chromium otherwise keeps its cookie key in the login keychain, and macOS
// asks for the password on every launch of a build whose signature changed
// (any unsigned or ad-hoc build). The window keeps nothing secret there.
if (process.platform === 'darwin') app.commandLine.appendSwitch('use-mock-keychain');

if (!app.requestSingleInstanceLock()) {
  app.exit(0);
} else {
  app.on('second-instance', () => {
    switch (decideSecondInstance(exiting, relaunching)) {
      case 'reveal':
        reveal();
        void startBackend();
        return;
      case 'relaunch-after-quit':
        relaunching = true;
        app.relaunch();
        return;
      case 'ignore':
        return;
    }
  });

  app.setAppUserModelId(APP_ID);

  app.whenReady().then(() => {
    if (!app.isPackaged) app.dock?.setIcon(iconPath('icon-macos.png'));
    serveFrontend();
    mainWindow = createWindow();
    agentBrowser = new AgentBrowser(mainWindow, reveal);
    desktopOverlay = new DesktopOverlay({
      onControl: (action) => agentLink?.emit('overlay.control', { action }),
      isAppForeground: isMainWindowForeground,
      initialThemeDark: nativeTheme.shouldUseDarkColors,
    });
    nativeTheme.on('updated', () => {
      desktopOverlay?.setThemeDark(nativeTheme.shouldUseDarkColors);
    });
    const onWindowStateChange = () => setImmediate(syncOverlayForeground);
    mainWindow.on('focus', onWindowStateChange);
    mainWindow.on('blur', onWindowStateChange);
    mainWindow.on('minimize', onWindowStateChange);
    mainWindow.on('restore', onWindowStateChange);
    mainWindow.on('hide', onWindowStateChange);
    mainWindow.on('show', onWindowStateChange);
    app.on('browser-window-focus', onWindowStateChange);
    app.on('browser-window-blur', onWindowStateChange);
    app.on('web-contents-created', (_event, contents) => {
      contents.on('focus', onWindowStateChange);
      contents.on('blur', onWindowStateChange);
    });
    agentLink = new AgentBrowserLink({
      dataDir: layout.dataDir,
      port: () => backend?.port ?? null,
      host: agentBrowser,
      onOverlay: (event) => desktopOverlay?.handle(event),
      log: (message) => console.log(message),
    });
    const link = agentLink;
    agentBrowser.emit = (method, params) => link.emit(method, params);
    agentBrowser.onState = (state) => {
      emit('agent-browser:state', state);
      for (const win of chatWindows) {
        if (!win.isDestroyed()) win.webContents.send('suzent:event', 'agent-browser:state', state);
      }
    };
    agentLink.start();
    tray = new SuzentTray(
      host,
      { windows: iconPath('32x32.png'), macosTemplate: iconPath('tray-template.png') },
      {
        show: reveal,
        quit,
        openChat: (chatId) => {
          reveal();
          emit('tray-open-chat', chatId);
        },
        backendPort: () => backend?.port ?? null,
      },
      systemLanguage()
    );
    try {
      tray.install();
    } catch (error) {
      console.error('System tray unavailable; closing the window will quit Suzent:', error);
    }
    void restartServiceAfterUpdate().finally(() => void startBackend());
    installCliCommand();
    updater = createUpdater();
    updater?.start();
  });

  app.on('activate', () => reveal());

  // Dock Quit, Cmd+Q, the tray's Quit and a system shutdown all come here
  // first, so the window close they cause is let through instead of hiding.
  app.on('before-quit', (event) => {
    exiting = true;
    if (backendStopped || (!startup && !backend?.owned)) return;
    event.preventDefault();
    disappear();
    // A backend still starting is killed rather than left running alone.
    startupAbort?.abort();
    void (startup ?? Promise.resolve()).then(stopBackend).finally(() => {
      backendStopped = true;
      app.quit();
    });
  });

  app.on('will-quit', () => {
    globalShortcut.unregisterAll();
    notificationCenter?.dispose();
    notificationCenter = null;
    desktopOverlay?.destroy();
    desktopOverlay = null;
    tray?.destroy();
  });

  app.on('window-all-closed', () => {
    app.quit();
  });
}
