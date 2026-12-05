export type MigrationWarningKind = 'service' | 'shortcuts' | 'command' | 'launchers' | 'other';

/** The updater writes English details; sort them into the few things a person can act on. */
export function migrationWarningKind(warning: string): MigrationWarningKind {
  const text = warning.toLowerCase();
  if (text.includes('background service')) return 'service';
  if (text.startsWith('old shortcuts')) return 'shortcuts';
  if (text.startsWith('old suzent command') || text.includes('cli shim')) return 'command';
  if (text.startsWith('old launchers')) return 'launchers';
  return 'other';
}
