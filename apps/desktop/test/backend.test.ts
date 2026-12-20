import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import type { ChildProcess } from 'node:child_process';
import { test } from 'node:test';

import {
  Backend,
  backendCommand,
  backendStdio,
  dataDirInUseMessage,
  holderIsShareable,
  killTree,
  StartupFailure,
} from '../src/backend';
import type { Layout } from '../src/layout';

const fixture = path.resolve(__dirname, '..', '..', 'test', 'fixtures', 'fake_backend.py');
const python = process.platform === 'win32' ? 'python' : 'python3';

function sourceLayout(): { layout: Layout; root: string } {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'suzent-backend-'));
  // A "venv python" that runs the fake server instead of suzent.server.
  const shim = path.join(root, process.platform === 'win32' ? 'python.cmd' : 'python');
  if (process.platform === 'win32') {
    fs.writeFileSync(shim, `@echo off\r\n${python} "${fixture}"\r\n`);
  } else {
    fs.writeFileSync(shim, `#!/bin/sh\nexec ${python} "${fixture}"\n`, { mode: 0o755 });
  }
  return {
    root,
    layout: {
      mode: 'source',
      dataDir: path.join(root, 'data'),
      python: shim,
      resourcesDir: null,
      sourceRoot: root,
    },
  };
}

test('backendCommand runs the bundled runtime from the data dir', () => {
  const [command, args, cwd] = backendCommand(
    { mode: 'bundled', dataDir: '/d', python: '/p', resourcesDir: null, sourceRoot: null },
    'uv'
  );
  assert.deepEqual([command, args, cwd], ['/p', ['-m', 'suzent.server'], '/d']);
  const [uv, uvArgs] = backendCommand(
    { mode: 'source', dataDir: '/d', python: null, resourcesDir: null, sourceRoot: '/repo' },
    'uv'
  );
  assert.equal(uv, 'uv');
  assert.deepEqual(uvArgs, ['run', '--no-sync', 'python', '-m', 'suzent.server']);
});

test('backendStdio ignores stdin on Windows and pipes it on POSIX', () => {
  assert.deepEqual(backendStdio('win32', 42), ['ignore', 42, 42]);
  assert.deepEqual(backendStdio('darwin', 42), ['pipe', 42, 42]);
  assert.deepEqual(backendStdio('linux', 42), ['pipe', 42, 42]);
});

test(
  'start waits for the port and health, and stop shuts the child down',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout, root } = sourceLayout();
    const env = { ...process.env, FAKE_SOURCE_ROOT: root, FAKE_VERSION: '9.9.9' };
    const backend = await Backend.start(0, { layout, appVersion: '9.9.9', env });
    assert.ok(backend.owned);
    assert.ok(backend.port > 0);
    assert.ok(await backend.isRunning());
    await backend.stop();
    assert.equal(
      await Backend.attachIfMatching(backend.port, { layout, appVersion: '9.9.9', env }),
      null
    );
  }
);

test(
  'a backend that exits asking to restart tells the app, and one stopped does not',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout, root } = sourceLayout();
    const env = { ...process.env, FAKE_SOURCE_ROOT: root, FAKE_VERSION: '9.9.9' };
    const backend = await Backend.start(0, { layout, appVersion: '9.9.9', env });
    const requested = new Promise<void>((resolve) => backend.onRestartRequested(resolve));
    await fetch(`http://127.0.0.1:${backend.port}/fake/restart`, { method: 'POST' });
    await requested;
    assert.equal(await backend.isRunning(), false);

    const stopped = await Backend.start(0, { layout, appVersion: '9.9.9', env });
    let asked = false;
    stopped.onRestartRequested(() => {
      asked = true;
    });
    await stopped.stop();
    assert.equal(asked, false);
  }
);

test(
  'a backend from another checkout is refused, not adopted',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout } = sourceLayout();
    const env = { ...process.env, FAKE_SOURCE_ROOT: '/somewhere/else', FAKE_VERSION: '9.9.9' };
    await assert.rejects(
      Backend.start(0, { layout, appVersion: '9.9.9', env }),
      (error: unknown) =>
        error instanceof StartupFailure && !error.recoverable && /somewhere/.test(error.message)
    );
  }
);

test(
  'a backend that dies before reporting a port fails fast',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout, root } = sourceLayout();
    fs.mkdirSync(path.join(layout.dataDir, 'runtime'), { recursive: true });
    const shim = layout.python as string;
    fs.writeFileSync(shim, '#!/bin/sh\nexit 4\n', { mode: 0o755 });
    const started = Date.now();
    await assert.rejects(
      Backend.start(0, {
        layout,
        appVersion: '1',
        env: { ...process.env, FAKE_SOURCE_ROOT: root },
      }),
      /before reporting a port/
    );
    assert.ok(Date.now() - started < 10_000);
  }
);

