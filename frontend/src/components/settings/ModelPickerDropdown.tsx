import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Squares2X2Icon,
  CheckIcon,
  MagnifyingGlassIcon,
  StarIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { StarIcon as StarSolidIcon } from '@heroicons/react/24/solid';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { getProviderVisual, normalizeProviderId } from '../../lib/providerVisuals';
import { ProviderMonoIcon } from '../ProviderMonoIcon';

const useIsomorphicLayoutEffect =
  typeof window !== 'undefined' ? React.useLayoutEffect : React.useEffect;

/** Strip leading `provider/` prefix for compact display while keeping nested namespaces intact. */
export function stripModelPrefix(modelId: string): string {
  const slash = modelId.indexOf('/');
  return slash > 0 && slash < modelId.length - 1 ? modelId.slice(slash + 1) : modelId;
}

/** Return the leading `provider` prefix before the first `/`, or null when unprefixed. */
export function modelProviderPrefix(modelId: string): string | null {
  const slash = modelId.indexOf('/');
  return slash > 0 && slash < modelId.length - 1 ? modelId.slice(0, slash) : null;
}

export function resolveProviderLabel(
  providerId: string,
  providerLabels?: Record<string, string>,
  otherLabel = 'Other'
): string {
  if (!providerId || providerId === '_other') return otherLabel;
  const normalized = normalizeProviderId(providerId);
  return (
    providerLabels?.[providerId] ??
    providerLabels?.[normalized] ??
    getProviderVisual(normalized)?.label ??
    providerId
  );
}

export interface ProviderModelGroup {
  id: string;
  label: string;
  models: string[];
  hasMixedPrefixes: boolean;
}

export function groupModelsByProvider(
  options: string[],
  providerLabels?: Record<string, string>,
  otherLabel = 'Other'
): ProviderModelGroup[] {
  const map = new Map<string, string[]>();
  for (const modelId of options) {
    const rawPrefix = modelProviderPrefix(modelId) ?? '';
    const key = normalizeProviderId(rawPrefix) || '_other';
    const list = map.get(key);
    if (list) list.push(modelId);
    else map.set(key, [modelId]);
  }
  return Array.from(map.entries()).map(([id, models]) => {
    const rawPrefixes = new Set(models.map((m) => modelProviderPrefix(m) ?? ''));
    return {
      id,
      label: resolveProviderLabel(id, providerLabels, otherLabel),
      models,
      hasMixedPrefixes: rawPrefixes.size > 1,
    };
  });
}

/** Multi-token match across full ID, leaf name, raw/normalized provider ID, and display label. */
export function matchesModelQuery(
  modelId: string,
  query: string,
  providerLabels?: Record<string, string>
): boolean {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  const rawPrefix = modelProviderPrefix(modelId) ?? '';
  const normalized = normalizeProviderId(rawPrefix);
  const visualLabel = getProviderVisual(normalized)?.label ?? '';
  const customLabel =
    providerLabels?.[rawPrefix] ?? (normalized ? providerLabels?.[normalized] : undefined) ?? '';
  const haystack = [
    modelId,
    stripModelPrefix(modelId),
    rawPrefix,
    normalized,
    visualLabel,
    customLabel,
  ]
    .join(' ')
    .toLowerCase();
  return tokens.every((token) => haystack.includes(token));
}

export function canAddCustomModel(query: string, options: string[]): boolean {
  const trimmed = query.trim();
  if (!trimmed || !trimmed.includes('/')) return false;
  if (trimmed.startsWith('/') || trimmed.endsWith('/')) return false;
  return !options.includes(trimmed);
}

type RailTab = 'all' | 'starred' | `provider:${string}`;

export interface ModelDropdownProps {
  label: string;
  title?: string;
  selectedValue?: string;
  options: string[];
  unregisteredModels: Set<string>;
  starredModels?: string[];
  providerLabels?: Record<string, string>;
  onToggleStar?: (model: string) => void;
  modelLabels?: Record<string, string>;
  disabledModels?: Set<string>;
  allowCustom?: boolean;
  autoLabel?: string;
  onSelect: (model: string) => void;
}

interface PopoverPosition {
  left: number;
  width: number;
  top?: number;
  bottom?: number;
  maxHeight: number;
}

