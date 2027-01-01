import { createHash, randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, rm, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';
import { gunzip } from 'node:zlib';

const unpack = promisify(gunzip);
const vad = 'silero_vad.onnx';
const packs = { zh: 'zh.tzf', en: 'en-es-it-pt.tzf' };
type Catalog = { base: string; files: Record<string, { size: number; sha256: string }> };

let updating = false;

export async function managePacks(
  root: string,
  cache: string,
  action: string,
  pack: unknown
): Promise<string[]> {
  const catalog: Catalog = JSON.parse(await readFile(path.join(root, 'models.json'), 'utf8'));
  const cached = async (name: string): Promise<boolean> =>
    (await stat(path.join(cache, name)).catch(() => null))?.size === catalog.files[name].size;

  async function download(name: string): Promise<void> {
    if (await cached(name)) return;
    const response = await fetch(catalog.base + name + '.gz', { signal: AbortSignal.timeout(900000) });
    if (!response.ok) throw new Error('Model download failed');
    const archive = Buffer.from(await response.arrayBuffer());
    const entry = catalog.files[name];
    if (createHash('sha256').update(archive).digest('hex') !== entry.sha256) {
      throw new Error('Model checksum mismatch');
    }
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
    if (pack !== 'zh' && pack !== 'en') throw new Error('Invalid pack');
    if (updating) throw new Error('Model update in progress');
    updating = true;
    try {
      const file = packs[pack];
      if (action === 'download') {
        await mkdir(cache, { recursive: true });
        try {
          await download(file);
          await download(vad);
        } catch (error) {
          await rm(path.join(cache, file), { force: true });
          throw error;
        }
      } else if (action === 'delete') {
        await rm(path.join(cache, file), { force: true });
        if (!(await cached(pack === 'zh' ? packs.en : packs.zh))) {
          await rm(path.join(cache, vad), { force: true });
        }
      } else throw new Error('Unknown pack action');
    } finally {
      updating = false;
    }
  }
  const installed: string[] = [];
  if (await cached(vad)) {
    for (const [key, file] of Object.entries(packs)) {
      if (await cached(file)) installed.push(key);
    }
  }
  return installed;
}
