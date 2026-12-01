// Verifies the shared desktop app icons exist in this package, where the main
// process and electron-builder look for them.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const iconsDir = path.resolve(here, '..', 'icons');
const files = [
  '32x32.png',
  '128x128.png',
  '128x128@2x.png',
  'icon.png',
  'icon.ico',
  'icon.icns',
  'tray-template.png',
];

const missing = files.filter((file) => !fs.existsSync(path.join(iconsDir, file)));
if (missing.length > 0) {
  throw new Error(
    `Missing desktop icons in ${path.relative(process.cwd(), iconsDir) || '.'}: ${missing.join(', ')}`,
  );
}
console.log(`Verified ${files.length} icons in ${path.relative(process.cwd(), iconsDir) || '.'}`);
