/**
 * Updates for the portable Linux app (the AppImage unpacked into
 * ~/.local/share/suzent/app). electron-updater cannot replace an unpacked
 * folder, so this drives the backend's `suzent update` instead, which stages
 * the next release beside the folder and swaps it in. It has the shape of
 * electron-updater's autoUpdater, so DesktopUpdater and the About page work
 * unchanged.
 */

import { execFile, spawnSync } from 'node:child_process';
import os from 'node:os';
import path from 'node:path';

import { isNewer, type UpdateInfoLike, type UpdaterLike } from './updater';

export interface PortableUpdaterOptions {
  python: string;
  cwd: string;
  env: NodeJS.ProcessEnv;
  /** Quits the app and opens the same path again, which now holds the new version. */
  relaunch: () => void;
  onQuit: (listener: () => void) => void;
}

interface CheckResult {
  current_version: string;
  latest_version: string;
  staged_version: string | null;
}

type DownloadedListener = (info: UpdateInfoLike) => void;
type ErrorListener = (error: Error) => void;

export function portableAppDir(home: string = os.homedir()): string {
  return path.join(home, '.local', 'share', 'suzent', 'app');
}

/** Whether this executable runs from the unpacked portable folder. */
export function isPortableLinuxApp(
  exePath: string,
  platform: NodeJS.Platform,
  env: NodeJS.ProcessEnv,
  home: string = os.homedir()
): boolean {
  if (platform !== 'linux' || env.APPIMAGE) return false;
  return path.dirname(path.resolve(exePath)) === path.resolve(portableAppDir(home));
}

export class PortableUpdater implements UpdaterLike {
  autoDownload = true;
  autoInstallOnAppQuit = true;
  private downloaded: string | null = null;
  private downloading: Promise<unknown> | null = null;
  private readonly downloadedListeners: DownloadedListener[] = [];
  private readonly errorListeners: ErrorListener[] = [];

  constructor(private readonly options: PortableUpdaterOptions) {
    options.onQuit(() => {
      if (this.autoInstallOnAppQuit && this.downloaded) this.applySync();
    });
  }

  on(event: 'update-downloaded', listener: DownloadedListener): this;
  on(event: 'error', listener: ErrorListener): this;
  on(event: 'update-downloaded' | 'error', listener: DownloadedListener | ErrorListener): this {
    if (event === 'update-downloaded') this.downloadedListeners.push(listener as DownloadedListener);
    else this.errorListeners.push(listener as ErrorListener);
    return this;
  }

  /** The CLI tries GitHub, then the mirror, by itself. */
  setFeedURL(): void {}

  async checkForUpdates(): Promise<{ updateInfo: UpdateInfoLike } | null> {
    const result = JSON.parse(lastJsonLine(await this.run(['--check']))) as CheckResult;
    const version = result.latest_version;
    if (result.staged_version && result.staged_version === version) {
      this.markDownloaded(version);
    } else if (this.autoDownload && isNewer(version, result.current_version)) {
      void this.downloadUpdate().catch((error: unknown) => this.emitError(error));
    }
    return { updateInfo: { version } };
  }

  downloadUpdate(): Promise<unknown> {
    this.downloading ??= this.run(['--prefetch'])
      .then(async () => {
        const result = JSON.parse(lastJsonLine(await this.run(['--check']))) as CheckResult;
        if (result.staged_version) this.markDownloaded(result.staged_version);
      })
      .finally(() => {
        this.downloading = null;
      });
    return this.downloading;
  }

  quitAndInstall(): void {
    this.applySync();
    this.options.relaunch();
  }

  private applySync(): void {
    const result = spawnSync(this.options.python, ['-m', 'suzent.cli', 'update', '--apply-staged'], {
      cwd: this.options.cwd,
      env: this.options.env,
      encoding: 'utf8',
    });
    if (result.status !== 0) {
      this.emitError(new Error(result.stderr || result.stdout || 'update failed'));
      return;
    }
    this.downloaded = null;
  }

  private markDownloaded(version: string): void {
    if (this.downloaded === version) return;
    this.downloaded = version;
    for (const listener of this.downloadedListeners) listener({ version });
  }

  private emitError(error: unknown): void {
    const value = error instanceof Error ? error : new Error(String(error));
    for (const listener of this.errorListeners) listener(value);
  }

  private run(args: string[]): Promise<string> {
    return new Promise((resolve, reject) => {
      execFile(
        this.options.python,
        ['-m', 'suzent.cli', 'update', ...args],
        { cwd: this.options.cwd, env: this.options.env, maxBuffer: 1 << 20 },
        (error, stdout, stderr) => {
          if (error) {
            reject(new Error(stderr.toString().trim() || stdout.toString().trim() || error.message));
            return;
          }
          resolve(stdout.toString());
        }
      );
    });
  }
}

/** The CLI may log before its JSON. */
export function lastJsonLine(output: string): string {
  const line = output
    .trim()
    .split('\n')
    .reverse()
    .find((entry) => entry.trim().startsWith('{'));
  if (!line) throw new Error('The update check printed no result.');
  return line;
}
