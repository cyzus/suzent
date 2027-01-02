import { createHash, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import { gunzip } from 'node:zlib';

const unpack = promisify(gunzip);
const vad = 'silero_vad.onnx';
type Catalog = {
  base: string;
  files: Record<string, { size: number; archiveSize: number; sha256: string; languages?: string[] }>;
};

function modelFiles(catalog: Catalog): string[] {
  return Object.keys(catalog.files).filter((name) => /^[a-z]+(?:-[a-z]+)*\.tzf$/.test(name));
}

// Resolve identifiers exclusively against the bundled catalog, never renderer paths.
export function modelForLanguage(root: string, language: string): string {
  const catalog: Catalog = JSON.parse(readFileSync(path.join(root, 'models.json'), 'utf8'));
  const name = modelFiles(catalog).find((file) => catalog.files[file].languages?.includes(language));
  if (!name) throw new Error('Unsupported dictation language');
  return name.slice(0, -4);
}

export type PackProgress = {
  stage: 'downloading' | 'verifying' | 'unpacking';
  received: number;
  total: number;
};

let updating = false;

export async function managePacks(
  root: string,
  cache: string,
  action: string,
  pack: unknown,
  report?: (progress: PackProgress) => void
): Promise<string[]> {
  const catalog: Catalog = JSON.parse(await readFile(path.join(root, 'models.json'), 'utf8'));
  const models = modelFiles(catalog);
  const cached = async (name: string): Promise<boolean> =>
    (await stat(path.join(cache, name)).catch(() => null))?.size === catalog.files[name].size;

  let received = 0;
  let total = 0;
  async function download(name: string): Promise<void> {
    report?.({stage: 'downloading', received, total});
    const response = await fetch(catalog.base + name + '.gz', { signal: AbortSignal.timeout(900000) });
    if (!response.ok) throw new Error('Model download failed');
    if (!response.body) throw new Error('Missing model stream');
    const entry = catalog.files[name];
    const archive = Buffer.alloc(entry.archiveSize);
    let offset = 0;
    let last = received;
    const reader = response.body.getReader();
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      if (offset + value.length > archive.length) {
        await reader.cancel();
        throw new Error('Unexpected archive size');
      }
      archive.set(value, offset);
      offset += value.length;
      received += value.length;
      if (received - last >= 65536) {
        report?.({stage: 'downloading', received, total});
        last = received;
      }
    }
    if (offset !== archive.length) throw new Error('Incomplete model archive');
    report?.({stage: 'verifying', received, total});
    if (createHash('sha256').update(archive).digest('hex') !== entry.sha256) {
      throw new Error('Model checksum mismatch');
    }
    report?.({stage: 'unpacking', received, total});
    const bytes = await unpack(archive, { maxOutputLength: entry.size });
    if (bytes.length !== entry.size) throw new Error('Incomplete model');
    const tmp = path.join(cache, randomUUID() + '.part');
    try {
      await writeFile(tmp, bytes, { flag: 'wx' });
      await rename(tmp, path.join(cache, name));
    } finally {
      await rm(tmp, { force: true });
    }
  }

  if (action !== 'packs') {
    if (typeof pack !== 'string' || !models.includes(pack + '.tzf')) throw new Error('Invalid pack');
    if (updating) throw new Error('Model update in progress');
    updating = true;
    try {
      const file = pack + '.tzf';
      if (action === 'download') {
        await mkdir(cache, { recursive: true });
        try {
          const pending = [];
          for (const name of [file, vad]) {
            if (!(await cached(name))) pending.push(name);
          }
          total = pending.reduce((sum, name) => sum + catalog.files[name].archiveSize, 0);
          for (const name of pending) await download(name);
        } catch (error) {
          await rm(path.join(cache, file), { force: true });
          throw error;
        }
      } else if (action === 'delete') {
        await rm(path.join(cache, file), { force: true });
        const remaining = await Promise.all(models.map(cached));
        if (!remaining.some(Boolean)) await rm(path.join(cache, vad), { force: true });
      } else throw new Error('Unknown pack action');
    } finally {
      updating = false;
    }
  }
  if (!(await cached(vad))) return [];
  const installed = await Promise.all(models.map(cached));
  return models.filter((_, i) => installed[i]).map((file) => file.slice(0, -4));
}
