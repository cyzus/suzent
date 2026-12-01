import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import {
  dismissMigrationNotice,
  migrationNoticePath,
  parseMigrationNotice,
  readMigrationNotice,
} from '../src/migrationNotice';

function makeTempDir(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'suzent-migration-notice-'));
}

function writeMarker(dataDir: string, content: string): string {
  const file = migrationNoticePath(dataDir);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content, 'utf8');
  return file;
}

test('migrationNoticePath resolves <dataDir>/desktop/migrated-from-source.json', () => {
  const dataDir = path.join('/tmp', 'suzent-data');
  assert.equal(
    migrationNoticePath(dataDir),
    path.join(dataDir, 'desktop', 'migrated-from-source.json')
  );
});

test('readMigrationNotice returns null when the marker file does not exist', () => {
  const dir = makeTempDir();
  assert.equal(readMigrationNotice(dir), null);
});

test('readMigrationNotice parses a valid schema v1 marker with warnings', () => {
  const dir = makeTempDir();
  writeMarker(
    dir,
    JSON.stringify({
      schema: 1,
      old_root: '/path/to/old/suzent',
      target_tag: 'v0.29.2',
      migrated_at: '2026-12-01T12:00:00Z',
      warnings: ['Turn the background service on again in Settings', '  '],
    })
  );
  assert.deepEqual(readMigrationNotice(dir), {
    schema: 1,
    old_root: '/path/to/old/suzent',
    target_tag: 'v0.29.2',
    migrated_at: '2026-12-01T12:00:00Z',
    warnings: ['Turn the background service on again in Settings'],
  });
});

test('readMigrationNotice defaults omitted warnings to an empty array', () => {
  const dir = makeTempDir();
  writeMarker(
    dir,
    JSON.stringify({
      schema: 1,
      old_root: 'C:\\Users\\suzy\\suzent',
      target_tag: 'v0.29.2',
      migrated_at: '2026-12-01T12:00:00Z',
    })
  );
  assert.deepEqual(readMigrationNotice(dir), {
    schema: 1,
    old_root: 'C:\\Users\\suzy\\suzent',
    target_tag: 'v0.29.2',
    migrated_at: '2026-12-01T12:00:00Z',
    warnings: [],
  });
});

test('parseMigrationNotice silently ignores malformed JSON, wrong schema, and invalid fields', () => {
  assert.equal(parseMigrationNotice('{not valid json'), null);
  assert.equal(parseMigrationNotice('null'), null);
  assert.equal(parseMigrationNotice('[]'), null);
  assert.equal(parseMigrationNotice('{}'), null);
  assert.equal(
    parseMigrationNotice(JSON.stringify({ schema: 2, old_root: '/old' })),
    null
  );
  assert.equal(
    parseMigrationNotice(JSON.stringify({ schema: '1', old_root: '/old' })),
    null
  );
  assert.equal(parseMigrationNotice(JSON.stringify({ schema: 1 })), null);
  assert.equal(
    parseMigrationNotice(JSON.stringify({ schema: 1, old_root: 123 })),
    null
  );
  assert.equal(
    parseMigrationNotice(
      JSON.stringify({ schema: 1, old_root: '/old', warnings: 'not-an-array' })
    ),
    null
  );
  assert.equal(
    parseMigrationNotice(
      JSON.stringify({ schema: 1, old_root: '/old', warnings: [123] })
    ),
    null
  );
});

test('readMigrationNotice returns null for corrupt marker files on disk', () => {
  const dir = makeTempDir();
  writeMarker(dir, '{corrupt');
  assert.equal(readMigrationNotice(dir), null);
});

test('dismissMigrationNotice deletes the marker and is idempotent when missing', () => {
  const dir = makeTempDir();
  // Succeeds when neither directory nor file exists.
  assert.doesNotThrow(() => dismissMigrationNotice(dir));

  const file = writeMarker(
    dir,
    JSON.stringify({
      schema: 1,
      old_root: '/old/suzent',
      target_tag: 'v0.29.2',
      migrated_at: '2026-12-01T12:00:00Z',
      warnings: [],
    })
  );
  assert.ok(fs.existsSync(file));

  dismissMigrationNotice(dir);
  assert.equal(fs.existsSync(file), false);
  assert.equal(readMigrationNotice(dir), null);

  // Calling dismiss again after deletion is a no-op.
  assert.doesNotThrow(() => dismissMigrationNotice(dir));
});
