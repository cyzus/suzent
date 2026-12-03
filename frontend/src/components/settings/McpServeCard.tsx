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
    <SettingsCard className="space-y-3">
      <SectionCardHeader
        title={t('settings.mcpServe.title')}
        description={t('settings.mcpServe.desc')}
      />
      <div>
        <div className="text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400 mb-1">
          {t('settings.mcpServe.claudeCode')}
        </div>
        <div className="flex items-center gap-2">
          <code className="flex-1 min-w-0 font-mono text-xs border-2 border-brutal-black bg-neutral-50 dark:bg-zinc-900 px-3 py-2 break-all">
            {CLAUDE_CODE_MCP_COMMAND}
          </code>
          <CopyButton value={CLAUDE_CODE_MCP_COMMAND} />
        </div>
        <p className="text-xs text-neutral-600 dark:text-neutral-400 mt-2">
          {t('settings.mcpServe.otherApps')}
        </p>
      </div>

      <div className="pt-3 border-t border-brutal-black/20 dark:border-zinc-700">
        <div className="text-xs font-bold uppercase text-neutral-500 dark:text-neutral-400">
          {t('settings.mcpServe.allowTitle')}
        </div>
        <p className="text-xs text-neutral-600 dark:text-neutral-400 mt-1">
          {t('settings.mcpServe.privacyNote')}
        </p>
        <ul className="mt-2 space-y-3">
          {SWITCHES.map(({ key, label, desc }) => (
            <li key={key} className="flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-bold">{t(label)}</div>
                {desc && (
                  <p className="text-xs text-neutral-600 dark:text-neutral-400 mt-0.5">{t(desc)}</p>
                )}
              </div>
              <BrutalOnOff
                checked={access[key]}
                onChange={(value) => toggle(key, value)}
                aria-label={t(label)}
              />
            </li>
          ))}
        </ul>
        {error && (
          <p role="alert" className="text-xs text-red-600 mt-2">
            {error}
          </p>
        )}
      </div>
    </SettingsCard>
  );
}
