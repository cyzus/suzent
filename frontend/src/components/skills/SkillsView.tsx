import { CubeLoadingIndicator } from '../CubeLoadingIndicator';
import React, { useEffect, useMemo, useState } from 'react';
import { XMarkIcon, MagnifyingGlassIcon } from '@heroicons/react/24/outline';
import { useSkills } from '../../hooks/useSkills';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { RefreshButton } from '../RefreshButton';
import { SkillsDiscoverPanel, type SkillRegistrySource } from './SkillsDiscoverPanel';
import { useI18n } from '../../i18n';
import { Skill } from '../../types/skills';
import { isImeComposing } from '../../lib/ime';

/** Strip the light markdown skill descriptions carry so rows stay single-line. */
function plainDescription(description?: string): string {
  return (description || '')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

interface SkillsViewProps {
  chatId?: string | null;
}

const SOURCE_ORDER = [
  'official',
  'user',
  'external',
  'plugin',
  'repository',
  'working',
  'home',
  'custom',
];

export const SkillsView: React.FC<SkillsViewProps> = ({ chatId }) => {
  const { skills, loading, error, loadSkills, reload, toggle } = useSkills();
  const [selectedSkill, setSelectedSkill] = useState<Skill | null>(null);
  const [activeTab, setActiveTab] = useState<'installed' | 'discover'>('installed');
  const [query, setQuery] = useState('');
  const [discoverQuery, setDiscoverQuery] = useState('');
  const [discoverSource, setDiscoverSource] = useState<SkillRegistrySource>('all');
  const [discoverLoading, setDiscoverLoading] = useState(false);
  const [discoverRefreshNonce, setDiscoverRefreshNonce] = useState(0);
  const [enabledOnly, setEnabledOnly] = useState(false);
  const { t } = useI18n();

  useEffect(() => {
    loadSkills(chatId);
  }, [chatId, loadSkills]);

  useEffect(() => {
    if (!selectedSkill) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') {
        setSelectedSkill(null);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [selectedSkill]);

  const enabledCount = useMemo(() => skills.filter((s) => s.enabled).length, [skills]);

  const visibleSkills = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return skills.filter((skill) => {
      if (enabledOnly && !skill.enabled) return false;
      if (!needle) return true;
      return (
        skill.name.toLowerCase().includes(needle) ||
        (skill.description || '').toLowerCase().includes(needle)
      );
    });
  }, [skills, query, enabledOnly]);

  const groupedSkills = useMemo(() => {
    const groups = new Map<string, Skill[]>();
    visibleSkills.forEach((skill) => {
      const source = skill.source || 'custom';
      groups.set(source, [...(groups.get(source) || []), skill]);
    });
    return [...groups.entries()]
      .sort(([left], [right]) => {
        const leftIndex = SOURCE_ORDER.indexOf(left);
        const rightIndex = SOURCE_ORDER.indexOf(right);
        return (
          (leftIndex < 0 ? SOURCE_ORDER.length : leftIndex) -
            (rightIndex < 0 ? SOURCE_ORDER.length : rightIndex) || left.localeCompare(right)
        );
      })
      .map(([source, sourceSkills]) => ({
        source,
        skills: sourceSkills.sort((left, right) => left.name.localeCompare(right.name)),
      }));
  }, [visibleSkills]);

  const sourceLabel = (source: string): string => {
    const knownSources: Record<string, string> = {
      official: t('skills.sources.official'),
      user: t('skills.sources.user'),
      external: t('skills.sources.external'),
      plugin: t('skills.sources.plugin'),
      repository: t('skills.sources.repository'),
      working: t('skills.sources.working'),
      home: t('skills.sources.home'),
      custom: t('skills.sources.custom'),
    };
    return knownSources[source] || source;
  };

  if (loading && skills.length === 0) {
    return <CubeLoadingIndicator variant="skills" label={t('skills.loading')} />;
  }

  if (error) {
    return (
      <div className="p-6">
        <div className="border-3 border-brutal-red bg-white dark:bg-zinc-800 p-6">
          <h3 className="font-brutal text-xl text-brutal-red mb-2 uppercase">
            {t('skills.errorTitle')}
          </h3>
          <p className="font-mono text-sm">{error}</p>
          <BrutalButton onClick={() => loadSkills(chatId)} size="sm" className="mt-4">
            {t('skills.retry')}
          </BrutalButton>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full w-full overflow-y-auto px-4 md:px-6 py-5 space-y-5 max-w-5xl mx-auto scrollbar-thin">
      <div className="flex flex-wrap items-center gap-3 pb-1">
        <div className="min-w-0">
          <h2 className="font-brutal text-xl uppercase tracking-tight leading-none">
            {t('skills.title')}
          </h2>
          <p className="mt-1 text-[11px] font-mono text-neutral-500 dark:text-neutral-400">
            {t('skills.enabledCount', { enabled: enabledCount, total: skills.length })}
          </p>
        </div>

        <BrutalSegmentedTabs
          value={activeTab}
          onChange={setActiveTab}
          className="mr-auto"
          tabs={[
            { id: 'installed', label: t('registry.tabs.installed') },
            { id: 'discover', label: t('registry.tabs.discover') },
          ]}
          tabClassName="px-2.5 py-1 text-xs font-mono font-bold uppercase"
        />

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <MagnifyingGlassIcon className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
            <input
              value={activeTab === 'installed' ? query : discoverQuery}
              onChange={(event) =>
                activeTab === 'installed'
                  ? setQuery(event.target.value)
                  : setDiscoverQuery(event.target.value)
              }
              placeholder={
                activeTab === 'installed'
                  ? t('skills.searchPlaceholder')
                  : t('registry.common.searchSkillsPlaceholder')
              }
              aria-label={
                activeTab === 'installed'
                  ? t('skills.searchPlaceholder')
                  : t('registry.common.searchSkillsPlaceholder')
              }
              className="w-44 sm:w-56 border-2 border-brutal-black bg-white dark:bg-zinc-900 py-1 pl-7 pr-2 font-mono text-xs focus:outline-none focus:ring-2 focus:ring-brutal-yellow"
            />
          </div>

          {activeTab === 'installed' ? (
            <>
              <BrutalButton
                onClick={() => setEnabledOnly((value) => !value)}
                size="xs"
                surface="flat"
                isActive={enabledOnly}
                title={t('skills.enabledOnly')}
              >
                {t('skills.enabledOnly')}
              </BrutalButton>
              <RefreshButton
                onClick={() => void reload(chatId)}
                label={t('skills.reload')}
                spinning={loading}
              />
            </>
          ) : (
            <>
              {(['all', 'curated', 'skills_sh'] as const).map((src) => (
                <BrutalButton
                  key={src}
                  size="xs"
                  surface="flat"
                  isActive={discoverSource === src}
                  onClick={() => setDiscoverSource(src)}
                >
                  {src === 'all'
                    ? t('registry.sources.all')
                    : src === 'curated'
                      ? t('registry.sources.curated')
                      : t('registry.sources.skillsSh')}
                </BrutalButton>
              ))}
              <RefreshButton
                onClick={() => setDiscoverRefreshNonce((n) => n + 1)}
                label={t('registry.common.refresh')}
                spinning={discoverLoading}
              />
            </>
          )}
        </div>
      </div>

      {activeTab === 'discover' ? (
        <SkillsDiscoverPanel
          query={discoverQuery}
          source={discoverSource}
          refreshNonce={discoverRefreshNonce}
          onLoadingChange={setDiscoverLoading}
          onInstalled={() => void loadSkills(chatId)}
        />
      ) : (
        <div className="space-y-5">
          {groupedSkills.map((group) => (
            <section
              key={group.source}
              className="border-t border-neutral-200 pt-4 first:border-t-0 first:pt-0 dark:border-zinc-800"
            >
              <header className="mb-2 flex items-center justify-between gap-3">
                <h3 className="font-brutal text-sm uppercase tracking-tight">
                  {sourceLabel(group.source)}
                </h3>
                <span className="bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] text-neutral-600 dark:bg-zinc-800 dark:text-zinc-300">
                  {t('skills.sourceCount', { count: group.skills.length })}
                </span>
              </header>
              <div className="divide-y divide-neutral-200 dark:divide-zinc-800">
                {group.skills.map((skill) => (
                  <div
                    key={skill.id}
                    role="button"
                    tabIndex={0}
                    title={skill.hostPath || skill.path}
                    onClick={() => setSelectedSkill(skill)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        setSelectedSkill(skill);
                      }
                    }}
                    className={`flex items-center gap-3 px-3 py-2 cursor-pointer transition-colors hover:bg-neutral-100 dark:hover:bg-zinc-700 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-brutal-yellow ${!skill.enabled ? 'opacity-60' : ''}`}
                  >
                    <button
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation();
                        toggle(skill.id, chatId);
                      }}
                      className={`shrink-0 w-9 h-5 flex items-center border-2 border-brutal-black p-0.5 transition-colors ${skill.enabled ? 'bg-brutal-green justify-end' : 'bg-white dark:bg-zinc-700 justify-start'}`}
                      title={skill.enabled ? t('skills.disableSkill') : t('skills.enableSkill')}
                      aria-pressed={skill.enabled}
                    >
                      <div
                        className={`w-3 h-3 border-2 border-brutal-black ${skill.enabled ? 'bg-white' : 'bg-neutral-300 dark:bg-zinc-500'}`}
                      />
                    </button>
                    <div className="min-w-0 flex-1 flex flex-col sm:flex-row sm:items-baseline sm:gap-3">
                      <span className="font-mono text-xs font-black uppercase truncate sm:max-w-[16rem] sm:shrink-0">
                        {skill.name}
                      </span>
                      <span className="min-w-0 truncate text-[11px] text-neutral-600 dark:text-neutral-400">
                        {plainDescription(skill.description)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ))}
          {visibleSkills.length === 0 && (
            <div className="border-2 border-brutal-black bg-white text-center p-10 dark:bg-zinc-800">
              <p className="font-mono text-neutral-400">
                {skills.length === 0 ? t('skills.emptyTitle') : t('skills.noMatches')}
              </p>
              {skills.length === 0 && (
                <p className="text-sm text-neutral-400 mt-2">{t('skills.emptyDesc')}</p>
              )}
            </div>
          )}
        </div>
      )}

      {selectedSkill && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="skill-detail-title"
          onClick={() => setSelectedSkill(null)}
        >
          <div
            className="w-full max-w-5xl max-h-[88vh] overflow-hidden bg-white dark:bg-zinc-900 border-3 border-brutal-black shadow-brutal flex flex-col"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b-3 border-brutal-black p-4 bg-white dark:bg-zinc-800">
              <div className="min-w-0">
                <h3 id="skill-detail-title" className="font-brutal text-2xl uppercase break-words">
                  {selectedSkill.name}
                </h3>
                <p className="mt-2 font-mono text-xs text-neutral-500 dark:text-neutral-400 break-all">
                  {selectedSkill.hostPath || selectedSkill.path}
                </p>
                {selectedSkill.hostPath && selectedSkill.path !== selectedSkill.hostPath && (
                  <p className="mt-1 font-mono text-[10px] text-neutral-400 dark:text-neutral-500 break-all">
                    {t('skills.sandboxPath')}: {selectedSkill.path}
                  </p>
                )}
              </div>
              <BrutalIconButton
                onClick={() => setSelectedSkill(null)}
                label={t('common.close') || 'Close'}
                className="shrink-0"
              >
                <XMarkIcon className="h-5 w-5 stroke-[3]" />
              </BrutalIconButton>
            </div>
            <div className="overflow-y-auto p-5 md:p-7 scrollbar-thin">
              <div className="mb-5 border-b-2 border-neutral-200 dark:border-zinc-700 pb-4">
                <p className="font-mono text-xs uppercase text-neutral-500 dark:text-neutral-400 mb-2">
                  {t('skills.description')}
                </p>
                <MarkdownRenderer content={selectedSkill.description || ''} />
              </div>
              <p className="font-mono text-xs uppercase text-neutral-500 dark:text-neutral-400 mb-2">
                {t('skills.mainBody')}
              </p>
              <MarkdownRenderer content={selectedSkill.body || ''} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
