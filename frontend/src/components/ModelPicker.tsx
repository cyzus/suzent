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
import { useI18n } from '../i18n';
import { isImeComposing } from '../lib/ime';
import {
  getProviderVisual,
  normalizeProviderId,
  SHARED_PROVIDER_ICON_BADGES,
} from '../lib/providerVisuals';
import { ProviderMonoIcon } from './ProviderMonoIcon';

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

type RailTab = 'extra' | 'all' | 'starred' | `provider:${string}`;

interface ExtraOption {
  id: string;
  label: string;
  icon: React.ReactNode;
  hint?: string;
  disabled?: boolean;
  selected: boolean;
}
type PickerItem =
  { kind: 'model' | 'custom'; value: string } | { kind: 'extra'; option: ExtraOption };

export interface ModelPickerProps {
  layout?: 'compact' | 'expanded';
  dropUp?: boolean;
  renderTrigger?: (props: {
    ref: React.Ref<HTMLButtonElement>;
    onClick: () => void;
    'aria-expanded': boolean;
    'aria-haspopup': 'dialog';
  }) => React.ReactElement;
  searchAction?: React.ReactNode;
  footer?: React.ReactNode;
  modelHint?: (model: string, showProvider: boolean) => string;
  extraGroup?: {
    label: string;
    icon: React.ReactNode;
    active: boolean;
    keywords?: string;
    options: ExtraOption[];
    onSelect: (id: string) => void;
  };

  label: string;
  title?: string;
  selectedValue?: string;
  options: string[];
  unregisteredModels?: Set<string>;
  starredModels?: string[];
  providerLabels?: Record<string, string>;
  onToggleStar?: (model: string, starred: boolean) => void;
  modelLabels?: Record<string, string>;
  disabledModels?: Set<string>;
  allowCustom?: boolean;
  autoLabel?: string;
  onSelect: (model: string) => void;
}

export function buildPickerItems({
  models,
  disabledModels,
  extraGroup,
  query,
  showCustomAdd,
}: {
  models: string[];
  disabledModels?: Set<string>;
  extraGroup?: ModelPickerProps['extraGroup'];
  query: string;
  showCustomAdd: boolean;
}): { items: PickerItem[]; selectable: PickerItem[] } {
  const items: PickerItem[] = models.map((value) => ({ kind: 'model', value }));
  if (extraGroup) {
    const tokens = query.trim().toLowerCase().split(/\s+/);
    for (const option of extraGroup.options) {
      const text = [option.id, option.label, extraGroup.label, extraGroup.keywords]
        .join(' ')
        .toLowerCase();
      if (tokens.every((token) => text.includes(token))) items.push({ kind: 'extra', option });
    }
  }
  if (showCustomAdd) items.push({ kind: 'custom', value: query });
  const selectable = items.filter((item) =>
    item.kind === 'extra' ? !item.option.disabled : !disabledModels?.has(item.value)
  );
  return { items, selectable };
}

interface PopoverPosition {
  left: number;
  width: number;
  top?: number;
  bottom?: number;
  maxHeight: number;
}

function updateScrollFade(element: HTMLElement): void {
  const { scrollTop, scrollHeight, clientHeight } = element;
  const top = Math.min(12, Math.max(0, scrollTop));
  const bottom = Math.min(12, Math.max(0, scrollHeight - clientHeight - scrollTop));
  element.style.maskImage =
    top || bottom
      ? `linear-gradient(to bottom, transparent, black ${top}px, black calc(100% - ${bottom}px), transparent)`
      : 'none';
}

