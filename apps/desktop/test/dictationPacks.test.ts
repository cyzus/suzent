import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { gzipSync } from 'node:zlib';
import { managePacks, modelForLanguage, type PackProgress } from '../src/dictationPacks';

test('offline packs share VAD, reuse verified downloads and clean up on deletion or failure', async (t) => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'tinyasr-test-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const cache = path.join(root, 'cache');
  const base = 'https://example.org/';
  const archives = new Map<string, Buffer>();
  const files: Record<string, { size: number; archiveSize: number; sha256: string }> = {};
  for (const name of ['silero_vad.onnx', 'zh.tzf', 'en-es-it-pt.tzf', 'ja.tzf']) {
    const bytes = gzipSync(name);
    archives.set(base + name + '.gz', bytes);
    files[name] = { size: name.length, archiveSize: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') };
  }
  Object.assign(files['ja.tzf'], { languages: ['ja', 'ja-Hira', 'ja-Kana'] });
  await writeFile(path.join(root, 'models.json'), JSON.stringify({ base, files }));
  assert.equal(modelForLanguage(root, 'ja-Hira'), 'ja');
  assert.throws(() => modelForLanguage(root, '../ja'), /Unsupported/);
  const request = t.mock.method(globalThis, 'fetch', async (url: string) =>
    new Response(Uint8Array.from(archives.get(url)!))
  );
  const updates: PackProgress[] = [];
  const run = (action: string, pack = '') =>
    managePacks(root, cache, action, pack, (update) => updates.push(update));
  assert.deepEqual(await run('packs'), []);
  await assert.rejects(run('download', '../other'));
  assert.equal(request.mock.callCount(), 0);
  assert.deepEqual(await run('download', 'zh'), ['zh']);
  const total = files['zh.tzf'].archiveSize + files['silero_vad.onnx'].archiveSize;
  assert.deepEqual(updates[0], {stage: 'downloading', received: 0, total});
  assert.deepEqual(updates.at(-1), {stage: 'unpacking', received: total, total});
  assert.ok(updates.every((u, i) => u.total === total && u.received >= (updates[i-1]?.received ?? 0)));
  updates.length = 0;
  assert.deepEqual(await run('download', 'en-es-it-pt'), ['zh', 'en-es-it-pt']);
  assert.equal(updates[0].total, files['en-es-it-pt.tzf'].archiveSize);
  updates.length = 0;
  await run('download', 'zh');
  assert.equal(updates.length, 0);
  assert.equal(request.mock.callCount(), 3);
  assert.deepEqual(await run('delete', 'zh'), ['en-es-it-pt']);
  assert.deepEqual(await run('download', 'ja'), ['en-es-it-pt', 'ja']);
  assert.deepEqual(await run('delete', 'en-es-it-pt'), ['ja']);
  assert.deepEqual(await run('delete', 'ja'), []);
  assert.deepEqual(await readdir(cache), []);
  archives.get(base + 'silero_vad.onnx.gz')![0] ^= 1;
  await assert.rejects(run('download', 'en-es-it-pt'), /checksum/);
  assert.deepEqual(await readdir(cache), []);
});
