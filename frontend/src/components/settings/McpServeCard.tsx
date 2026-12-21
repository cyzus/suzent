import React, { useEffect, useState } from 'react';

import { useI18n } from '../../i18n';
import {
  fetchExternalAgentAccess,
  saveExternalAgentAccess,
  type ExternalAgentAccess,
} from '../../lib/api';
import { BrutalOnOff } from '../BrutalOnOff';
import { CopyButton } from './CopyButton';
import { SectionCardHeader, SettingsCard } from './SettingsCard';

export const CLAUDE_CODE_MCP_COMMAND = 'claude mcp add suzent -- suzent mcp serve';

const MCP_JSON_CONFIG = `{
  "mcpServers": {
    "suzent": { "command": "suzent", "args": ["mcp", "serve"] }
  }
}`;

const SETUP_EXAMPLES: Array<{ app: string; hint?: string; value: string }> = [
  {
    app: 'settings.mcpServe.claudeCode',
    value: CLAUDE_CODE_MCP_COMMAND,
  },
  {
    app: 'settings.mcpServe.codex',
    value: 'codex mcp add suzent -- suzent mcp serve',
  },
  {
    app: 'settings.mcpServe.geminiCli',
    value: 'gemini mcp add suzent suzent mcp serve',
  },
  {
    app: 'settings.mcpServe.antigravity',
    value: 'agy mcp add suzent -- suzent mcp serve',
  },
  {
    app: 'settings.mcpServe.jsonApps',
    hint: 'settings.mcpServe.jsonHint',
    value: MCP_JSON_CONFIG,
  },
];

const DEFAULT_ACCESS: ExternalAgentAccess = {
  memory_read: true,
  memory_write: false,
  chats_read: false,
  notify: false,
};

const SWITCHES: Array<{ key: keyof ExternalAgentAccess; label: string; desc?: string }> = [
  { key: 'memory_read', label: 'settings.mcpServe.memoryRead' },
  {
    key: 'memory_write',
    label: 'settings.mcpServe.memoryWrite',
    desc: 'settings.mcpServe.memoryWriteDesc',
  },
  { key: 'chats_read', label: 'settings.mcpServe.chatsRead' },
  { key: 'notify', label: 'settings.mcpServe.notify', desc: 'settings.mcpServe.notifyDesc' },
];

/** How other agents connect to Suzent over MCP, and what they may do. */
export function McpServeCard(): React.ReactElement {
  const { t } = useI18n();
  const [access, setAccess] = useState<ExternalAgentAccess>(DEFAULT_ACCESS);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    fetchExternalAgentAccess()
      .then((next) => {
        if (!cancelled && next) setAccess(next);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const toggle = (key: keyof ExternalAgentAccess, value: boolean): void => {
    const previous = access;
    setError('');
    setAccess({ ...access, [key]: value });
    saveExternalAgentAccess({ [key]: value })
      .then(setAccess)
      .catch(() => {
        setAccess(previous);
        setError(t('settings.mcpServe.saveFailed'));
      });
  };

  return (
    <SettingsCard className="space-y-4">
      <SectionCardHeader
        className="mb-0!"
        title={t('settings.mcpServe.title')}
        description={t('settings.mcpServe.desc')}
      />
      <div className="space-y-2.5">
        {SETUP_EXAMPLES.map(({ app, hint, value }) => (
          <div key={app}>
            <div className="flex items-baseline gap-2 mb-1">
              <span className="text-xs font-medium text-neutral-600 dark:text-zinc-400">
                {t(app)}
              </span>
              {hint && (
                <span className="text-[11px] text-neutral-400 dark:text-zinc-500">{t(hint)}</span>
              )}
            </div>
            <div className="flex items-start gap-2">
              <pre className="flex-1 min-w-0 m-0 font-mono text-xs border border-neutral-200 dark:border-zinc-700 bg-neutral-50 dark:bg-zinc-900 px-3 py-1.5 whitespace-pre-wrap break-all">
                {value}
              </pre>
              <CopyButton value={value} />
            </div>
          </div>
        ))}
      </div>

      <div className="pt-3 border-t border-neutral-200 dark:border-zinc-700">
        <div className="text-xs font-medium text-neutral-500 dark:text-zinc-400">
          {t('settings.mcpServe.allowTitle')}
        </div>
        <ul className="mt-2 divide-y divide-neutral-200/80 dark:divide-zinc-800">
          {SWITCHES.map(({ key, label, desc }) => (
            <li
              key={key}
              className="flex items-center justify-between gap-4 py-2.5 first:pt-1 last:pb-0"
            >
              <div className="min-w-0">
                <div className="text-sm font-medium text-neutral-900 dark:text-white">
                  {t(label)}
                </div>
                {desc && (
                  <p className="text-xs text-neutral-500 dark:text-zinc-400 mt-0.5">{t(desc)}</p>
                )}
              </div>
              <BrutalOnOff
                size="sm"
                checked={access[key]}
                onChange={(value) => toggle(key, value)}
                aria-label={t(label)}
              />
            </li>
          ))}
        </ul>
        {error && (
          <p role="alert" className="text-xs text-red-700 dark:text-red-300 mt-2">
            {error}
          </p>
        )}
      </div>
    </SettingsCard>
  );
}
