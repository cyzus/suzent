import React from 'react';
import { createPortal } from 'react-dom';
import {
  CheckIcon,
  CommandLineIcon,
  MagnifyingGlassIcon,
  StarIcon,
} from '@heroicons/react/24/outline';
import { StarIcon as StarSolidIcon } from '@heroicons/react/24/solid';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import {
  getProviderInitials,
  getProviderVisual,
  normalizeProviderId,
  normalizeProviderLogoUrl,
} from '../../lib/providerVisuals';
import { normalizeThinkingForSupport, readThinkingMemoryMap } from '../../lib/thinkingMemory';
import { AcpAgentIcon } from '../AcpAgentIcon';
import type {
  AcpAgentDescriptor,
  AcpSessionConfigOption,
  ThinkingEffort,
  ThinkingSupport,
} from '../../types/api';

const ALL_EFFORTS: readonly ThinkingEffort[] = ['auto', 'off', 'low', 'medium', 'high', 'xhigh'];
const INACTIVE_ACP_VALUES = new Set(['off', 'default', 'false', 'none', 'auto']);
const useIsomorphicLayoutEffect =
  typeof window !== 'undefined' ? React.useLayoutEffect : React.useEffect;

const SHARED_ICON_BADGES: Record<string, string> = {
  chatgpt: 'C',
  ollama_cloud: 'C',
};

type RailTab = 'starred' | 'acp' | `provider:${string}`;

export interface ComposerEnginePickerProps {
  isAcpRuntime: boolean;
  currentModel?: string;
  acpAgentId?: string;
  acpAgentName?: string;
  models: string[];
  starredModels: string[];
  acpAgents: AcpAgentDescriptor[];
  canChooseRuntime: boolean;
  isExistingChat: boolean;
  dropUp?: boolean;
  thinkingEffort: ThinkingEffort;
  onThinkingChange: (next: ThinkingEffort) => void;
  modelThinkingSupport?: Record<string, ThinkingSupport>;
  thinkingDisabled?: boolean;
  acpModelOption: AcpSessionConfigOption | null;
  acpEffortOption: AcpSessionConfigOption | null;
  acpSecondaryOptions: AcpSessionConfigOption[];
  onAcpConfigOptionChange: (configId: string, currentValue: string, nextVal: string) => void;
  acpConfigDisabled?: boolean;
  onSelectModel: (modelId: string) => void;
  onSelectAcpAgent: (agentId: string) => void;
  onToggleStar?: (modelId: string, starred: boolean) => void | Promise<void>;
  onRefresh?: () => void | Promise<void>;
  refreshing?: boolean;
  placeholder?: string;
  lockedTitle?: string;
}

function splitModelId(modelId: string): { provider: string; leaf: string } {
  const idx = modelId.indexOf('/');
  if (idx <= 0) return { provider: '', leaf: modelId };
  return { provider: modelId.slice(0, idx), leaf: modelId.slice(idx + 1) };
}

function isNonDefaultAcpOption(opt: AcpSessionConfigOption): boolean {
  const v = (opt.currentValue || '').trim().toLowerCase();
  if (!v || INACTIVE_ACP_VALUES.has(v)) return false;
  return opt.options[0]?.value !== opt.currentValue;
}

function acpChoiceDisplayName(opt: AcpSessionConfigOption): string {
  const choice = opt.options.find((c) => c.value === opt.currentValue);
  return choice?.name || opt.currentValue;
}

function isSvgAssetUrl(url: string): boolean {
  return /\.svg(?:$|\?)/i.test(url) || url.startsWith('data:image/svg+xml');
}

const ProviderMonoIcon: React.FC<{ providerId: string; size?: 'sm' | 'md' }> = ({
  providerId,
  size = 'md',
}) => {
  const visual = getProviderVisual(providerId);
  const logoUrl = normalizeProviderLogoUrl(visual?.logoUrl);
  const dimClass = size === 'sm' ? 'w-3.5 h-3.5' : 'w-4 h-4';

  if (logoUrl && isSvgAssetUrl(logoUrl)) {
    return (
      <span
        aria-hidden="true"
        className={`${dimClass} shrink-0 bg-current inline-block`}
        style={{
          WebkitMaskImage: `url("${logoUrl}")`,
          maskImage: `url("${logoUrl}")`,
          WebkitMaskRepeat: 'no-repeat',
          maskRepeat: 'no-repeat',
          WebkitMaskPosition: 'center',
          maskPosition: 'center',
          WebkitMaskSize: 'contain',
          maskSize: 'contain',
        }}
      />
    );
  }

  if (logoUrl) {
    return (
      <img
        src={logoUrl}
        alt=""
        aria-hidden="true"
        className={`${dimClass} shrink-0 object-contain grayscale contrast-125`}
      />
    );
  }

  const label = visual?.label ?? (providerId || '?');
  return (
    <span
      aria-hidden="true"
      className={`font-mono font-bold tracking-tight leading-none ${
        size === 'sm' ? 'text-[8px]' : 'text-[10px]'
      }`}
    >
      {getProviderInitials(label)}
    </span>
  );
};