export function ModelPicker({
  layout = 'compact',
  dropUp,
  renderTrigger,
  searchAction,
  footer,
  modelHint,
  extraGroup,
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
}: ModelPickerProps): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeTab, setActiveTab] = useState<RailTab>('all');
  const [activeIndex, setActiveIndex] = useState(0);
  const [pos, setPos] = useState<PopoverPosition | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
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

  const expanded = layout === 'expanded';
  const showRail =
    !!extraGroup || expanded || providerGroups.length > 1 || effectiveStarred.length > 0;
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
    ...(extraGroup
      ? [{ id: 'extra' as const, label: extraGroup.label, icon: extraGroup.icon }]
      : []),
    ...providerGroups.map((group) => ({
      id: ('provider:' + group.id) as RailTab,
      label: group.label,
      icon: (
        <span className="relative inline-flex">
          <ProviderMonoIcon providerId={group.id} size="sm" labelFallback={group.label} />
          {!expanded && SHARED_PROVIDER_ICON_BADGES[group.id] && (
            <span
              aria-hidden="true"
              className="absolute -bottom-1 -right-1 border border-neutral-300 bg-white px-0.5 font-mono text-[8px] leading-none dark:border-zinc-600 dark:bg-zinc-900"
            >
              {SHARED_PROVIDER_ICON_BADGES[group.id]}
            </span>
          )}
        </span>
      ),
    })),
  ];
  const currentTab = tabs.find((tab) => tab.id === activeTab) ?? tabs[0];
  const effectiveTab = currentTab.id;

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

    if (effectiveTab === 'extra') return { models: [], showProviderMeta: false };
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

  const { items, selectable } = useMemo(
    () =>
      buildPickerItems({
        models: open ? pane.models : [],
        disabledModels,
        extraGroup: open && (effectiveTab === 'extra' || isSearching) ? extraGroup : undefined,
        query: trimmedQuery,
        showCustomAdd: open && showCustomAdd,
      }),
    [
      open,
      pane.models,
      disabledModels,
      extraGroup,
      effectiveTab,
      isSearching,
      trimmedQuery,
      showCustomAdd,
    ]
  );
  const indices = useMemo(
    () => new Map(selectable.map((item, index) => [item, index])),
    [selectable]
  );
  const initialIndex = selectable.findIndex((item) =>
    item.kind === 'extra' ? item.option.selected : item.value === selectedValue
  );
  useEffect(() => {
    setActiveIndex(Math.max(0, initialIndex));
  }, [open, effectiveTab, trimmedQuery, initialIndex]);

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
      extraGroup?.active || (extraGroup && !firstGroup)
        ? 'extra'
        : expanded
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

  const handleSelect = (item: PickerItem): void => {
    if (!indices.has(item)) return;
    if (item.kind === 'extra') {
      extraGroup?.onSelect(item.option.id);
      if (item.option.selected) return;
    } else onSelect(item.value);
    closePopover(true);
  };

  useIsomorphicLayoutEffect(() => {
    if (!open || !pos) return;
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) updateScrollFade(entry.target as HTMLElement);
    });
    for (const pane of [railRef.current, listRef.current]) {
      if (!pane) continue;
      updateScrollFade(pane);
      observer.observe(pane);
    }
    return () => observer.disconnect();
  }, [open, pos, items.length, tabs.length, showRail]);

  const hasFooter = Boolean(footer);
  useIsomorphicLayoutEffect(() => {
    if (!open) {
      setPos(null);
      return;
    }
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const edge = 8;
      const gap = dropUp === undefined ? 4 : 8;
      const width = Math.min(
        Math.max(rect.width, expanded ? 480 : 368),
        window.innerWidth - edge * 2
      );
      const left = Math.max(
        edge,
        Math.min(
          dropUp === undefined ? rect.left : rect.right - width,
          window.innerWidth - width - edge
        )
      );
      const spaceBelow = Math.max(0, window.innerHeight - rect.bottom - gap - edge);
      const spaceAbove = Math.max(0, rect.top - gap - edge);
      const desiredHeight = hasFooter ? 440 : expanded ? Math.min(304, 48 + rowCount * 34) : 304;
      const openUp = dropUp
        ? spaceAbove >= 220 || spaceAbove >= spaceBelow
        : spaceBelow < 220 && spaceAbove > spaceBelow;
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
  }, [open, expanded, rowCount, dropUp, hasFooter]);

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
      {renderTrigger ? (
        renderTrigger({
          ref: triggerRef,
          onClick: handleOpenToggle,
          'aria-expanded': open,
          'aria-haspopup': 'dialog',
        })
      ) : (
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
      )}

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
              height: hasFooter ? undefined : pos.maxHeight,
              maxHeight: pos.maxHeight,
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
              {searchAction}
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

            <div className={hasFooter ? 'flex h-64 min-h-0' : 'flex flex-1 min-h-0'}>
              {showRail && (
                <div
                  ref={railRef}
                  onScroll={(event) => updateScrollFade(event.currentTarget)}
                  role="tablist"
                  aria-orientation="vertical"
                  aria-label={t('settings.roles.providersLabel')}
                  className={`flex shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-neutral-200 bg-neutral-50 px-1 py-2.5 scroll-py-2.5 dark:border-zinc-700 dark:bg-zinc-900 ${expanded ? 'w-[30%] max-w-40 scrollbar-thin scrollbar-compact scrollbar-on-hover' : 'w-10 scrollbar-none'}`}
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
                ref={listRef}
                onScroll={(event) => updateScrollFade(event.currentTarget)}
                role="listbox"
                aria-label={t('settings.roles.chooseModel')}
                className="min-h-0 min-w-0 flex-1 overflow-y-auto py-1.5 scroll-py-1.5 scrollbar-thin"
              >
                {dropUp !== undefined && (
                  <div className="flex h-6 items-center justify-between gap-2 px-3 text-[11px] text-neutral-500 dark:text-zinc-400">
                    <span className="truncate">
                      {isSearching ? t('chatInput.allMatchingResults') : currentTab.label}
                    </span>
                    <span>{t('chatInput.modelCountLabel', { count: items.length })}</span>
                  </div>
                )}
                {!items.length ? (
                  <div className="px-3 py-8 text-center text-xs text-neutral-400 dark:text-zinc-500">
                    {t('settings.roles.noModelsFound')}
                  </div>
                ) : (
                  <>
                    {items.map((item) => {
                      const extra = item.kind === 'extra' ? item.option : undefined;
                      const m = item.kind === 'extra' ? '' : item.value;
                      const idx = indices.get(item) ?? -1;
                      const starred = effectiveStarred.includes(m);
                      const Star = starred ? StarSolidIcon : StarIcon;
                      const display =
                        extra?.label ??
                        (item.kind === 'custom'
                          ? '+ ' + t('settings.roles.addCustom', { id: m })
                          : m
                            ? (modelLabels?.[m] ?? stripModelPrefix(m))
                            : autoLabel);
                      const hint = extra ? extra.hint : modelHint?.(m, pane.showProviderMeta);
                      const isSelected = extra ? extra.selected : m === selectedValue;
                      const isActive = idx === activeIndex;
                      const rawPrefix = item.kind === 'model' ? modelProviderPrefix(m) : null;
                      return (
                        <div
                          key={item.kind + ':' + (extra?.id ?? m)}
                          onMouseEnter={() => {
                            if (idx >= 0) setActiveIndex(idx);
                          }}
                          className={`group/option flex items-stretch transition-colors ${dropUp !== undefined ? 'min-h-11' : 'min-h-8'} ${isActive ? 'bg-neutral-100 dark:bg-zinc-700' : isSelected ? 'bg-neutral-50 dark:bg-zinc-700/50' : 'focus-within:bg-neutral-50 dark:focus-within:bg-zinc-700/50'}`}
                        >
                          <button
                            disabled={idx < 0}
                            ref={isActive ? activeOptionRef : undefined}
                            type="button"
                            role="option"
                            aria-selected={isSelected}
                            onClick={() => handleSelect(item)}
                            title={
                              extra?.hint ?? extra?.label ?? modelLabels?.[m] ?? (m || autoLabel)
                            }
                            className="flex min-w-0 flex-1 items-center justify-between gap-2 px-3 py-1 text-left font-mono text-xs text-neutral-800 disabled:opacity-45 dark:text-zinc-100"
                          >
                            <span className="flex min-w-0 flex-1 items-center gap-2">
                              {pane.showProviderMeta && rawPrefix && (
                                <span className="inline-flex shrink-0 items-center text-neutral-400 dark:text-zinc-500">
                                  <ProviderMonoIcon providerId={rawPrefix} size="xs" />
                                </span>
                              )}
                              {extra?.icon}
                              <span className="min-w-0">
                                <span className="block truncate">{display}</span>
                                {hint && (
                                  <span className="block truncate font-sans text-[11px] text-neutral-500 dark:text-zinc-400">
                                    {hint}
                                  </span>
                                )}
                              </span>
                            </span>
                            <span className="flex shrink-0 items-center gap-1.5">
                              {!modelHint && !expanded && pane.showProviderMeta && rawPrefix && (
                                <span className="font-sans text-[11px] text-neutral-400 dark:text-zinc-500">
                                  {resolveProviderLabel(rawPrefix, providerLabels, otherLabel)}
                                </span>
                              )}
                              {unregisteredModels?.has(m) && (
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
                          {onToggleStar && item.kind === 'model' && m && idx >= 0 && (
                            <button
                              type="button"
                              aria-pressed={starred}
                              aria-label={
                                t(starred ? 'chatInput.unstarModel' : 'chatInput.starModel') +
                                ' ' +
                                m
                              }
                              onClick={() => onToggleStar(m, !starred)}
                              className={`flex shrink-0 items-center justify-center px-2.5 transition-[color,opacity] hover:text-neutral-900 dark:hover:text-zinc-100 ${starred ? 'text-neutral-500 dark:text-zinc-400' : 'text-neutral-400 dark:text-zinc-500 [@media(hover:hover)]:opacity-0 group-hover/option:opacity-100 group-focus-within/option:opacity-100'}`}
                            >
                              <Star className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </>
                )}
              </div>
            </div>
            {footer && <div className="max-h-[48%] shrink-0 overflow-y-auto">{footer}</div>}
          </div>,
          document.body
        )}
    </div>
  );
}
