import React from 'react';
import { CommandLineIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { ModelPicker, stripModelPrefix, modelProviderPrefix } from '../ModelPicker';
import { normalizeThinkingForSupport, readThinkingMemoryMap } from '../../lib/thinkingMemory';
import { AcpAgentIcon } from '../AcpAgentIcon';
import { ThinkingEffortIcon } from './ThinkingEffortIcon';
import type {
  AcpAgentDescriptor,
  AcpSessionConfigOption,
  ThinkingEffort,
  ThinkingSupport,
} from '../../types/api';

const ALL_EFFORTS: readonly ThinkingEffort[] = ['auto', 'off', 'low', 'medium', 'high', 'xhigh'];
const INACTIVE_ACP_VALUES = new Set(['off', 'default', 'false', 'none', 'auto']);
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

function isNonDefaultAcpOption(opt: AcpSessionConfigOption): boolean {
  const v = (opt.currentValue || '').trim().toLowerCase();
  if (!v || INACTIVE_ACP_VALUES.has(v)) return false;
  return opt.options[0]?.value !== opt.currentValue;
}

function acpChoiceDisplayName(opt: AcpSessionConfigOption): string {
  const choice = opt.options.find((c) => c.value === opt.currentValue);
  return choice?.name || opt.currentValue;
}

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

  const currentSupport: ThinkingSupport =
    !isAcpRuntime && currentModel ? (modelThinkingSupport?.[currentModel] ?? 'effort') : 'effort';
  const effectiveThinking = normalizeThinkingForSupport(thinkingEffort, currentSupport);

  const resolvedAcpAgentDisplay = React.useMemo(() => {
    if (!isAcpRuntime || !acpAgentId) return '';
    const matched = acpAgents.find((a) => a.id === acpAgentId);
    return (
      matched?.name ||
      acpAgentName ||
      (acpAgentId === 'claude-code'
        ? 'Claude Code'
        : acpAgentId === 'codex'
          ? 'Codex'
          : acpAgentId === 'antigravity'
            ? 'Antigravity'
            : acpAgentId)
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

  const nativeLeafName = currentModel ? stripModelPrefix(currentModel) : '';

  const nativeTriggerMeta = React.useMemo(() => {
    if (isAcpRuntime || !currentModel || currentSupport === 'none') {
      return null;
    }
    const statusValue =
      currentSupport === 'toggle' && effectiveThinking !== 'auto' && effectiveThinking !== 'off'
        ? t('chatInput.thinkingToggleOn')
        : t(`chatInput.thinkingValues.${effectiveThinking}`);
    const statusLabel = `${t('chatInput.thinkingTitle')}: ${statusValue}`;

    return (
      <>
        <span aria-hidden="true" className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0" />
        <ThinkingEffortIcon
          effort={effectiveThinking}
          support={currentSupport}
          label={statusLabel}
        />
      </>
    );
  }, [currentModel, currentSupport, effectiveThinking, isAcpRuntime, t]);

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

  function modelHint(id: string, showProvider: boolean): string {
    const remembered = id === currentModel ? effectiveThinking : thinkingMemoryMap[id];
    const support = modelThinkingSupport?.[id] ?? 'effort';
    const effort = remembered && normalizeThinkingForSupport(remembered, support);
    const parts: string[] = [];
    const provider = modelProviderPrefix(id);
    if (showProvider && provider) parts.push(provider);
    if (effort && effort !== 'auto' && support !== 'none') {
      const label =
        support === 'toggle' && effort !== 'off'
          ? t('chatInput.thinkingToggleOn')
          : t(`chatInput.thinkingValues.${effort}`);
      parts.push(t('chatInput.thinkingTitle') + ': ' + label);
    }
    return parts.join(' · ');
  }

  const agentOptions = visibleAcpAgents.map((agent) => {
    const selected = isAcpRuntime && agent.id === acpAgentId;
    const unavailable = agent.status === 'not_installed';
    const hint = unavailable
      ? agent.docs_url || agent.install_command?.length
        ? t('chatInput.acpInstallHint')
        : t('chatInput.acpNotInstalled')
      : !selected && isExistingChat && canChooseRuntime
        ? t('chatInput.acpSwitchForkHint')
        : undefined;
    return {
      id: agent.id,
      label: agent.name || agent.id,
      selected,
      hint,
      icon: <AcpAgentIcon id={agent.id} className="w-4 h-4 shrink-0" />,
      disabled: unavailable || (!canChooseRuntime && !selected),
    };
  });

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
                      ? 'bg-neutral-100 text-neutral-900 font-semibold dark:bg-zinc-700 dark:text-white'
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
                    ? 'bg-neutral-100 text-neutral-900 font-semibold dark:bg-zinc-700 dark:text-white'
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
                        ? 'bg-neutral-100 text-neutral-900 font-semibold dark:bg-zinc-700 dark:text-white'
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
                        ? 'bg-neutral-900 text-white font-semibold dark:bg-zinc-200 dark:text-zinc-900'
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
      className="chat-composer-model relative min-w-0 max-w-[260px] shrink"
      data-testid="composer-engine-picker"
      data-thinking-effort={isAcpRuntime ? undefined : effectiveThinking}
      data-thinking-support={isAcpRuntime ? undefined : currentSupport}
    >
      <ModelPicker
        label={triggerTooltip}
        options={models}
        selectedValue={isAcpRuntime ? undefined : currentModel}
        disabledModels={isAcpRuntime && !canChooseRuntime ? new Set(models) : undefined}
        allowCustom={false}
        starredModels={starredModels}
        onToggleStar={onToggleStar}
        onSelect={onSelectModel}
        dropUp={dropUp}
        modelHint={modelHint}
        extraGroup={
          agentOptions.length
            ? {
                label: t('chatInput.engineGroups.acp'),
                icon: <CommandLineIcon className="h-4 w-4" />,
                active: isAcpRuntime,
                keywords: 'acp',
                options: agentOptions,
                onSelect: onSelectAcpAgent,
              }
            : undefined
        }
        footer={isAcpRuntime ? renderAcpConfigDock() : renderNativeThinkingDock()}
        searchAction={
          onRefresh && (
            <button
              type="button"
              disabled={refreshing}
              onClick={() => void onRefresh()}
              title={refreshing ? t('chatInput.refreshingModels') : t('chatInput.refreshModels')}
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
          )
        }
        renderTrigger={(props) => (
          <button
            {...props}
            type="button"
            disabled={triggerDisabled}
            aria-label={triggerTooltip}
            title={triggerTooltip}
            onClick={() => {
              if (!props['aria-expanded']) setThinkingMemoryMap(readThinkingMemoryMap());
              props.onClick();
            }}
            className={`h-9 max-w-full min-w-0 overflow-hidden inline-flex items-center gap-1.5 px-2 py-1.5 text-sm font-bold text-brutal-black dark:text-white transition-colors focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue disabled:opacity-40 disabled:cursor-not-allowed ${
              props['aria-expanded']
                ? 'bg-neutral-100 dark:bg-zinc-700/80'
                : 'bg-transparent hover:bg-neutral-100 dark:hover:bg-zinc-700/60'
            }`}
          >
            {isAcpRuntime && acpAgentId ? (
              <>
                <AcpAgentIcon id={acpAgentId} className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate min-w-0">{acpTriggerModelText}</span>
                {acpTriggerChips.length > 0 && (
                  <>
                    <span
                      aria-hidden="true"
                      className="w-px h-3.5 bg-neutral-300 dark:bg-zinc-600 shrink-0"
                    />
                    <span className="max-w-[100px] min-w-0 text-xs font-bold text-neutral-500 dark:text-neutral-400 shrink truncate">
                      {acpTriggerChips.join(' · ')}
                    </span>
                  </>
                )}
              </>
            ) : (
              <>
                <span className="truncate min-w-0">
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
                props['aria-expanded'] ? 'rotate-180' : ''
              }`}
            >
              <path d="m4.5 15.75 7.5-7.5 7.5 7.5" />
            </svg>
          </button>
        )}
      />
    </div>
  );
};