export const ComposerEnginePicker: React.FC<ComposerEnginePickerProps> = ({
  isAcpRuntime,
  currentModel,
  acpAgentId,
  acpAgentName,
  models,
  starredModels,
  acpAgents,
  canChooseRuntime,
  isExistingChat,
  dropUp = true,
  thinkingEffort,
  onThinkingChange,
  modelThinkingSupport,
  thinkingDisabled = false,
  acpModelOption,
  acpEffortOption,
  acpSecondaryOptions,
  onAcpConfigOptionChange,
  acpConfigDisabled = false,
  onSelectModel,
  onSelectAcpAgent,
  onToggleStar,
  onRefresh,
  refreshing = false,
  placeholder,
  lockedTitle,
}) => {
  const { t } = useI18n();
  const [isOpen, setIsOpen] = React.useState(false);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [activeTab, setActiveTab] = React.useState<RailTab>('starred');
  const [pos, setPos] = React.useState<{
    right: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
  } | null>(null);

  const triggerRef = React.useRef<HTMLButtonElement>(null);
  const popoverRef = React.useRef<HTMLDivElement>(null);
  const searchInputRef = React.useRef<HTMLInputElement>(null);
  const selectedRowRef = React.useRef<HTMLDivElement | HTMLButtonElement | null>(null);
  const activeRailTabRef = React.useRef<HTMLButtonElement | null>(null);

  // Group enabled models by canonical provider ID (merging aliases like `zai` -> `zhipuai`, `google` -> `gemini`).
  const providerGroups = React.useMemo(() => {
    const map = new Map<string, string[]>();
    for (const modelId of models) {
      const { provider } = splitModelId(modelId);
      const key = normalizeProviderId(provider) || '_other';
      const list = map.get(key) ?? [];
      list.push(modelId);
      map.set(key, list);
    }
    return Array.from(map.entries()).map(([id, list]) => {
      const rawPrefixes = new Set(list.map((m) => splitModelId(m).provider));
      return {
        id,
        label:
          id === '_other'
            ? t('chatInput.engineGroups.models')
            : (getProviderVisual(id)?.label ?? id),
        models: list,
        hasMixedPrefixes: rawPrefixes.size > 1,
      };
    });
  }, [models, t]);

  const modelSet = React.useMemo(() => new Set(models), [models]);
  const effectiveStarred = React.useMemo(
    () => starredModels.filter((m) => modelSet.has(m)),
    [modelSet, starredModels]
  );
  const starredSet = React.useMemo(() => new Set(effectiveStarred), [effectiveStarred]);

  const visibleAcpAgents = React.useMemo(() => {
    const isInstalled = (a: AcpAgentDescriptor) => a.status !== 'not_installed';
    return canChooseRuntime
      ? acpAgents.filter((a) => isInstalled(a) || a.id === acpAgentId)
      : acpAgents.filter((a) => a.id === acpAgentId);
  }, [acpAgentId, acpAgents, canChooseRuntime]);

  const hasAcpConfigControls =
    isAcpRuntime && Boolean(acpModelOption || acpEffortOption || acpSecondaryOptions.length > 0);
  const triggerDisabled = isAcpRuntime && !canChooseRuntime && !hasAcpConfigControls;

  // Read remembered per-model thinking preferences only when the popover opens or thinking updates.
  const [thinkingMemoryMap, setThinkingMemoryMap] = React.useState<Record<string, ThinkingEffort>>(
    {}
  );

  React.useEffect(() => {
    if (!isOpen) return;
    setThinkingMemoryMap(readThinkingMemoryMap());
  }, [isOpen, thinkingEffort, currentModel]);

  const currentSupport: ThinkingSupport =
    !isAcpRuntime && currentModel ? (modelThinkingSupport?.[currentModel] ?? 'effort') : 'effort';
  const effectiveThinking = normalizeThinkingForSupport(thinkingEffort, currentSupport);

  const resolveInitialTab = React.useCallback((): RailTab => {
    if (isAcpRuntime) return 'acp';
    if (currentModel) {
      const { provider } = splitModelId(currentModel);
      const key = normalizeProviderId(provider) || '_other';
      if (providerGroups.some((g) => g.id === key)) {
        return `provider:${key}`;
      }
    }
    if (effectiveStarred.length > 0) return 'starred';
    if (providerGroups.length > 0) return `provider:${providerGroups[0].id}`;
    return 'acp';
  }, [currentModel, effectiveStarred.length, isAcpRuntime, providerGroups]);

  // If the user unstars the last starred model while viewing the Starred tab, switch away cleanly.
  React.useEffect(() => {
    if (isOpen && activeTab === 'starred' && effectiveStarred.length === 0) {
      setActiveTab(resolveInitialTab());
    }
  }, [activeTab, effectiveStarred.length, isOpen, resolveInitialTab]);

  const openPopover = React.useCallback(() => {
    if (triggerDisabled) return;
    setActiveTab(resolveInitialTab());
    setSearchQuery('');
    setIsOpen(true);
  }, [resolveInitialTab, triggerDisabled]);

  const closePopover = React.useCallback(() => {
    setIsOpen(false);
    setSearchQuery('');
  }, []);

  useIsomorphicLayoutEffect(() => {
    if (!isOpen) {
      setPos(null);
      return;
    }
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const gap = 8;
      const edge = 8;
      const popoverWidth = Math.min(368, Math.max(0, window.innerWidth - edge * 2));
      const maxRight = Math.max(edge, window.innerWidth - popoverWidth - edge);
      const right = Math.min(maxRight, Math.max(edge, window.innerWidth - rect.right));
      const spaceAbove = rect.top - gap - edge;
      const spaceBelow = window.innerHeight - rect.bottom - gap - edge;
      const openUp = dropUp
        ? spaceAbove >= 220 || spaceAbove >= spaceBelow
        : spaceBelow < 220 && spaceAbove > spaceBelow;
      const available = Math.max(220, openUp ? spaceAbove : spaceBelow);
      const nextPos = {
        right,
        bottom: openUp ? window.innerHeight - rect.top + gap : undefined,
        top: openUp ? undefined : rect.bottom + gap,
        maxHeight: Math.min(440, available),
      };
      setPos((prev) =>
        prev &&
        prev.right === nextPos.right &&
        prev.top === nextPos.top &&
        prev.bottom === nextPos.bottom &&
        prev.maxHeight === nextPos.maxHeight
          ? prev
          : nextPos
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
  }, [dropUp, isOpen]);

  React.useEffect(() => {
    if (!isOpen) return;
    const raf = window.requestAnimationFrame(() => {
      searchInputRef.current?.focus();
      selectedRowRef.current?.scrollIntoView({ block: 'center' });
      activeRailTabRef.current?.scrollIntoView({ block: 'nearest' });
    });
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) return;
      closePopover();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event) || event.key !== 'Escape') return;
      event.preventDefault();
      closePopover();
      triggerRef.current?.focus();
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.cancelAnimationFrame(raf);
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [closePopover, isOpen]);

  // --- Trigger summary computation ---
  const resolvedAcpAgentDisplay = React.useMemo(() => {
    if (!isAcpRuntime || !acpAgentId) return '';
    const matched = acpAgents.find((a) => a.id === acpAgentId);
    return (
      matched?.name ||
      acpAgentName ||
      (acpAgentId === 'claude-code' ? 'Claude Code' : acpAgentId === 'codex' ? 'Codex' : acpAgentId)
    );
  }, [acpAgentId, acpAgentName, acpAgents, isAcpRuntime]);

  const acpTriggerModelText = acpModelOption
    ? acpChoiceDisplayName(acpModelOption)
    : resolvedAcpAgentDisplay;

  const acpTriggerChips = React.useMemo(() => {
    if (!isAcpRuntime) return [];
    const parts: string[] = [];
    if (acpEffortOption && isNonDefaultAcpOption(acpEffortOption)) {
      parts.push(acpChoiceDisplayName(acpEffortOption));
    }
    for (const opt of acpSecondaryOptions) {
      if (!isNonDefaultAcpOption(opt)) continue;
      const label = acpChoiceDisplayName(opt);
      parts.push(label.toLowerCase() === 'on' ? opt.name.replace(/\s+mode$/i, '') : label);
    }
    return parts;
  }, [acpEffortOption, acpSecondaryOptions, isAcpRuntime]);

  const nativeLeafName = currentModel ? splitModelId(currentModel).leaf : '';

  const nativeTriggerMeta = React.useMemo(() => {
    if (isAcpRuntime || currentSupport === 'none' || effectiveThinking === 'auto') {
      return null;
    }
    if (currentSupport === 'toggle') {
      const label =
        effectiveThinking === 'off'
          ? t('chatInput.thinkingModes.off')
          : t('chatInput.thinkingToggleOn');
      return (
        <>
          <span
            aria-hidden="true"
            className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0"
          />
          <span className="text-xs font-bold text-neutral-500 dark:text-neutral-400 shrink-0">
            {label}
          </span>
        </>
      );
    }
    if (effectiveThinking === 'off') {
      return (
        <>
          <span
            aria-hidden="true"
            className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0"
          />
          <span className="text-xs font-bold text-neutral-400 dark:text-neutral-500 shrink-0">
            {t('chatInput.thinkingModes.off')}
          </span>
        </>
      );
    }
    return (
      <>
        <span aria-hidden="true" className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0" />
        <span className="text-xs font-bold text-neutral-500 dark:text-neutral-400 shrink-0">
          {t(`chatInput.thinkingValues.${effectiveThinking}`)}
        </span>
      </>
    );
  }, [currentSupport, effectiveThinking, isAcpRuntime, t]);

  const triggerTooltip = React.useMemo(() => {
    if (triggerDisabled && lockedTitle) return lockedTitle;
    if (isAcpRuntime) {
      const bits = [resolvedAcpAgentDisplay];
      if (acpModelOption) bits.push(acpChoiceDisplayName(acpModelOption));
      if (acpEffortOption)
        bits.push(`${t('chatInput.thinkingTitle')}: ${acpChoiceDisplayName(acpEffortOption)}`);
      for (const opt of acpSecondaryOptions) {
        if (isNonDefaultAcpOption(opt)) bits.push(`${opt.name}: ${acpChoiceDisplayName(opt)}`);
      }
      return bits.filter(Boolean).join(' · ');
    }
    const thinkingDesc =
      currentSupport === 'none'
        ? t('chatInput.thinkingUnsupported')
        : `${t('chatInput.thinkingTitle')}: ${
            currentSupport === 'toggle' &&
            effectiveThinking !== 'auto' &&
            effectiveThinking !== 'off'
              ? t('chatInput.thinkingToggleOn')
              : t(`chatInput.thinkingValues.${effectiveThinking}`)
          }`;
    return [currentModel || placeholder || t('chatInput.modelPlaceholder'), thinkingDesc]
      .filter(Boolean)
      .join(' · ');
  }, [
    acpEffortOption,
    acpModelOption,
    acpSecondaryOptions,
    currentModel,
    currentSupport,
    effectiveThinking,
    isAcpRuntime,
    lockedTitle,
    placeholder,
    resolvedAcpAgentDisplay,
    t,
    triggerDisabled,
  ]);

  // --- Filtered list inside popover ---
  const trimmedQuery = searchQuery.trim().toLowerCase();
  const isSearching = trimmedQuery.length > 0;

  type ListEntry =
    | { kind: 'model'; modelId: string; provider: string; leaf: string }
    | { kind: 'acp'; agent: AcpAgentDescriptor };

  const paneEntries = React.useMemo((): {
    title: string;
    countLabel: string;
    entries: ListEntry[];
    showProviderGlyph: boolean;
    showPrefixLabel?: boolean;
  } => {
    if (isSearching) {
      const matchedModels: ListEntry[] = models
        .filter((m) => {
          const { provider, leaf } = splitModelId(m);
          const providerLabel = getProviderVisual(provider)?.label ?? provider;
          return (
            m.toLowerCase().includes(trimmedQuery) ||
            leaf.toLowerCase().includes(trimmedQuery) ||
            providerLabel.toLowerCase().includes(trimmedQuery)
          );
        })
        .map((m) => {
          const { provider, leaf } = splitModelId(m);
          return { kind: 'model' as const, modelId: m, provider, leaf };
        });

      const matchedAgents: ListEntry[] = visibleAcpAgents
        .filter(
          (a) =>
            a.id.toLowerCase().includes(trimmedQuery) ||
            (a.name || '').toLowerCase().includes(trimmedQuery) ||
            'acp'.includes(trimmedQuery)
        )
        .map((agent) => ({ kind: 'acp' as const, agent }));

      const all = [...matchedModels, ...matchedAgents];
      return {
        title: t('chatInput.allMatchingResults'),
        countLabel: t('chatInput.modelCountLabel', { count: all.length }),
        entries: all,
        showProviderGlyph: true,
      };
    }

    if (activeTab === 'starred') {
      const items: ListEntry[] = effectiveStarred.map((m) => {
        const { provider, leaf } = splitModelId(m);
        return { kind: 'model', modelId: m, provider, leaf };
      });
      return {
        title: t('chatInput.engineGroups.starred'),
        countLabel: t('chatInput.modelCountLabel', { count: items.length }),
        entries: items,
        showProviderGlyph: true,
      };
    }

    if (activeTab === 'acp') {
      const items: ListEntry[] = visibleAcpAgents.map((agent) => ({ kind: 'acp', agent }));
      return {
        title: t('chatInput.engineGroups.acp'),
        countLabel: t('chatInput.modelCountLabel', { count: items.length }),
        entries: items,
        showProviderGlyph: false,
      };
    }

    const pid = activeTab.slice('provider:'.length);
    const group = providerGroups.find((g) => g.id === pid) ?? providerGroups[0];
    if (!group) {
      return {
        title: t('chatInput.engineGroups.models'),
        countLabel: '0',
        entries: [],
        showProviderGlyph: false,
      };
    }
    const items: ListEntry[] = group.models.map((m) => {
      const { provider, leaf } = splitModelId(m);
      return { kind: 'model', modelId: m, provider, leaf };
    });
    return {
      title: group.label,
      countLabel: t('chatInput.modelCountLabel', { count: items.length }),
      entries: items,
      showProviderGlyph: false,
      showPrefixLabel: group.hasMixedPrefixes,
    };
  }, [
    activeTab,
    effectiveStarred,
    isSearching,
    models,
    providerGroups,
    t,
    trimmedQuery,
    visibleAcpAgents,
  ]);

  // --- Bottom config dock renderer ---
  const renderNativeThinkingDock = () => {
    if (currentSupport === 'none') {
      return (
        <div
          data-testid="thinking-config-dock"
          data-thinking-support="none"
          className="border-t border-neutral-200 dark:border-zinc-700 bg-neutral-50/80 dark:bg-zinc-900/60 px-3 py-2 flex items-center justify-between gap-2 shrink-0"
        >
          <span className="text-xs font-bold text-neutral-600 dark:text-neutral-300">
            {t('chatInput.thinkingTitle')}
          </span>
          <span className="text-xs font-medium text-neutral-400 dark:text-neutral-500 truncate">
            {t('chatInput.thinkingUnsupported')}
          </span>
        </div>
      );
    }

    if (currentSupport === 'toggle') {
      const choices: { value: ThinkingEffort; label: string }[] = [
        { value: 'auto', label: t('chatInput.thinkingModes.auto') },
        { value: 'medium', label: t('chatInput.thinkingToggleOn') },
        { value: 'off', label: t('chatInput.thinkingModes.off') },
      ];
      return (
        <div
          data-testid="thinking-config-dock"
          data-thinking-support="toggle"
          className="border-t border-neutral-200 dark:border-zinc-700 bg-neutral-50/80 dark:bg-zinc-900/60 px-3 py-2.5 flex flex-col gap-1.5 shrink-0"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-brutal-black dark:text-white">
              {t('chatInput.thinkingToggleLabel')}
            </span>
            {effectiveThinking !== 'auto' && (
              <span className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400 truncate">
                {t('chatInput.thinkingRememberedHint')}
              </span>
            )}
          </div>
          <div className="grid grid-cols-3 gap-0.5 p-0.5 bg-neutral-200/75 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700">
            {choices.map((item) => {
              const selected = effectiveThinking === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  disabled={thinkingDisabled}
                  aria-pressed={selected}
                  onClick={() => onThinkingChange(item.value)}
                  className={`h-7 px-2 text-xs transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                    selected
                      ? 'bg-white text-brutal-black font-bold shadow-sm ring-1 ring-brutal-black/15 dark:bg-brutal-yellow dark:text-brutal-black dark:ring-0'
                      : 'text-neutral-600 dark:text-neutral-300 font-semibold hover:text-brutal-black dark:hover:text-white'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
      );
    }

    // Full 'effort' mode: unified 6-segment control track (Auto · Off · Low · Med · High · X-High)
    return (
      <div
        data-testid="thinking-config-dock"
        data-thinking-support="effort"
        className="border-t border-neutral-200 dark:border-zinc-700 bg-neutral-50/80 dark:bg-zinc-900/60 px-3 py-2.5 flex flex-col gap-1.5 shrink-0"
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-bold text-brutal-black dark:text-white">
            {t('chatInput.thinkingSliderLabel')}
          </span>
          <span className="font-mono text-[11px] text-neutral-500 dark:text-neutral-400 truncate">
            {effectiveThinking !== 'auto'
              ? `${t(`chatInput.thinkingValues.${effectiveThinking}`)} · ${t('chatInput.thinkingRememberedHint')}`
              : t('chatInput.thinkingValues.auto')}
          </span>
        </div>
        <div className="grid grid-cols-6 gap-0.5 p-0.5 bg-neutral-200/75 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700">
          {ALL_EFFORTS.map((level) => {
            const selected = effectiveThinking === level;
            const label =
              level === 'auto'
                ? t('chatInput.thinkingModes.auto')
                : level === 'off'
                  ? t('chatInput.thinkingModes.off')
                  : t(`chatInput.thinkingValues.${level}`);
            return (
              <button
                key={level}
                type="button"
                disabled={thinkingDisabled}
                aria-pressed={selected}
                title={t(`chatInput.thinkingDescriptions.${level}`)}
                onClick={() => onThinkingChange(level)}
                className={`h-7 px-1 text-xs truncate transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                  selected
                    ? 'bg-white text-brutal-black font-bold shadow-sm ring-1 ring-brutal-black/15 dark:bg-brutal-yellow dark:text-brutal-black dark:ring-0'
                    : 'text-neutral-600 dark:text-neutral-300 font-semibold hover:text-brutal-black dark:hover:text-white'
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>
      </div>
    );
  };

  const renderAcpConfigDock = () => {
    if (!hasAcpConfigControls) return null;

    const renderOptionRow = (opt: AcpSessionConfigOption, labelOverride?: string) => {
      const useSegmented =
        opt.options.length > 0 &&
        opt.options.length <= 5 &&
        opt.options.every((c) => (c.name || c.value).length <= 12);

      return (
        <div key={opt.id} className="flex flex-col gap-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-brutal-black dark:text-white truncate">
              {labelOverride ?? opt.name}
            </span>
            {opt.description && (
              <span
                className="text-[11px] text-neutral-500 dark:text-neutral-400 truncate max-w-[60%]"
                title={opt.description}
              >
                {opt.description}
              </span>
            )}
          </div>
          {useSegmented ? (
            <div className="flex gap-0.5 p-0.5 bg-neutral-200/75 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700">
              {opt.options.map((choice) => {
                const selected = choice.value === opt.currentValue;
                return (
                  <button
                    key={choice.value}
                    type="button"
                    disabled={acpConfigDisabled}
                    aria-pressed={selected}
                    title={choice.description || undefined}
                    onClick={() => onAcpConfigOptionChange(opt.id, opt.currentValue, choice.value)}
                    className={`flex-1 h-7 px-1.5 text-xs truncate transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                      selected
                        ? 'bg-white text-brutal-black font-bold shadow-sm ring-1 ring-brutal-black/15 dark:bg-brutal-yellow dark:text-brutal-black dark:ring-0'
                        : 'text-neutral-600 dark:text-neutral-300 font-semibold hover:text-brutal-black dark:hover:text-white'
                    }`}
                  >
                    {choice.name || choice.value}
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="flex flex-wrap gap-1">
              {opt.options.map((choice) => {
                const selected = choice.value === opt.currentValue;
                return (
                  <button
                    key={choice.value}
                    type="button"
                    disabled={acpConfigDisabled}
                    aria-pressed={selected}
                    title={choice.description || undefined}
                    onClick={() => onAcpConfigOptionChange(opt.id, opt.currentValue, choice.value)}
                    className={`h-7 px-2 text-xs transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                      selected
                        ? 'bg-brutal-black text-white font-bold dark:bg-brutal-yellow dark:text-brutal-black'
                        : 'bg-neutral-200/70 dark:bg-zinc-800 text-neutral-600 dark:text-neutral-300 font-semibold hover:bg-neutral-200 dark:hover:bg-zinc-700 hover:text-brutal-black dark:hover:text-white'
                    }`}
                  >
                    {choice.name || choice.value}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      );
    };

    return (
      <div
        data-testid="acp-config-dock"
        className="border-t border-neutral-200 dark:border-zinc-700 bg-neutral-50/80 dark:bg-zinc-900/60 px-3 py-2.5 flex flex-col gap-2.5 max-h-52 overflow-y-auto scrollbar-thin shrink-0"
      >
        {acpModelOption &&
          renderOptionRow(
            acpModelOption,
            `${t('chatInput.acpSectionModel')} · ${resolvedAcpAgentDisplay}`
          )}
        {acpEffortOption && renderOptionRow(acpEffortOption, t('chatInput.thinkingSliderLabel'))}
        {acpSecondaryOptions.map((opt) => renderOptionRow(opt))}
      </div>
    );
  };

  return (
    <div
      className="chat-composer-model relative min-w-0 shrink"
      data-testid="composer-engine-picker"
      data-thinking-effort={isAcpRuntime ? undefined : effectiveThinking}
      data-thinking-support={isAcpRuntime ? undefined : currentSupport}
    >
      <button
        ref={triggerRef}
        type="button"
        disabled={triggerDisabled}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        aria-label={triggerTooltip}
        title={triggerTooltip}
        onClick={() => (isOpen ? closePopover() : openPopover())}
        className={`h-9 max-w-[260px] inline-flex items-center gap-1.5 px-2 py-1.5 text-sm font-bold text-brutal-black dark:text-white transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-brutal-blue disabled:opacity-40 disabled:cursor-not-allowed ${
          isOpen
            ? 'bg-neutral-100 dark:bg-zinc-700/80'
            : 'bg-transparent hover:bg-neutral-100 dark:hover:bg-zinc-700/60'
        }`}
      >
        {isAcpRuntime && acpAgentId ? (
          <>
            <AcpAgentIcon id={acpAgentId} className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">{acpTriggerModelText}</span>
            {acpTriggerChips.length > 0 && (
              <>
                <span
                  aria-hidden="true"
                  className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0"
                />
                <span className="max-w-[100px] text-xs font-bold text-neutral-500 dark:text-neutral-400 shrink-0 truncate">
                  {acpTriggerChips.join(' · ')}
                </span>
              </>
            )}
          </>
        ) : (
          <>
            <span className="truncate">
              {nativeLeafName || (placeholder ?? t('chatInput.modelPlaceholder').toUpperCase())}
            </span>
            {nativeTriggerMeta}
          </>
        )}
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          className={`w-3.5 h-3.5 shrink-0 text-neutral-400 dark:text-neutral-500 transition-transform duration-150 ${
            isOpen ? 'rotate-180' : ''
          }`}
        >
          <path d="m4.5 15.75 7.5-7.5 7.5 7.5" />
        </svg>
      </button>

      {isOpen &&
        pos &&
        createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label={t('chatInput.modelPlaceholder')}
            style={{
              right: pos.right,
              top: pos.top,
              bottom: pos.bottom,
              maxHeight: pos.maxHeight,
            }}
            className="fixed z-[9999] w-[min(368px,calc(100vw-16px))] bg-white dark:bg-zinc-800 border-2 border-brutal-black shadow-brutal-overlay flex flex-col overflow-hidden animate-brutal-drop text-left"
          >
            {/* Upper split: bounded height so both Left Rail and Right List fill 100% with zero dead whitespace */}
            <div className="flex min-h-0 flex-1 h-[292px] overflow-hidden">
              {/* Left 40px Monochrome Provider Icon Rail */}
              <div
                role="tablist"
                aria-orientation="vertical"
                aria-label={t('chatInput.engineGroups.models')}
                className="w-10 shrink-0 bg-neutral-50/90 dark:bg-zinc-900/70 border-r border-neutral-200 dark:border-zinc-700 py-1.5 px-1 flex flex-col items-center gap-1 overflow-y-auto scrollbar-none"
              >
                {effectiveStarred.length > 0 && (
                  <button
                    ref={!isSearching && activeTab === 'starred' ? activeRailTabRef : undefined}
                    type="button"
                    role="tab"
                    aria-selected={!isSearching && activeTab === 'starred'}
                    title={`${t('chatInput.engineGroups.starred')} (${effectiveStarred.length})`}
                    onClick={() => {
                      setSearchQuery('');
                      setActiveTab('starred');
                    }}
                    className={`w-7 h-7 shrink-0 inline-flex items-center justify-center transition-colors ${
                      isSearching
                        ? 'text-neutral-400 dark:text-neutral-500 opacity-45 hover:opacity-100'
                        : activeTab === 'starred'
                          ? 'bg-brutal-black text-white dark:bg-brutal-yellow dark:text-brutal-black'
                          : 'text-neutral-500 dark:text-neutral-400 hover:bg-neutral-200/70 dark:hover:bg-zinc-700 hover:text-brutal-black dark:hover:text-white'
                    }`}
                  >
                    {!isSearching && activeTab === 'starred' ? (
                      <StarSolidIcon className="w-4 h-4" />
                    ) : (
                      <StarIcon className="w-4 h-4 stroke-[1.8]" />
                    )}
                  </button>
                )}

                {visibleAcpAgents.length > 0 && (
                  <button
                    ref={!isSearching && activeTab === 'acp' ? activeRailTabRef : undefined}
                    type="button"
                    role="tab"
                    aria-selected={!isSearching && activeTab === 'acp'}
                    title={`${t('chatInput.engineGroups.acp')} (${visibleAcpAgents.length})`}
                    onClick={() => {
                      setSearchQuery('');
                      setActiveTab('acp');
                    }}
                    className={`w-7 h-7 shrink-0 inline-flex items-center justify-center transition-colors ${
                      isSearching
                        ? 'text-neutral-400 dark:text-neutral-500 opacity-45 hover:opacity-100'
                        : activeTab === 'acp'
                          ? 'bg-brutal-black text-white dark:bg-brutal-yellow dark:text-brutal-black'
                          : 'text-neutral-500 dark:text-neutral-400 hover:bg-neutral-200/70 dark:hover:bg-zinc-700 hover:text-brutal-black dark:hover:text-white'
                    }`}
                  >
                    <CommandLineIcon className="w-4 h-4 stroke-[1.8]" />
                  </button>
                )}

                {(effectiveStarred.length > 0 || visibleAcpAgents.length > 0) &&
                  providerGroups.length > 0 && (
                    <div className="w-5 h-px bg-neutral-200 dark:bg-zinc-700 my-0.5 shrink-0" />
                  )}

                {providerGroups.map((group) => {
                  const tabId: RailTab = `provider:${group.id}`;
                  const active = !isSearching && activeTab === tabId;
                  const subBadge = SHARED_ICON_BADGES[group.id];
                  return (
                    <button
                      key={group.id}
                      ref={active ? activeRailTabRef : undefined}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      title={`${group.label} (${group.models.length})`}
                      onClick={() => {
                        setSearchQuery('');
                        setActiveTab(tabId);
                      }}
                      className={`relative w-7 h-7 shrink-0 inline-flex items-center justify-center transition-colors ${
                        isSearching
                          ? 'text-neutral-400 dark:text-neutral-500 opacity-45 hover:opacity-100'
                          : active
                            ? 'bg-brutal-black text-white dark:bg-brutal-yellow dark:text-brutal-black'
                            : 'text-neutral-500 dark:text-neutral-400 hover:bg-neutral-200/70 dark:hover:bg-zinc-700 hover:text-brutal-black dark:hover:text-white'
                      }`}
                    >
                      <ProviderMonoIcon providerId={group.id} size="md" />
                      {subBadge && (
                        <span
                          aria-hidden="true"
                          className="absolute right-[1px] bottom-[1px] px-[2px] py-px font-mono text-[7px] font-bold leading-none bg-white/95 dark:bg-zinc-900 text-neutral-700 dark:text-neutral-200 border border-neutral-300 dark:border-zinc-600"
                        >
                          {subBadge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Right Main List Pane */}
              <div className="flex-1 min-w-0 min-h-0 flex flex-col bg-white dark:bg-zinc-800">
                {/* Clean borderless integrated Search + Ghost Refresh */}
                <div className="h-9 flex items-center gap-1.5 px-2.5 border-b border-neutral-200 dark:border-zinc-700 shrink-0">
                  <MagnifyingGlassIcon
                    aria-hidden="true"
                    className="w-3.5 h-3.5 text-neutral-400 dark:text-neutral-500 shrink-0"
                  />
                  <input
                    ref={searchInputRef}
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={t('chatInput.searchModelsPlaceholder')}
                    className="flex-1 min-w-0 h-full bg-transparent font-mono text-xs font-medium text-brutal-black dark:text-white placeholder:text-neutral-400 dark:placeholder:text-neutral-500 focus:outline-none"
                  />
                  {onRefresh && (
                    <button
                      type="button"
                      disabled={refreshing}
                      onClick={() => void onRefresh()}
                      title={
                        refreshing ? t('chatInput.refreshingModels') : t('chatInput.refreshModels')
                      }
                      aria-label={
                        refreshing ? t('chatInput.refreshingModels') : t('chatInput.refreshModels')
                      }
                      className="w-6 h-6 shrink-0 inline-flex items-center justify-center text-neutral-400 dark:text-neutral-500 hover:text-brutal-black dark:hover:text-white hover:bg-neutral-100 dark:hover:bg-zinc-700 disabled:opacity-40 transition-colors"
                    >
                      <svg
                        className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`}
                        viewBox="0 0 16 16"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.8"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M13.5 8A5.5 5.5 0 1 1 8 2.5c1.8 0 3.4.87 4.4 2.2"
                        />
                        <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 2v3h-3" />
                      </svg>
                    </button>
                  )}
                </div>

                {/* Current Provider / Section Subheader */}
                <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-neutral-200 dark:border-zinc-700 bg-neutral-100/80 dark:bg-zinc-900/50 shrink-0">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-widest text-neutral-600 dark:text-neutral-300 truncate">
                    {paneEntries.title}
                  </span>
                  <span className="font-mono text-[10px] font-semibold text-neutral-500 dark:text-neutral-400 shrink-0">
                    {paneEntries.countLabel}
                  </span>
                </div>

                {/* Scrollable Entries — fills 100% of remaining height down to config dock */}
                <div className="flex-1 min-h-0 overflow-y-auto scrollbar-thin">
                  {paneEntries.entries.length === 0 ? (
                    <div className="px-3 py-8 text-xs text-neutral-400 dark:text-neutral-500 text-center">
                      {t('chatInput.noModelsMatch')}
                    </div>
                  ) : (
                    paneEntries.entries.map((entry) => {
                      if (entry.kind === 'acp') {
                        const agent = entry.agent;
                        const unavailable = agent.status === 'not_installed';
                        const selected = isAcpRuntime && acpAgentId === agent.id;
                        const rowDisabled = unavailable || (!canChooseRuntime && !selected);
                        const hint = unavailable
                          ? agent.docs_url || agent.install_command?.length
                            ? t('chatInput.acpInstallHint')
                            : t('chatInput.acpNotInstalled')
                          : !selected && isExistingChat && canChooseRuntime
                            ? t('chatInput.acpSwitchForkHint')
                            : undefined;
                        return (
                          <button
                            key={`acp:${agent.id}`}
                            ref={
                              selected
                                ? (el) => {
                                    selectedRowRef.current = el;
                                  }
                                : undefined
                            }
                            type="button"
                            disabled={rowDisabled}
                            onClick={() => {
                              if (rowDisabled) return;
                              onSelectAcpAgent(agent.id);
                              if (!selected) closePopover();
                            }}
                            className={`w-full flex items-center gap-2 px-3 py-2 text-left border-b border-neutral-100/80 dark:border-zinc-700/50 last:border-b-0 transition-colors ${
                              rowDisabled
                                ? 'bg-white dark:bg-zinc-800 text-neutral-400 dark:text-neutral-500 cursor-not-allowed'
                                : selected
                                  ? 'bg-neutral-100 text-brutal-black dark:bg-zinc-700/80 dark:text-white'
                                  : 'bg-white dark:bg-zinc-800 text-neutral-800 dark:text-neutral-200 hover:bg-neutral-50 dark:hover:bg-zinc-700/50'
                            }`}
                          >
                            <AcpAgentIcon id={agent.id} className="w-4 h-4 shrink-0" />
                            <div className="min-w-0 flex-1">
                              <div className="text-sm font-bold truncate">
                                {agent.name || agent.id}
                              </div>
                              {hint && (
                                <div className="text-[11px] font-medium text-neutral-500 dark:text-neutral-400 truncate mt-0.5">
                                  {hint}
                                </div>
                              )}
                            </div>
                            {selected && (
                              <CheckIcon
                                aria-hidden="true"
                                className="w-3.5 h-3.5 shrink-0 stroke-[2.5] text-brutal-black dark:text-brutal-yellow"
                              />
                            )}
                          </button>
                        );
                      }

                      const selected = !isAcpRuntime && currentModel === entry.modelId;
                      const isStarred = starredSet.has(entry.modelId);
                      const rowDisabled = isAcpRuntime && !canChooseRuntime;
                      const remembered = thinkingMemoryMap[entry.modelId];
                      const support = modelThinkingSupport?.[entry.modelId] ?? 'effort';
                      const effectiveRowThinking = remembered
                        ? normalizeThinkingForSupport(remembered, support)
                        : null;
                      const metaParts: string[] = [];
                      if (
                        (paneEntries.showProviderGlyph || paneEntries.showPrefixLabel) &&
                        entry.provider
                      ) {
                        metaParts.push(entry.provider);
                      }
                      if (
                        effectiveRowThinking &&
                        effectiveRowThinking !== 'auto' &&
                        support !== 'none'
                      ) {
                        const label =
                          support === 'toggle' && effectiveRowThinking !== 'off'
                            ? t('chatInput.thinkingToggleOn')
                            : t(`chatInput.thinkingValues.${effectiveRowThinking}`);
                        metaParts.push(`${t('chatInput.thinkingTitle')}: ${label}`);
                      }

                      return (
                        <div
                          key={`model:${entry.modelId}`}
                          ref={
                            selected
                              ? (el) => {
                                  selectedRowRef.current = el;
                                }
                              : undefined
                          }
                          className={`group flex items-stretch border-b border-neutral-100/80 dark:border-zinc-700/40 last:border-b-0 transition-colors ${
                            rowDisabled
                              ? 'bg-white dark:bg-zinc-800 text-neutral-400 dark:text-neutral-500 cursor-not-allowed'
                              : selected
                                ? 'bg-neutral-100 text-brutal-black dark:bg-zinc-700/80 dark:text-white'
                                : 'bg-white dark:bg-zinc-800 text-neutral-800 dark:text-neutral-200 hover:bg-neutral-50 dark:hover:bg-zinc-700/45'
                          }`}
                        >
                          <button
                            type="button"
                            disabled={rowDisabled}
                            onClick={() => {
                              if (rowDisabled) return;
                              onSelectModel(entry.modelId);
                              closePopover();
                            }}
                            title={entry.modelId}
                            className="flex-1 min-w-0 px-3 py-1.5 text-left flex items-center gap-2 disabled:cursor-not-allowed"
                          >
                            {paneEntries.showProviderGlyph && entry.provider && (
                              <span className="text-neutral-400 dark:text-neutral-500 shrink-0">
                                <ProviderMonoIcon providerId={entry.provider} size="sm" />
                              </span>
                            )}
                            <div className="min-w-0 flex-1">
                              <div className="text-sm font-bold leading-snug truncate">
                                {entry.leaf}
                              </div>
                              {metaParts.length > 0 && (
                                <div className="text-[11px] font-medium text-neutral-500 dark:text-neutral-400 truncate mt-0.5">
                                  {metaParts.join(' · ')}
                                </div>
                              )}
                            </div>
                            {selected && (
                              <CheckIcon
                                aria-hidden="true"
                                className="w-3.5 h-3.5 shrink-0 stroke-[2.5] text-brutal-black dark:text-brutal-yellow"
                              />
                            )}
                          </button>
                          {onToggleStar && !rowDisabled && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void onToggleStar(entry.modelId, !isStarred);
                              }}
                              title={
                                isStarred ? t('chatInput.unstarModel') : t('chatInput.starModel')
                              }
                              aria-label={
                                isStarred ? t('chatInput.unstarModel') : t('chatInput.starModel')
                              }
                              aria-pressed={isStarred}
                              className={`px-2.5 shrink-0 inline-flex items-center justify-center text-xs transition-opacity ${
                                isStarred
                                  ? 'text-amber-500 dark:text-amber-400 opacity-100'
                                  : 'text-neutral-400 opacity-0 group-hover:opacity-75 hover:!opacity-100'
                              }`}
                            >
                              {isStarred ? '★' : '☆'}
                            </button>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            </div>

            {/* Bottom Fixed Config Dock (closest to cursor in dropUp layout) */}
            {isAcpRuntime ? renderAcpConfigDock() : renderNativeThinkingDock()}
          </div>,
          document.body
        )}
    </div>
  );
};
