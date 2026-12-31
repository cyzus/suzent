import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckIcon, MagnifyingGlassIcon, StarIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { StarIcon as StarSolidIcon } from '@heroicons/react/24/solid';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import {
  getProviderVisual,
  normalizeProviderId,
  SHARED_PROVIDER_ICON_BADGES,
} from '../../lib/providerVisuals';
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

type RailTab = 'starred' | `provider:${string}`;

export interface ModelDropdownProps {
  label: string;
  title?: string;
  selectedValue?: string;
  options: string[];
  unregisteredModels: Set<string>;
  starredModels?: string[];
  providerLabels?: Record<string, string>;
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
  onSelect,
}: ModelDropdownProps): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeTab, setActiveTab] = useState<RailTab>('starred');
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

  const showRail = providerGroups.length > 1 || effectiveStarred.length > 0;

  const resolveInitialTab = useCallback((): RailTab => {
    if (selectedValue) {
      const prefix = modelProviderPrefix(selectedValue);
      const canonical = normalizeProviderId(prefix ?? '') || '_other';
      if (providerGroups.some((g) => g.id === canonical)) {
        return `provider:${canonical}`;
      }
    }
    if (effectiveStarred.length > 0) return 'starred';
    if (providerGroups.length > 0) return `provider:${providerGroups[0].id}`;
    return 'starred';
  }, [effectiveStarred.length, providerGroups, selectedValue]);

  const effectiveTab = useMemo((): RailTab => {
    if (activeTab === 'starred') {
      if (effectiveStarred.length > 0) return 'starred';
      return providerGroups[0] ? (`provider:${providerGroups[0].id}` as RailTab) : 'starred';
    }
    const pid = activeTab.slice('provider:'.length);
    if (providerGroups.some((g) => g.id === pid)) return activeTab;
    return providerGroups[0] ? (`provider:${providerGroups[0].id}` as RailTab) : 'starred';
  }, [activeTab, effectiveStarred.length, providerGroups]);

  const trimmedQuery = query.trim();
  const isSearching = trimmedQuery.length > 0;

  const pane = useMemo((): {
    title: string;
    models: string[];
    showProviderMeta: boolean;
  } => {
    if (isSearching) {
      const matched = options.filter((m) => matchesModelQuery(m, trimmedQuery, providerLabels));
      return {
        title: t('chatInput.allMatchingResults'),
        models: matched,
        showProviderMeta: true,
      };
    }

    if (effectiveTab === 'starred') {
      return {
        title: t('chatInput.engineGroups.starred'),
        models: effectiveStarred,
        showProviderMeta: true,
      };
    }

    const pid = effectiveTab.slice('provider:'.length);
    const group = providerGroups.find((g) => g.id === pid) ?? providerGroups[0];
    if (!group) {
      return { title: '', models: [], showProviderMeta: false };
    }
    return {
      title: group.label,
      models: group.models,
      showProviderMeta: group.hasMixedPrefixes,
    };
  }, [
    effectiveStarred,
    effectiveTab,
    isSearching,
    options,
    providerGroups,
    providerLabels,
    t,
    trimmedQuery,
  ]);

  const showCustomAdd = canAddCustomModel(query, options);

  const flatSelectableItems = useMemo(() => {
    const items: { kind: 'model' | 'custom'; value: string }[] = pane.models.map((m) => ({
      kind: 'model',
      value: m,
    }));
    if (showCustomAdd) {
      items.push({ kind: 'custom', value: trimmedQuery });
    }
    return items;
  }, [pane.models, showCustomAdd, trimmedQuery]);

  // Reset highlighted index when tab or query changes
  useEffect(() => {
    if (!open) return;
    if (selectedValue) {
      const idx = flatSelectableItems.findIndex(
        (item) => item.kind === 'model' && item.value === selectedValue
      );
      setActiveIndex(idx >= 0 ? idx : 0);
    } else {
      setActiveIndex(0);
    }
  }, [open, effectiveTab, trimmedQuery, selectedValue, flatSelectableItems]);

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
    setActiveTab(resolveInitialTab());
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
      const width = Math.min(Math.max(rect.width, 320), window.innerWidth - edge * 2);
      const left = Math.max(edge, Math.min(rect.left, window.innerWidth - width - edge));
      const spaceBelow = Math.max(0, window.innerHeight - rect.bottom - gap - edge);
      const spaceAbove = Math.max(0, rect.top - gap - edge);
      const desiredHeight = 304;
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
  }, [open]);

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
      if (flatSelectableItems.length > 0) {
        setActiveIndex((prev) => (prev + 1) % flatSelectableItems.length);
      }
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (flatSelectableItems.length > 0) {
        setActiveIndex(
          (prev) => (prev - 1 + flatSelectableItems.length) % flatSelectableItems.length
        );
      }
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      const target = flatSelectableItems[activeIndex] ?? flatSelectableItems[0];
      if (target) {
        handleSelect(target.value);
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
        aria-haspopup="listbox"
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
            className="fixed z-9999 flex overflow-hidden border border-neutral-300 bg-white shadow-lg animate-brutal-drop dark:border-zinc-600 dark:bg-zinc-800 dark:text-white"
          >
            {/* Compact 40px monochrome provider icon rail */}
            {showRail && (
              <div
                role="tablist"
                aria-orientation="vertical"
                aria-label={t('settings.roles.providersLabel')}
                className="flex w-10 shrink-0 flex-col items-center gap-1 overflow-y-auto border-r border-neutral-200 bg-neutral-50/90 px-1 py-1.5 scrollbar-none dark:border-zinc-700 dark:bg-zinc-900/70"
              >
                {effectiveStarred.length > 0 && (
                  <>
                    <button
                      ref={
                        !isSearching && effectiveTab === 'starred' ? activeRailTabRef : undefined
                      }
                      type="button"
                      role="tab"
                      aria-selected={!isSearching && effectiveTab === 'starred'}
                      title={`${t('chatInput.engineGroups.starred')} (${effectiveStarred.length})`}
                      onClick={() => {
                        setQuery('');
                        setActiveTab('starred');
                        inputRef.current?.focus();
                      }}
                      className={`inline-flex h-7 w-7 shrink-0 items-center justify-center transition-colors ${
                        isSearching
                          ? 'text-neutral-400 opacity-45 hover:opacity-100 dark:text-zinc-500'
                          : effectiveTab === 'starred'
                            ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
                            : 'text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-zinc-400 dark:hover:bg-zinc-700 dark:hover:text-white'
                      }`}
                    >
                      {!isSearching && effectiveTab === 'starred' ? (
                        <StarSolidIcon className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <StarIcon className="h-4 w-4 stroke-[1.8]" aria-hidden="true" />
                      )}
                    </button>
                    {providerGroups.length > 0 && (
                      <div className="my-0.5 h-px w-5 shrink-0 bg-neutral-200 dark:bg-zinc-700" />
                    )}
                  </>
                )}

                {providerGroups.map((group) => {
                  const tabId: RailTab = `provider:${group.id}`;
                  const active = !isSearching && effectiveTab === tabId;
                  const subBadge = SHARED_PROVIDER_ICON_BADGES[group.id];
                  return (
                    <button
                      key={group.id}
                      ref={active ? activeRailTabRef : undefined}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      title={`${group.label} (${group.models.length})`}
                      onClick={() => {
                        setQuery('');
                        setActiveTab(tabId);
                        inputRef.current?.focus();
                      }}
                      className={`relative inline-flex h-7 w-7 shrink-0 items-center justify-center transition-colors ${
                        isSearching
                          ? 'text-neutral-400 opacity-45 hover:opacity-100 dark:text-zinc-500'
                          : active
                            ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
                            : 'text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-zinc-400 dark:hover:bg-zinc-700 dark:hover:text-white'
                      }`}
                    >
                      <ProviderMonoIcon
                        providerId={group.id}
                        size="md"
                        labelFallback={group.label}
                      />
                      {subBadge && (
                        <span
                          aria-hidden="true"
                          className="absolute right-px bottom-px border border-neutral-300 bg-white/95 px-[2px] py-px font-mono text-[7px] font-bold leading-none text-neutral-700 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-200"
                        >
                          {subBadge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            )}

            {/* Right search + clean borderless list */}
            <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-white dark:bg-zinc-800">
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
                  aria-label={t('settings.roles.searchPlaceholder')}
                  placeholder={t('settings.roles.searchPlaceholder')}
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

              {pane.title && (
                <div className="flex shrink-0 items-center justify-between gap-2 bg-neutral-50/80 px-3 py-1 text-[11px] text-neutral-500 dark:bg-zinc-900/40 dark:text-zinc-400">
                  <span className="truncate font-medium">{pane.title}</span>
                  <span className="shrink-0 font-mono text-[10px] tabular-nums opacity-80">
                    {pane.models.length}
                  </span>
                </div>
              )}

              <div
                role="listbox"
                aria-label={t('settings.roles.chooseModel')}
                className="min-h-0 flex-1 overflow-y-auto py-1 scrollbar-thin"
              >
                {flatSelectableItems.length === 0 ? (
                  <div className="px-3 py-8 text-center text-xs text-neutral-400 dark:text-zinc-500">
                    {t('settings.roles.noModelsFound')}
                  </div>
                ) : (
                  <>
                    {pane.models.map((m, idx) => {
                      const isSelected = m === selectedValue;
                      const isActive = idx === activeIndex;
                      const rawPrefix = modelProviderPrefix(m);
                      return (
                        <button
                          key={m}
                          ref={isActive ? activeOptionRef : undefined}
                          type="button"
                          role="option"
                          aria-selected={isSelected}
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => handleSelect(m)}
                          title={m}
                          className={`flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left font-mono text-xs transition-colors ${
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
                            <span className="min-w-0 truncate">{stripModelPrefix(m)}</span>
                          </span>
                          <span className="flex shrink-0 items-center gap-1.5">
                            {pane.showProviderMeta && rawPrefix && (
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
                      );
                    })}

                    {showCustomAdd && (
                      <button
                        ref={pane.models.length === activeIndex ? activeOptionRef : undefined}
                        type="button"
                        role="option"
                        aria-selected={false}
                        onMouseEnter={() => setActiveIndex(pane.models.length)}
                        onClick={() => handleSelect(trimmedQuery)}
                        title={trimmedQuery}
                        className={`mt-1 w-full truncate border-t border-neutral-200 px-3 py-2 text-left font-mono text-xs font-bold transition-colors dark:border-zinc-700 dark:text-white ${
                          pane.models.length === activeIndex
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