export function ModelDropdown({
  label,
  title,
  selectedValue,
  options,
  unregisteredModels,
  starredModels = [],
  providerLabels,
  onToggleStar,
  modelLabels,
  disabledModels,
  allowCustom = true,
  autoLabel,
  onSelect,
}: ModelDropdownProps): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeTab, setActiveTab] = useState<RailTab>('all');
  const [activeIndex, setActiveIndex] = useState(0);
  const [pos, setPos] = useState<PopoverPosition | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeOptionRef = useRef<HTMLButtonElement | null>(null);
  const activeRailTabRef = useRef<HTMLButtonElement | null>(null);

  const otherLabel = t('settings.roles.otherProviders');
  const optionSet = useMemo(() => new Set(options), [options]);
  const effectiveStarred = useMemo(
    () => starredModels.filter((m) => optionSet.has(m)),
    [optionSet, starredModels]
  );

  const providerGroups = useMemo(
    () => groupModelsByProvider(options, providerLabels, otherLabel),
    [options, providerLabels, otherLabel]
  );

  const expanded = Boolean(onToggleStar);
  const showRail = expanded || providerGroups.length > 1 || effectiveStarred.length > 0;
  const tabs: { id: RailTab; label: string; icon: React.ReactNode }[] = [
    {
      id: 'all',
      label: t('settings.roles.allModels'),
      icon: <Squares2X2Icon className="h-4 w-4" />,
    },
    ...(expanded || effectiveStarred.length
      ? [
          {
            id: 'starred' as const,
            label: t('settings.roles.favorites'),
            icon: <StarIcon className="h-4 w-4" />,
          },
        ]
      : []),
    ...providerGroups.map((group) => ({
      id: ('provider:' + group.id) as RailTab,
      label: group.label,
      icon: <ProviderMonoIcon providerId={group.id} size="sm" labelFallback={group.label} />,
    })),
  ];
  const effectiveTab = tabs.some((tab) => tab.id === activeTab) ? activeTab : 'all';

  const trimmedQuery = query.trim();
  const isSearching = trimmedQuery.length > 0;

  const pane = useMemo((): {
    models: string[];
    showProviderMeta: boolean;
  } => {
    if (isSearching) {
      const matched = options.filter(
        (m) =>
          matchesModelQuery(m, trimmedQuery, providerLabels) ||
          modelLabels?.[m]?.toLowerCase().includes(trimmedQuery.toLowerCase())
      );
      return {
        models: matched,
        showProviderMeta: true,
      };
    }

    if (effectiveTab === 'all') {
      const favorites = new Set(effectiveStarred);
      const models = [...effectiveStarred, ...options.filter((m) => !favorites.has(m))];
      if (autoLabel) models.unshift('');
      return { models, showProviderMeta: true };
    }
    if (effectiveTab === 'starred') {
      return {
        models: effectiveStarred,
        showProviderMeta: true,
      };
    }

    const pid = effectiveTab.slice('provider:'.length);
    const group = providerGroups.find((g) => g.id === pid) ?? providerGroups[0];
    if (!group) {
      return { models: [], showProviderMeta: false };
    }
    return {
      models: group.models,
      showProviderMeta: group.hasMixedPrefixes,
    };
  }, [
    autoLabel,
    modelLabels,
    effectiveStarred,
    effectiveTab,
    isSearching,
    options,
    providerGroups,
    providerLabels,
    trimmedQuery,
  ]);

  const searchLabel = t(
    allowCustom ? 'settings.roles.searchPlaceholder' : 'chatInput.searchModelsPlaceholder'
  );
  const rowCount = Math.max(tabs.length, options.length + (autoLabel ? 1 : 0));
  const showCustomAdd = allowCustom && canAddCustomModel(query, options);

  const selectable = useMemo(() => {
    const values = pane.models.filter((m) => !disabledModels?.has(m));
    if (showCustomAdd) values.push(trimmedQuery);
    return values;
  }, [disabledModels, pane.models, showCustomAdd, trimmedQuery]);
  const indices = useMemo(
    () => new Map(selectable.map((value, index) => [value, index])),
    [selectable]
  );

  useEffect(() => {
    if (open) setActiveIndex(indices.get(selectedValue ?? '') ?? 0);
  }, [open, indices, selectedValue]);

  const closePopover = useCallback((restoreFocus = false) => {
    setOpen(false);
    setQuery('');
    if (restoreFocus) {
      triggerRef.current?.focus();
    }
  }, []);

  const handleOpenToggle = () => {
    if (open) {
      closePopover(false);
      return;
    }
    const provider =
      normalizeProviderId(modelProviderPrefix(selectedValue ?? '') ?? '') || '_other';
    const firstGroup = providerGroups.find((group) => group.id === provider) ?? providerGroups[0];
    setActiveTab(
      expanded
        ? 'all'
        : !selectedValue && effectiveStarred.length
          ? 'starred'
          : firstGroup
            ? `provider:${firstGroup.id}`
            : 'all'
    );
    setQuery('');
    setOpen(true);
  };

  const handleSelect = useCallback(
    (model: string) => {
      onSelect(model);
      closePopover(true);
    },
    [closePopover, onSelect]
  );

  useIsomorphicLayoutEffect(() => {
    if (!open) {
      setPos(null);
      return;
    }
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const edge = 8;
      const gap = 4;
      const width = Math.min(
        Math.max(rect.width, expanded ? 480 : 340),
        window.innerWidth - edge * 2
      );
      const left = Math.max(edge, Math.min(rect.left, window.innerWidth - width - edge));
      const spaceBelow = Math.max(0, window.innerHeight - rect.bottom - gap - edge);
      const spaceAbove = Math.max(0, rect.top - gap - edge);
      const desiredHeight = expanded ? Math.min(304, 48 + rowCount * 34) : 304;
      const openUp = spaceBelow < 220 && spaceAbove > spaceBelow;
      const available = Math.max(180, openUp ? spaceAbove : spaceBelow);
      const next: PopoverPosition = {
        left,
        width,
        top: openUp ? undefined : rect.bottom + gap,
        bottom: openUp ? window.innerHeight - rect.top + gap : undefined,
        maxHeight: Math.min(desiredHeight, available),
      };
      setPos((prev) =>
        prev &&
        prev.left === next.left &&
        prev.width === next.width &&
        prev.top === next.top &&
        prev.bottom === next.bottom &&
        prev.maxHeight === next.maxHeight
          ? prev
          : next
      );
    };
    const handleScroll = (event: Event) => {
      if (popoverRef.current?.contains(event.target as Node)) return;
      updatePosition();
    };
    updatePosition();
    window.addEventListener('resize', updatePosition);
    window.addEventListener('scroll', handleScroll, true);
    return () => {
      window.removeEventListener('resize', updatePosition);
      window.removeEventListener('scroll', handleScroll, true);
    };
  }, [open, expanded, rowCount]);

  useEffect(() => {
    if (!open) return;
    const raf = window.requestAnimationFrame(() => {
      inputRef.current?.focus();
      activeOptionRef.current?.scrollIntoView({ block: 'nearest' });
      activeRailTabRef.current?.scrollIntoView({ block: 'nearest' });
    });
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (containerRef.current?.contains(target) || popoverRef.current?.contains(target)) return;
      closePopover(false);
    };
    const onDocumentKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event) || event.key !== 'Escape') return;
      if (event.target === inputRef.current) return;
      event.preventDefault();
      closePopover(true);
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onDocumentKeyDown);
    return () => {
      window.cancelAnimationFrame(raf);
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onDocumentKeyDown);
    };
  }, [open, closePopover]);

  useEffect(() => {
    if (!open) return;
    activeOptionRef.current?.scrollIntoView({ block: 'nearest' });
  }, [activeIndex, open]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (isImeComposing(e)) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (selectable.length > 0) {
        setActiveIndex((prev) => (prev + 1) % selectable.length);
      }
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (selectable.length > 0) {
        setActiveIndex((prev) => (prev - 1 + selectable.length) % selectable.length);
      }
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      const target = selectable[activeIndex] ?? selectable[0];
      if (target !== undefined) {
        handleSelect(target);
      }
      return;
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      if (query) {
        setQuery('');
      } else {
        closePopover(true);
      }
    }
  };

  const selectedProviderRaw = selectedValue ? modelProviderPrefix(selectedValue) : null;
  const selectedProviderLabel = selectedProviderRaw
    ? resolveProviderLabel(selectedProviderRaw, providerLabels, otherLabel)
    : null;

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        onClick={handleOpenToggle}
        aria-haspopup="dialog"
        aria-expanded={open}
        title={title}
        className={`w-full flex items-center justify-between gap-2 px-3 py-1.5 border bg-white dark:bg-zinc-800 dark:text-white font-mono font-bold text-xs hover:border-neutral-400 hover:bg-neutral-50 focus:outline-none focus-visible:outline-none focus-visible:border-neutral-500 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 dark:focus-visible:border-zinc-400 transition-colors ${
          open
            ? 'border-neutral-400 bg-neutral-50 dark:border-zinc-500 dark:bg-zinc-700'
            : 'border-neutral-300 dark:border-zinc-600'
        }`}
      >
        <span className="flex min-w-0 flex-1 items-center gap-2">
          {selectedProviderRaw && (
            <span className="shrink-0 text-neutral-500 dark:text-zinc-400 inline-flex items-center">
              <ProviderMonoIcon
                providerId={selectedProviderRaw}
                size="xs"
                labelFallback={selectedProviderLabel ?? undefined}
              />
            </span>
          )}
          <span className="min-w-0 truncate">{label}</span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {selectedProviderLabel && (
            <span className="hidden sm:inline font-sans text-[11px] font-normal text-neutral-500 dark:text-zinc-400">
              {selectedProviderLabel}
            </span>
          )}
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            className={`h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400 transition-transform duration-150 ${
              open ? 'rotate-180' : ''
            }`}
          >
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
          </svg>
        </span>
      </button>

      {open &&
        pos &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label={t('settings.roles.chooseModel')}
            style={{
              left: pos.left,
              width: pos.width,
              top: pos.top,
              bottom: pos.bottom,
              height: pos.maxHeight,
            }}
            className="fixed z-9999 flex flex-col overflow-hidden border border-neutral-300 bg-white shadow-lg animate-brutal-drop dark:border-zinc-600 dark:bg-zinc-800 dark:text-white"
          >
            <div className="flex h-9 shrink-0 items-center gap-2 border-b border-neutral-200 px-3 dark:border-zinc-700">
              <MagnifyingGlassIcon
                aria-hidden="true"
                className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-zinc-500"
              />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={handleKeyDown}
                aria-label={searchLabel}
                placeholder={searchLabel}
                className="h-full min-w-0 flex-1 bg-transparent font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:outline-hidden dark:text-white dark:placeholder:text-zinc-500"
                spellCheck={false}
              />
              {query && (
                <button
                  type="button"
                  onClick={() => {
                    setQuery('');
                    inputRef.current?.focus();
                  }}
                  aria-label={t('settings.roles.clearSearch')}
                  className="inline-flex h-5 w-5 shrink-0 items-center justify-center text-neutral-400 hover:text-neutral-700 dark:text-zinc-500 dark:hover:text-zinc-200"
                >
                  <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              )}
            </div>

            <div className="flex flex-1 min-h-0">
              {showRail && (
                <div
                  role="tablist"
                  aria-orientation="vertical"
                  aria-label={t('settings.roles.providersLabel')}
                  className={`flex shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-neutral-200 bg-neutral-50 p-1 scrollbar-thin dark:border-zinc-700 dark:bg-zinc-900 ${expanded ? 'w-[30%] max-w-40' : 'w-10'}`}
                >
                  {tabs.map((tab) => {
                    const active = !isSearching && effectiveTab === tab.id;
                    return (
                      <button
                        type="button"
                        role="tab"
                        key={tab.id}
                        ref={active ? activeRailTabRef : undefined}
                        aria-selected={active}
                        title={tab.label}
                        onClick={() => {
                          setQuery('');
                          setActiveTab(tab.id);
                          inputRef.current?.focus();
                        }}
                        className={`flex h-8 shrink-0 items-center gap-2 text-xs transition-colors ${expanded ? 'px-2' : 'justify-center'} ${active ? 'bg-neutral-200/70 font-medium text-neutral-900 dark:bg-zinc-700 dark:text-zinc-100' : 'text-neutral-600 hover:bg-neutral-100 dark:text-zinc-400 dark:hover:bg-zinc-800'}`}
                      >
                        <span className="shrink-0">{tab.icon}</span>
                        {expanded && <span className="truncate">{tab.label}</span>}
                      </button>
                    );
                  })}
                </div>
              )}
              <div
                role="listbox"
                aria-label={t('settings.roles.chooseModel')}
                className="min-h-0 min-w-0 flex-1 overflow-y-auto py-1 scrollbar-thin"
              >
                {!pane.models.length && !showCustomAdd ? (
                  <div className="px-3 py-8 text-center text-xs text-neutral-400 dark:text-zinc-500">
                    {t('settings.roles.noModelsFound')}
                  </div>
                ) : (
                  <>
                    {pane.models.map((m) => {
                      const idx = indices.get(m) ?? -1;
                      const starred = effectiveStarred.includes(m);
                      const Star = starred ? StarSolidIcon : StarIcon;
                      const display = m ? (modelLabels?.[m] ?? stripModelPrefix(m)) : autoLabel;
                      const isSelected = m === selectedValue;
                      const isActive = idx === activeIndex;
                      const rawPrefix = modelProviderPrefix(m);
                      return (
                        <div key={m} className="flex items-center">
                          <button
                            disabled={idx < 0}
                            ref={isActive ? activeOptionRef : undefined}
                            type="button"
                            role="option"
                            aria-selected={isSelected}
                            onMouseEnter={() => {
                              if (idx >= 0) setActiveIndex(idx);
                            }}
                            onClick={() => handleSelect(m)}
                            title={modelLabels?.[m] ?? (m || autoLabel)}
                            className={`flex min-w-0 flex-1 items-center justify-between gap-2 disabled:opacity-45 px-3 py-1.5 text-left font-mono text-xs transition-colors ${
                              isActive
                                ? 'bg-neutral-100 text-neutral-900 dark:bg-zinc-700 dark:text-white'
                                : isSelected
                                  ? 'bg-neutral-50 text-neutral-900 dark:bg-zinc-700/50 dark:text-white'
                                  : 'text-neutral-800 hover:bg-neutral-50 dark:text-zinc-100 dark:hover:bg-zinc-700/50'
                            }`}
                          >
                            <span className="flex min-w-0 flex-1 items-center gap-2">
                              {pane.showProviderMeta && rawPrefix && (
                                <span className="inline-flex shrink-0 items-center text-neutral-400 dark:text-zinc-500">
                                  <ProviderMonoIcon providerId={rawPrefix} size="xs" />
                                </span>
                              )}
                              <span className="min-w-0 truncate">{display}</span>
                            </span>
                            <span className="flex shrink-0 items-center gap-1.5">
                              {!expanded && pane.showProviderMeta && rawPrefix && (
                                <span className="font-sans text-[11px] text-neutral-400 dark:text-zinc-500">
                                  {resolveProviderLabel(rawPrefix, providerLabels, otherLabel)}
                                </span>
                              )}
                              {unregisteredModels.has(m) && (
                                <span className="border border-amber-200/80 bg-amber-50/70 px-1.5 py-0.5 font-sans text-[10px] font-medium text-amber-800 dark:border-amber-500/30 dark:bg-amber-950/30 dark:text-amber-300">
                                  {t('settings.roles.unverified')}
                                </span>
                              )}
                              {isSelected && (
                                <CheckIcon
                                  aria-hidden="true"
                                  className="h-3.5 w-3.5 shrink-0 stroke-[2.5] text-neutral-900 dark:text-white"
                                />
                              )}
                            </span>
                          </button>
                          {onToggleStar && rawPrefix && idx >= 0 && (
                            <button
                              type="button"
                              aria-pressed={starred}
                              aria-label={
                                t(starred ? 'chatInput.unstarModel' : 'chatInput.starModel') +
                                ' ' +
                                m
                              }
                              onClick={() => onToggleStar(m)}
                              className={`shrink-0 p-2 hover:bg-neutral-100 dark:hover:bg-zinc-700 ${starred ? 'text-neutral-800 dark:text-zinc-200' : 'text-neutral-400 dark:text-zinc-500'}`}
                            >
                              <Star className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      );
                    })}

                    {showCustomAdd && (
                      <button
                        ref={selectable.length - 1 === activeIndex ? activeOptionRef : undefined}
                        type="button"
                        role="option"
                        aria-selected={false}
                        onMouseEnter={() => setActiveIndex(selectable.length - 1)}
                        onClick={() => handleSelect(trimmedQuery)}
                        title={trimmedQuery}
                        className={`mt-1 w-full truncate border-t border-neutral-200 px-3 py-2 text-left font-mono text-xs font-bold transition-colors dark:border-zinc-700 dark:text-white ${
                          selectable.length - 1 === activeIndex
                            ? 'bg-neutral-100 dark:bg-zinc-700'
                            : 'hover:bg-neutral-100 dark:hover:bg-zinc-700'
                        }`}
                      >
                        + {t('settings.roles.addCustom', { id: trimmedQuery })}
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