test(
  'aborting a start kills the backend that is still starting',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout } = sourceLayout();
    const env = { ...process.env, FAKE_SLOW_START: '1', SUZENT_DATA_DIR: layout.dataDir };
    const controller = new AbortController();
    const started = Backend.start(0, {
      layout,
      appVersion: '9.9.9',
      env,
      signal: controller.signal,
    });
    const pidFile = path.join(layout.dataDir, 'runtime', 'fake.pid');
    let pid = 0;
    const pidDeadline = Date.now() + 10_000;
    while (Date.now() < pidDeadline) {
      try {
        const parsed = Number.parseInt(fs.readFileSync(pidFile, 'utf8').trim(), 10);
        if (Number.isInteger(parsed) && parsed > 0) {
          pid = parsed;
          break;
        }
      } catch {
        // Not written yet.
      }
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    assert.ok(pid > 0, 'expected fake backend to report a valid pid');
    controller.abort();
    await assert.rejects(started, /cancelled/);
    const exitDeadline = Date.now() + 5_000;
    let alive = true;
    while (Date.now() < exitDeadline) {
      try {
        process.kill(pid, 0);
      } catch {
        alive = false;
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    assert.equal(alive, false, `expected backend pid ${pid} to exit after abort`);
  }
);

test('killTree falls back to killing the child itself', () => {
  let killed = 0;
  const child = { pid: 999_999, kill: () => (killed += 1) } as unknown as ChildProcess;
  killTree(child, 'linux');
  // On Windows taskkill finds no such process, so the plain kill still runs.
  killTree(child, process.platform === 'win32' ? 'win32' : 'darwin');
  assert.equal(killed, 2);
});

test('dataDirInUseMessage names the backend that holds the data dir', () => {
  const runtimeDir = fs.mkdtempSync(path.join(os.tmpdir(), 'suzent-runtime-'));
  fs.writeFileSync(
    path.join(runtimeDir, 'backend.owner.json'),
    JSON.stringify({
      pid: 4242,
      version: '0.30.0',
      run_mode: 'standalone',
      source_root: 'C:\\src\\suzent',
      executable: 'C:\\src\\suzent\\.venv\\Scripts\\python.exe',
    })
  );

  const message = dataDirInUseMessage(runtimeDir, 'C:\\Users\\me\\.suzent');

  assert.match(message, /PID 4242, version 0\.30\.0, standalone, from C:\\src\\suzent/);
  assert.match(message, /already using C:\\Users\\me\\\.suzent/);
});

test('dataDirInUseMessage still explains a refusal without holder details', () => {
  const runtimeDir = fs.mkdtempSync(path.join(os.tmpdir(), 'suzent-runtime-'));

  assert.match(dataDirInUseMessage(runtimeDir, '/home/me/.suzent'), /left no details/);
});

function writeOwner(dataDir: string, owner: Record<string, unknown>): void {
  const runtimeDir = path.join(dataDir, 'runtime');
  fs.mkdirSync(runtimeDir, { recursive: true });
  fs.writeFileSync(path.join(runtimeDir, 'backend.owner.json'), JSON.stringify(owner));
}

/** A /health server for `root` that starts answering only after `delayMs`. */
async function slowHealthServer(
  root: string | null,
  version: string,
  delayMs: number
): Promise<{ port: number; close: () => void }> {
  const ready = Date.now() + delayMs;
  const server = http.createServer((request, response) => {
    if (request.url !== '/health' || Date.now() < ready) {
      response.writeHead(503).end();
      return;
    }
    response.writeHead(200, { 'Content-Type': 'application/json' });
    response.end(JSON.stringify({ app: 'suzent', status: 'ok', version, source_root: root }));
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const address = server.address();
  assert.ok(address && typeof address === 'object');
  return { port: address.port, close: () => server.close() };
}

test('holderIsShareable accepts only a holder this app would attach to', () => {
  const source: Layout = {
    mode: 'source',
    dataDir: '/d',
    python: null,
    resourcesDir: null,
    sourceRoot: path.resolve('/repo'),
  };
  const bundled: Layout = { ...source, mode: 'bundled', sourceRoot: null };
  const fromRepo = { pid: 1, version: '1.0.0', source_root: path.resolve('/repo') };
  assert.equal(holderIsShareable(fromRepo, source, '1.0.0'), true);
  assert.equal(holderIsShareable(fromRepo, source, '1.0.1'), false);
  assert.equal(
    holderIsShareable({ ...fromRepo, source_root: path.resolve('/other') }, source, '1.0.0'),
    false
  );
  assert.equal(holderIsShareable(fromRepo, bundled, '1.0.0'), false);
  assert.equal(holderIsShareable({ ...fromRepo, source_root: null }, bundled, '1.0.0'), true);
  assert.equal(holderIsShareable(null, source, '1.0.0'), false);
});

test('attachToStartingHolder waits for a starting holder and attaches to it', async () => {
  const { layout, root } = sourceLayout();
  writeOwner(layout.dataDir, { pid: process.pid, version: '9.9.9', source_root: root });
  const holder = await slowHealthServer(root, '9.9.9', 1200);
  try {
    const backend = await Backend.attachToStartingHolder([holder.port], {
      layout,
      appVersion: '9.9.9',
    });
    assert.ok(backend);
    assert.equal(backend.owned, false);
    assert.equal(backend.port, holder.port);
  } finally {
    holder.close();
  }
});

test('attachToStartingHolder gives up at once on a holder from another checkout', async () => {
  const { layout } = sourceLayout();
  writeOwner(layout.dataDir, { pid: process.pid, version: '9.9.9', source_root: '/elsewhere' });
  const started = Date.now();
  assert.equal(
    await Backend.attachToStartingHolder([1], { layout, appVersion: '9.9.9' }, 10_000),
    null
  );
  assert.ok(Date.now() - started < 1000);
});

test(
  'connect attaches to a backend started moments earlier instead of failing on the lock',
  { skip: process.platform === 'win32' },
  async () => {
    const { layout, root } = sourceLayout();
    // The app's own backend is refused the data dir, as the real one would be.
    fs.writeFileSync(layout.python as string, '#!/bin/sh\nexit 73\n', { mode: 0o755 });
    writeOwner(layout.dataDir, { pid: process.pid, version: '9.9.9', source_root: root });
    const holder = await slowHealthServer(root, '9.9.9', 1500);
    try {
      const backend = await Backend.connect({
        layout,
        appVersion: '9.9.9',
        env: { ...process.env, SUZENT_PORT: String(holder.port) },
      });
      assert.equal(backend.owned, false);
      assert.equal(backend.port, holder.port);
    } finally {
      holder.close();
    }
  }
);
