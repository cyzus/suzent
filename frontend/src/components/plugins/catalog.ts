import type { McpServerHealth, PluginInfo } from '../../lib/api';
import type { Skill, SkillUnavailable } from '../../types/skills';

export type CatalogKind = 'skill' | 'connection' | 'plugin';

export interface McpConnection {
  name: string;
  transport: 'url' | 'stdio';
  /** The server URL, or the command line that starts it. */
  target: string;
  enabled: boolean;
  health?: McpServerHealth;
}

interface CatalogItemBase {
  key: string;
  name: string;
  description: string;
  enabled: boolean;
  /** Short facts for the row's single metadata line, already translated. */
  meta: string[];
  /** Something the user has to fix before this works, already translated. */
  warning: string | null;
  /** False when the switch cannot change anything, e.g. a skill for another OS. */
  toggleable: boolean;
}

export type CatalogItem =
  | (CatalogItemBase & { kind: 'skill'; skill: Skill })
  | (CatalogItemBase & { kind: 'connection'; connection: McpConnection })
  | (CatalogItemBase & { kind: 'plugin'; plugin: PluginInfo });

type Translate = (key: string, params?: Record<string, unknown>) => string;

const SKILL_SOURCES = new Set([
  'official',
  'user',
  'local',
  'external',
  'plugin',
  'repository',
  'working',
  'home',
  'custom',
]);

export function plainDescription(description?: string): string {
  return (description || '')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

export function unavailableReason(unavailable: SkillUnavailable, t: Translate): string {
  if (unavailable.os.length > 0) {
    const names = unavailable.os.map((os) => {
      const key = `skills.osNames.${os}`;
      const label = t(key);
      return label === key ? os : label;
    });
    return t('skills.unavailableOs', { systems: names.join(' / ') });
  }
  return t('skills.unavailableBins', { bins: unavailable.bins.join(', ') });
}

export function skillItem(skill: Skill, t: Translate): CatalogItem {
  const source = skill.source || 'custom';
  const meta = [
    t('pluginsView.kinds.skill'),
    SKILL_SOURCES.has(source) ? t(`skills.sources.${source}`) : source,
  ];
  if (skill.draft && !skill.enabled) meta.push(t('skills.draft'));
  if (skill.unavailable) meta.push(unavailableReason(skill.unavailable, t));
  return {
    kind: 'skill',
    key: `skill:${skill.id}`,
    name: skill.name,
    description: plainDescription(skill.description),
    enabled: skill.enabled,
    meta,
    warning: null,
    toggleable: !skill.unavailable,
    skill,
  };
}

export function connectionItem(connection: McpConnection, t: Translate): CatalogItem {
  const { health } = connection;
  const warning =
    connection.enabled && health?.state === 'error'
      ? health.error || t('pluginsView.warnings.connectionFailed')
      : null;
  const meta = [
    t('pluginsView.kinds.connection'),
    connection.transport === 'url' ? hostOf(connection.target) : t('pluginsView.meta.runsLocally'),
  ];
  if (connection.enabled && health?.state === 'warming') meta.push(t('pluginsView.meta.starting'));
  return {
    kind: 'connection',
    key: `connection:${connection.name}`,
    name: connection.name,
    description: connection.target,
    enabled: connection.enabled,
    meta,
    warning,
    toggleable: true,
    connection,
  };
}

function pluginWarning(plugin: PluginInfo, t: Translate): string | null {
  if (plugin.status === 'error') return plugin.error || t('settings.plugins.statusError');
  if (!plugin.enabled) return null;
  if (plugin.missing.length > 0) return t('pluginsView.warnings.missing');
  if ((plugin.binaries ?? []).some((binary) => !binary.installed))
    return t('pluginsView.warnings.needsProgram');
  if ((plugin.integrations ?? []).some((integration) => !integration.connected))
    return t('pluginsView.warnings.needsSignIn');
  if ((plugin.integrations ?? []).some((integration) => integration.error))
    return t('pluginsView.warnings.reconnect');
  if (plugin.restartRequired) return t('settings.plugins.statusRestart');
  return null;
}

export function pluginItem(plugin: PluginInfo, t: Translate): CatalogItem {
  const meta = [t('pluginsView.kinds.plugin')];
  if (plugin.source === 'builtin') meta.push(t('settings.plugins.builtin'));
  const integrations = plugin.integrations?.length ?? 0;
  if (integrations === 1) meta.push(t('pluginsView.meta.connection'));
  else if (integrations > 1) meta.push(t('pluginsView.meta.connections', { count: integrations }));
  const tools = plugin.tools.length;
  if (tools === 1) meta.push(t('pluginsView.meta.tool'));
  else if (tools > 1) meta.push(t('pluginsView.meta.tools', { count: tools }));
  return {
    kind: 'plugin',
    key: `plugin:${plugin.id}`,
    name: plugin.name,
    description: plugin.description,
    enabled: plugin.enabled,
    meta,
    warning: pluginWarning(plugin, t),
    toggleable: true,
    plugin,
  };
}

/** Items that need the user first, then what is on, then by name. */
export function compareItems(left: CatalogItem, right: CatalogItem): number {
  const attention = Number(!!right.warning) - Number(!!left.warning);
  const enabled = Number(right.enabled) - Number(left.enabled);
  return (
    attention || enabled || left.name.localeCompare(right.name, undefined, { sensitivity: 'base' })
  );
}

export function matchesQuery(item: CatalogItem, needle: string): boolean {
  if (!needle) return true;
  return (
    item.name.toLowerCase().includes(needle) || item.description.toLowerCase().includes(needle)
  );
}
