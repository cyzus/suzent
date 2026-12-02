import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  XMarkIcon,
  ExclamationTriangleIcon,
  ArrowTopRightOnSquareIcon,
  GlobeAltIcon,
  SparklesIcon,
} from '@heroicons/react/24/outline';
import anthropicIcon from '../../assets/provider-icons/anthropic.svg';
import openaiIcon from '../../assets/provider-icons/openai.svg';
import {
  fetchSkillsRegistry,
  installRegistrySkill,
  previewRegistrySkill,
  type RegistryProviderHealth,
  type RegistrySkillDetail,
  type RegistrySkillItem,
} from '../../lib/api';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';

export type SkillRegistrySource = 'all' | 'curated' | 'skills_sh';

interface SkillsDiscoverPanelProps {
  query: string;
  source: SkillRegistrySource;
  refreshNonce: number;
  onLoadingChange?: (loading: boolean) => void;
  onInstalled: () => void;
}

function plainDescription(description?: string): string {
  return (description || '')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function formatCompactCount(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}K`;
  return String(count);
}

/** Client-side safety net in case an older backend only returns raw skill_md. */
function stripFrontmatter(raw: string): string {
  const match = raw.match(/^---\s*\r?\n[\s\S]*?\r?\n---\s*\r?\n([\s\S]*)$/);
  return match ? match[1].trim() : raw.trim();
}

const SkillSourceIcon: React.FC<{
  item: RegistrySkillItem;
  size?: 'sm' | 'md';
}> = ({ item, size = 'sm' }) => {
  const [imgFailed, setImgFailed] = useState(false);
  const box = size === 'md' ? 'h-8 w-8' : 'h-6 w-6';
  const glyph = size === 'md' ? 'h-4 w-4' : 'h-3.5 w-3.5';
  const lowerSource = item.source.toLowerCase();

  if (lowerSource.startsWith('anthropics/')) {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-[#191919]`}
        title={item.author || item.source}
      >
        <img src={anthropicIcon} alt="Anthropic" className={glyph} />
      </span>
    );
  }

  if (lowerSource.startsWith('openai/')) {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-[#10a37f]`}
        title={item.author || item.source}
      >
        <img src={openaiIcon} alt="OpenAI" className={glyph} />
      </span>
    );
  }

  if (lowerSource.startsWith('vercel-labs/')) {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-black text-white`}
        title={item.author || item.source}
      >
        <svg viewBox="0 0 24 24" fill="currentColor" className={glyph} aria-hidden="true">
          <path d="M12 3L22 20H2L12 3z" />
        </svg>
      </span>
    );
  }

  if (item.source_type === 'well_known') {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-sky-100 text-sky-900 dark:bg-sky-900/50 dark:text-sky-200`}
        title={item.source}
      >
        <GlobeAltIcon className={glyph} />
      </span>
    );
  }

  if (item.icon_url && !imgFailed) {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center overflow-hidden border-2 border-brutal-black bg-white dark:bg-zinc-800`}
        title={item.author || item.source}
      >
        <img
          src={item.icon_url}
          alt={item.author || item.source}
          className="h-full w-full object-cover"
          loading="lazy"
          onError={() => setImgFailed(true)}
        />
      </span>
    );
  }

  return (
    <span
      className={`${box} shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-neutral-100 text-neutral-700 dark:bg-zinc-800 dark:text-zinc-300`}
      title={item.author || item.source}
    >
      <SparklesIcon className={glyph} />
    </span>
  );
};

export const SkillsDiscoverPanel: React.FC<SkillsDiscoverPanelProps> = ({
  query,
  source,
  refreshNonce,
  onLoadingChange,
  onInstalled,
}) => {
  const { t } = useI18n();
  const [debouncedQuery, setDebouncedQuery] = useState(query.trim());
  const [items, setItems] = useState<RegistrySkillItem[]>([]);
  const [health, setHealth] = useState<RegistryProviderHealth[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [installingUid, setInstallingUid] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const [previewItem, setPreviewItem] = useState<RegistrySkillItem | null>(null);
  const [previewDetail, setPreviewDetail] = useState<RegistrySkillDetail | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [activateOnInstall, setActivateOnInstall] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 260);
    return () => window.clearTimeout(timer);
  }, [query]);

  const load = useCallback(
    async (refresh = false) => {
      setLoading(true);
      onLoadingChange?.(true);
      setError(null);
      try {
        const res = await fetchSkillsRegistry({
          q: debouncedQuery,
          source,
          limit: 50,
          refresh,
        });
        setItems(res.items);
        setHealth(res.source_health);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
        onLoadingChange?.(false);
      }
    },
    [debouncedQuery, source, onLoadingChange]
  );

  useEffect(() => {
    void load(refreshNonce > 0);
  }, [load, refreshNonce]);

  useEffect(() => {
    if (!previewItem) return;
    const handleKey = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') {
        setPreviewItem(null);
        setPreviewDetail(null);
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [previewItem]);

  const degradedSources = useMemo(
    () => health.filter((h) => h.status === 'degraded' || h.status === 'stale'),
    [health]
  );

  const groupedItems = useMemo(() => {
    const groups = new Map<string, RegistrySkillItem[]>();
    items.forEach((item) => {
      const groupKey = item.provider === 'curated' ? item.author || item.source : 'skills.sh';
      groups.set(groupKey, [...(groups.get(groupKey) || []), item]);
    });
    const order = ['Anthropic', 'OpenAI', 'Vercel', 'skills.sh'];
    return [...groups.entries()]
      .sort(([left], [right]) => {
        const li = order.indexOf(left);
        const ri = order.indexOf(right);
        return (
          (li < 0 ? order.length : li) - (ri < 0 ? order.length : ri) || left.localeCompare(right)
        );
      })
      .map(([group, groupItems]) => ({
        group,
        items: groupItems,
      }));
  }, [items]);

  const openPreview = async (item: RegistrySkillItem) => {
    setPreviewItem(item);
    setPreviewDetail(null);
    setPreviewError(null);
    setPreviewLoading(true);
    try {
      const detail = await previewRegistrySkill({
        source: item.source,
        skill_id: item.name,
        provider: item.provider,
        source_type: item.source_type,
        subpath: item.subpath,
      });
      setPreviewDetail(detail);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : String(err));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleInstall = async (item: RegistrySkillItem, activate = false) => {
    setInstallingUid(item.uid);
    setBanner(null);
    try {
      const res = await installRegistrySkill({
        source: item.source,
        skill_id: item.name,
        provider: item.provider,
        source_type: item.source_type,
        subpath: item.subpath,
        activate,
      });
      setItems((prev) =>
        prev.map((entry) => (entry.uid === item.uid ? { ...entry, installed: true } : entry))
      );
      setBanner({
        kind: 'ok',
        text: t('registry.common.installSuccess', { name: res.name }),
      });
      setPreviewItem(null);
      setPreviewDetail(null);
      onInstalled();
    } catch (err) {
      setBanner({
        kind: 'err',
        text: t('registry.common.installFailed', {
          error: err instanceof Error ? err.message : String(err),
        }),
      });
    } finally {
      setInstallingUid(null);
    }
  };

  const previewDescription = useMemo(() => {
    if (!previewDetail) return previewItem?.description || '';
    return previewDetail.description || previewDetail.item.description || '';
  }, [previewDetail, previewItem]);

  const previewBody = useMemo(() => {
    if (!previewDetail) return '';
    if (previewDetail.body && previewDetail.body.trim()) return previewDetail.body;
    return stripFrontmatter(previewDetail.skill_md || '');
  }, [previewDetail]);

  return (
    <div className="space-y-5">
      {debouncedQuery.length < 2 && source !== 'curated' && (
        <p className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
          {t('registry.common.typeToSearchSkillsSh')}
        </p>
      )}

      {degradedSources.length > 0 && (
        <div className="flex items-center gap-2 border-2 border-brutal-black bg-amber-50 dark:bg-amber-950/40 px-3 py-2 font-mono text-xs text-amber-900 dark:text-amber-200">
          <ExclamationTriangleIcon className="h-4 w-4 shrink-0" />
          <span>
            {t('registry.common.degradedNotice', {
              sources: degradedSources.map((s) => s.provider).join(', '),
            })}
          </span>
        </div>
      )}

      {banner && (
        <div
          className={`border-2 border-brutal-black px-3 py-2 font-mono text-xs flex items-center justify-between ${
            banner.kind === 'ok'
              ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200'
              : 'bg-red-50 dark:bg-red-950/40 text-red-900 dark:text-red-200'
          }`}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="ml-3 underline text-[11px]"
          >
            {t('registry.common.close')}
          </button>
        </div>
      )}

      {error && (
        <div className="border-2 border-brutal-red bg-white dark:bg-zinc-900 p-4 font-mono text-xs">
          <p className="text-brutal-red">{error}</p>
          <BrutalButton size="xs" surface="flat" className="mt-2" onClick={() => void load(true)}>
            {t('registry.common.retry')}
          </BrutalButton>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="py-10 text-center font-mono text-xs text-neutral-500">
          {t('registry.common.loading')}
        </div>
      ) : groupedItems.length === 0 ? (
        <div className="border-2 border-brutal-black bg-white text-center p-10 dark:bg-zinc-800">
          <p className="font-mono text-neutral-400">{t('registry.common.empty')}</p>
        </div>
      ) : (
        <div className="space-y-5">
          {groupedItems.map((section) => (
            <section
              key={section.group}
              className="border-t border-neutral-200 pt-4 first:border-t-0 first:pt-0 dark:border-zinc-800"
            >
              <header className="mb-2 flex items-center justify-between gap-3">
                <h3 className="font-brutal text-sm uppercase tracking-tight">{section.group}</h3>
                <span className="bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] text-neutral-600 dark:bg-zinc-800 dark:text-zinc-300">
                  {t('skills.sourceCount', { count: section.items.length })}
                </span>
              </header>
              <div className="divide-y divide-neutral-200 dark:divide-zinc-800">
                {section.items.map((item) => {
                  const busy = installingUid === item.uid;
                  const desc = plainDescription(item.description);
                  return (
                    <div
                      key={item.uid}
                      role="button"
                      tabIndex={0}
                      title={item.source}
                      onClick={() => void openPreview(item)}
                      onKeyDown={(event) => {
                        if (isImeComposing(event)) return;
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault();
                          void openPreview(item);
                        }
                      }}
                      className="flex items-center gap-3 px-3 py-2 cursor-pointer transition-colors hover:bg-neutral-100 dark:hover:bg-zinc-700 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-brutal-yellow"
                    >
                      <SkillSourceIcon item={item} size="sm" />

                      <div className="min-w-0 flex-1 flex flex-col sm:flex-row sm:items-baseline sm:gap-3">
                        <div className="flex items-center gap-1.5 min-w-0 sm:max-w-[18rem] sm:shrink-0">
                          <span className="font-mono text-xs font-black uppercase truncate">
                            {item.name}
                          </span>
                          {item.source_type === 'well_known' && (
                            <span className="shrink-0 px-1 py-0.2 font-mono text-[9px] uppercase border border-brutal-black bg-sky-100 dark:bg-sky-900/40 text-sky-900 dark:text-sky-200">
                              {t('registry.common.wellKnownBadge')}
                            </span>
                          )}
                          {item.has_scripts && (
                            <span className="shrink-0 px-1 py-0.2 font-mono text-[9px] uppercase border border-brutal-black bg-amber-100 dark:bg-amber-900/40 text-amber-900 dark:text-amber-200">
                              {t('registry.common.scriptsBadge')}
                            </span>
                          )}
                        </div>
                        <span className="min-w-0 truncate text-[11px] text-neutral-600 dark:text-neutral-400">
                          {desc || item.source}
                        </span>
                      </div>

                      <div
                        className="flex items-center gap-2 shrink-0"
                        onClick={(event) => event.stopPropagation()}
                      >
                        {typeof item.installs === 'number' && (
                          <span className="hidden md:inline font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
                            {formatCompactCount(item.installs)}
                          </span>
                        )}
                        <BrutalButton
                          size="xs"
                          surface="flat"
                          variant={item.installed ? 'default' : 'primary'}
                          disabled={busy}
                          onClick={() => void handleInstall(item, false)}
                        >
                          {busy
                            ? t('registry.common.installing')
                            : item.installed
                              ? t('registry.common.installed')
                              : t('registry.common.install')}
                        </BrutalButton>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}

      {previewItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="discover-skill-detail-title"
          onClick={() => {
            setPreviewItem(null);
            setPreviewDetail(null);
          }}
        >
          <div
            className="w-full max-w-5xl max-h-[88vh] overflow-hidden bg-white dark:bg-zinc-900 border-3 border-brutal-black shadow-brutal-overlay flex flex-col"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b-3 border-brutal-black p-4 bg-white dark:bg-zinc-800">
              <div className="flex items-start gap-3 min-w-0">
                <SkillSourceIcon item={previewItem} size="md" />
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3
                      id="discover-skill-detail-title"
                      className="font-brutal text-2xl uppercase break-words leading-none"
                    >
                      {previewItem.name}
                    </h3>
                    {previewItem.homepage_url && (
                      <a
                        href={previewItem.homepage_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center text-neutral-500 hover:text-brutal-black dark:hover:text-white"
                        title={previewItem.homepage_url}
                      >
                        <ArrowTopRightOnSquareIcon className="h-4 w-4" />
                      </a>
                    )}
                  </div>
                  <p className="mt-1.5 font-mono text-xs text-neutral-500 dark:text-neutral-400 break-all">
                    {previewItem.source}
                    {previewDetail
                      ? ` · ${t('registry.common.filesCount', { count: previewDetail.files.length })}`
                      : ''}
                  </p>
                </div>
              </div>
              <BrutalIconButton
                onClick={() => {
                  setPreviewItem(null);
                  setPreviewDetail(null);
                }}
                label={t('registry.common.close')}
                className="shrink-0"
              >
                <XMarkIcon className="h-5 w-5 stroke-[3]" />
              </BrutalIconButton>
            </div>

            <div className="overflow-y-auto p-5 md:p-7 space-y-5 scrollbar-thin">
              {previewLoading && (
                <p className="font-mono text-xs text-neutral-500">{t('registry.common.loading')}</p>
              )}
              {previewError && <p className="font-mono text-xs text-brutal-red">{previewError}</p>}
              {previewDetail && (
                <>
                  {previewDetail.has_scripts && (
                    <div className="flex items-start gap-2 border-2 border-brutal-black bg-amber-50 dark:bg-amber-950/40 p-3 font-mono text-xs text-amber-900 dark:text-amber-200">
                      <ExclamationTriangleIcon className="h-4 w-4 shrink-0 mt-0.5" />
                      <span>{t('registry.common.scriptsWarning')}</span>
                    </div>
                  )}

                  <div className="flex flex-wrap gap-1.5">
                    {previewDetail.files.map((file) => (
                      <span
                        key={file}
                        className="px-1.5 py-0.5 font-mono text-[10px] bg-neutral-100 dark:bg-zinc-800 border border-neutral-300 dark:border-zinc-700"
                      >
                        {file}
                      </span>
                    ))}
                  </div>

                  {previewDescription && (
                    <div className="border-b-2 border-neutral-200 dark:border-zinc-700 pb-4">
                      <p className="font-mono text-xs uppercase text-neutral-500 dark:text-neutral-400 mb-2">
                        {t('skills.description')}
                      </p>
                      <p className="text-sm leading-relaxed text-neutral-800 dark:text-neutral-200">
                        {previewDescription}
                      </p>
                    </div>
                  )}

                  {previewBody && (
                    <div>
                      <p className="font-mono text-xs uppercase text-neutral-500 dark:text-neutral-400 mb-2">
                        {t('skills.mainBody')}
                      </p>
                      <MarkdownRenderer content={previewBody} />
                    </div>
                  )}
                </>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t-3 border-brutal-black p-4 bg-neutral-50 dark:bg-zinc-800">
              <label className="flex items-center gap-2 font-mono text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={activateOnInstall}
                  onChange={(e) => setActivateOnInstall(e.target.checked)}
                />
                <span>{t('registry.common.activateAfterInstall')}</span>
              </label>
              <div className="flex items-center gap-2">
                <BrutalButton
                  size="sm"
                  surface="flat"
                  onClick={() => {
                    setPreviewItem(null);
                    setPreviewDetail(null);
                  }}
                >
                  {t('registry.common.close')}
                </BrutalButton>
                <BrutalButton
                  size="sm"
                  variant="primary"
                  disabled={installingUid === previewItem.uid}
                  onClick={() => void handleInstall(previewItem, activateOnInstall)}
                >
                  {installingUid === previewItem.uid
                    ? t('registry.common.installing')
                    : t('registry.common.install')}
                </BrutalButton>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
