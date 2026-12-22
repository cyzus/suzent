import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import {
  isPortableLinuxApp,
  lastJsonLine,
  PortableUpdater,
  portableAppDir,
} from '../src/portableUpdater';

test('only the unpacked folder on Linux counts as the portable app', () => {
  const home = '/home/ada';
  const exe = path.join(portableAppDir(home), 'suzent-desktop');
  assert.equal(isPortableLinuxApp(exe, 'linux', {}, home), true);
  assert.equal(isPortableLinuxApp(exe, 'linux', { APPIMAGE: '/x/Suzent.AppImage' }, home), false);
  assert.equal(isPortableLinuxApp('/opt/SUZENT/suzent-desktop', 'linux', {}, home), false);
  assert.equal(isPortableLinuxApp(exe, 'darwin', {}, home), false);
});

test('the check result is the last JSON line the CLI prints', () => {
  assert.equal(lastJsonLine('log line\n{"a":1}\n'), '{"a":1}');
  assert.throws(() => lastJsonLine('nothing here'));
});

/** A stand-in for the bundled Python: answers `-m suzent.cli update ...` from a state file. */
function fakePython(dir: string, latest: string): { python: string; log: string } {
  const state = path.join(dir, 'staged');
  const log = path.join(dir, 'calls');
  const python = path.join(dir, 'python');
  fs.writeFileSync(
    python,
    `#!/bin/sh
shift 3
echo "$@" >> '${log}'
case "$1" in
  --check)
    staged=null
    [ -f '${state}' ] && staged="\\"$(cat '${state}')\\""
    echo "loading"
    echo "{\\"current_version\\":\\"1.0.0\\",\\"latest_version\\":\\"${latest}\\",\\"staged_version\\":$staged}"
    ;;
  --prefetch) printf '${latest}' > '${state}' ;;
  --apply-staged) rm -f '${state}' ;;
esac
`
  );
  fs.chmodSync(python, 0o755);
  return { python, log };
}

test('a newer release downloads, then installs on quit', async (t) => {
  if (process.platform === 'win32') return t.skip('needs a POSIX shell');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'portable-updater-'));
  const { python, log } = fakePython(dir, '1.1.0');
  let quit: (() => void) | null = null;
  let relaunched = false;
  const updater = new PortableUpdater({
    python,
    cwd: dir,
    env: process.env,
    relaunch: () => {
      relaunched = true;
    },
    onQuit: (listener) => {
      quit = listener;
    },
  });
  const downloaded = new Promise<string>((resolve) =>
    updater.on('update-downloaded', (info) => resolve(info.version))
  );

  const result = await updater.checkForUpdates();
  assert.equal(result?.updateInfo.version, '1.1.0');
  assert.equal(await downloaded, '1.1.0');

  assert.ok(quit);
  (quit as () => void)();
  assert.equal(relaunched, false);
  assert.deepEqual(fs.readFileSync(log, 'utf8').trim().split('\n'), [
    '--check',
    '--prefetch',
    '--check',
    '--apply-staged',
  ]);
});

test('install now swaps the staged release in and relaunches', async (t) => {
  if (process.platform === 'win32') return t.skip('needs a POSIX shell');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'portable-updater-'));
  const { python, log } = fakePython(dir, '1.0.0');
  let relaunched = false;
  const updater = new PortableUpdater({
    python,
    cwd: dir,
    env: process.env,
    relaunch: () => {
      relaunched = true;
    },
    onQuit: () => {},
  });

  await updater.checkForUpdates();
  assert.deepEqual(fs.readFileSync(log, 'utf8').trim().split('\n'), ['--check']);
  updater.quitAndInstall();
  assert.equal(relaunched, true);
});
