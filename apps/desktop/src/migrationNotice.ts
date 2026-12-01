/**
 * One-time notice written by the Git-to-installer migrator at
 * `<dataDir>/desktop/migrated-from-source.json`. Missing, malformed, or
 * unsupported files are ignored silently so startup is never disrupted.
 */

import fs from 'node:fs';
import path from 'node:path';

export const MIGRATION_NOTICE_FILENAME = 'migrated-from-source.json';

export interface MigrationNotice {
  schema: 1;
  old_root: string;
  target_tag: string;
  migrated_at: string;
  warnings: string[];
}

export function migrationNoticePath(dataDir: string): string {
  return path.join(dataDir, 'desktop', MIGRATION_NOTICE_FILENAME);
}

export function parseMigrationNotice(raw: string): MigrationNotice | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
  const record = parsed as Record<string, unknown>;
  if (record.schema !== 1) return null;
  if (typeof record.old_root !== 'string') return null;
  if (record.target_tag !== undefined && typeof record.target_tag !== 'string') return null;
  if (record.migrated_at !== undefined && typeof record.migrated_at !== 'string') return null;

  let warnings: string[] = [];
  if (record.warnings !== undefined && record.warnings !== null) {
    if (
      !Array.isArray(record.warnings) ||
      !record.warnings.every((entry) => typeof entry === 'string')
    ) {
      return null;
    }
    warnings = record.warnings.filter((entry) => entry.trim().length > 0);
  }

  return {
    schema: 1,
    old_root: record.old_root,
    target_tag: typeof record.target_tag === 'string' ? record.target_tag : '',
    migrated_at: typeof record.migrated_at === 'string' ? record.migrated_at : '',
    warnings,
  };
}

export function readMigrationNotice(dataDir: string): MigrationNotice | null {
  try {
    return parseMigrationNotice(fs.readFileSync(migrationNoticePath(dataDir), 'utf8'));
  } catch {
    return null;
  }
}

export function dismissMigrationNotice(dataDir: string): void {
  try {
    fs.unlinkSync(migrationNoticePath(dataDir));
  } catch (error) {
    if ((error as NodeJS.ErrnoException)?.code !== 'ENOENT') {
      throw error;
    }
  }
}
