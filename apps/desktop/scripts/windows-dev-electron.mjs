import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import * as resedit from 'resedit';

export function windowsDevElectron(runtime, appDir) {
  const icon = fs.readFileSync(path.join(appDir, 'icons', 'icon.ico'));
  const stat = fs.statSync(runtime);
  const key = createHash('sha256').update(icon).update(`${runtime}:${stat.size}:${stat.mtimeMs}`).digest('hex');
  const cache = path.join(appDir, 'node_modules', '.cache', 'suzent-electron');
  const directory = path.join(cache, key);
  // Electron checks the executable name to identify an unpackaged app.
  const name = path.basename(runtime);
  const target = path.join(directory, name);
  if (fs.existsSync(target)) return target;

  fs.mkdirSync(cache, { recursive: true });
  const staging = fs.mkdtempSync(path.join(cache, 'build-'));
  try {
    fs.cpSync(path.dirname(runtime), staging, {
      recursive: true,
      filter: source => source !== runtime && path.basename(source) !== 'debug.log',
    });
    const executable = resedit.NtExecutable.from(fs.readFileSync(runtime));
    const resources = resedit.NtExecutableResource.from(executable);
    const { IconGroupEntry } = resedit.Resource;
    const icons = resedit.Data.IconFile.from(icon).icons.map(item => item.data);
    for (const group of IconGroupEntry.fromEntries(resources.entries)) {
      IconGroupEntry.replaceIconsForResource(resources.entries, group.id, group.lang, icons);
    }
    resources.outputResource(executable);
    fs.writeFileSync(path.join(staging, name), Buffer.from(executable.generate()));
    try {
      fs.renameSync(staging, directory);
    } catch (error) {
      if (!fs.existsSync(target)) throw error;
    }
  } finally {
    fs.rmSync(staging, { recursive: true, force: true });
  }
  return target;
}
