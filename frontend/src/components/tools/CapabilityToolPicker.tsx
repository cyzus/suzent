import React from 'react';

import { useI18n } from '../../i18n';
import type { ConfigOptions, ToolCapabilityOption } from '../../types/api';

type CapabilityToolPickerProps = {
  backendConfig: ConfigOptions;
  selected: string[];
  activatedByAI?: Set<string>;
  onChange: (tools: string[]) => void;
  onDeactivate?: (tool: string) => void;
  denied?: string[];
  onDeniedChange?: (selected: string[], denied: string[]) => void;
  emptyMessage?: string;
  compact?: boolean;
};

export function getCapabilities(config: ConfigOptions): ToolCapabilityOption[] {
  const available = new Set(Array.isArray(config.tools) ? config.tools : []);
  if (config.toolCapabilities?.length) {
    return config.toolCapabilities
      .map((capability) => ({
        ...capability,
        tools: capability.tools.filter((tool) => available.has(tool.id)),
      }))
      .filter((capability) => capability.tools.length > 0);
  }

  return [];
}

export function toggleToolSelection(
  selected: string[],
  tool: string,
  locked: Set<string> = new Set()
): string[] {
  if (locked.has(tool)) return selected.includes(tool) ? selected : [...selected, tool];
  return selected.includes(tool) ? selected.filter((value) => value !== tool) : [...selected, tool];
}

export function toggleCapabilitySelection(
  selected: string[],
  tools: string[],
  locked: Set<string> = new Set()
): string[] {
  // A capability whose only unlocked tools are already on is "all selected" —
  // the locked ones can never come off, so they must not hold the header in the
  // checked state and block the user from clearing the rest.
  const unlockable = tools.filter((tool) => !locked.has(tool));
  const allSelected = unlockable.length > 0 && unlockable.every((tool) => selected.includes(tool));
  const next = allSelected
    ? selected.filter((tool) => !unlockable.includes(tool))
    : [...new Set([...selected, ...tools])];
  return [...new Set([...next, ...tools.filter((tool) => locked.has(tool))])];
}

/** Flip a tool between denied and searchable; a builtin can never be denied. */
export function toggleToolDenied(
  selected: string[],
  denied: string[],
  tool: string,
  locked: Set<string> = new Set()
): { selected: string[]; denied: string[] } {
  if (locked.has(tool)) return { selected, denied };
  if (denied.includes(tool)) {
    return { selected, denied: denied.filter((value) => value !== tool) };
  }
  return {
    selected: selected.filter((value) => value !== tool),
    denied: [...denied, tool],
  };
}

export function getLockedTools(config: ConfigOptions): Set<string> {
  const fromList = Array.isArray(config.builtinTools) ? config.builtinTools : [];
  const fromCatalog = (config.toolCapabilities ?? []).flatMap((capability) =>
    capability.tools.filter((tool) => tool.builtin).map((tool) => tool.id)
  );
  return new Set([...fromList, ...fromCatalog]);
}

export function resolveCatalogText(
  translate: (key: string) => string,
  key: string,
  fallback: string
): string {
  const value = translate(key);
  return value === key ? fallback : value;
}

export function CapabilityToolPicker({
  backendConfig,
  selected,
  activatedByAI = new Set<string>(),
  onChange,
  onDeactivate,
  denied = [],
  onDeniedChange,
  emptyMessage,
  compact = false,
}: CapabilityToolPickerProps): React.ReactElement {
  const { t } = useI18n();
  const capabilities = getCapabilities(backendConfig);
  const locked = getLockedTools(backendConfig);
  const translated = (key: string, fallback: string): string =>
    resolveCatalogText(t, key, fallback);

  if (capabilities.length === 0) {
    return (
      <div className="px-4 py-8 text-center font-sans text-xs font-medium text-neutral-500 dark:text-zinc-400">
        {emptyMessage ?? t('config.toolsEmpty')}
      </div>
    );
  }

  const deniedSet = new Set(denied.filter((tool) => !locked.has(tool)));

  const toggleTool = (tool: string): void => {
    if (locked.has(tool)) return;
    if (deniedSet.has(tool) && onDeniedChange) {
      onDeniedChange(
        [...selected, tool],
        denied.filter((value) => value !== tool)
      );
      return;
    }
    onChange(toggleToolSelection(selected, tool, locked));
  };

  const toggleCapability = (tools: string[]): void => {
    onChange(toggleCapabilitySelection(selected, tools, locked));
  };

  const toggleDenied = (tool: string): void => {
    if (!onDeniedChange) return;
    const next = toggleToolDenied(selected, denied, tool, locked);
    onDeniedChange(next.selected, next.denied);
  };

  return (
    <div className="flex flex-col divide-y divide-neutral-200 dark:divide-zinc-800">
      {capabilities.map((capability) => {
        // The header never re-enables a denied tool; that takes the tool's own button.
        const toolIds = capability.tools.map((tool) => tool.id).filter((id) => !deniedSet.has(id));
        const allSelected = toolIds.every((tool) => selected.includes(tool));
        const someSelected = toolIds.some((tool) => selected.includes(tool));
        const activeCount = capability.tools.filter(
          (tool) => selected.includes(tool.id) || locked.has(tool.id) || Boolean(tool.builtin)
        ).length;
        const capabilityName = translated(
          `config.toolCatalog.capabilities.${capability.id}.name`,
          capability.label
        );
        const capabilityDescription = translated(
          `config.toolCatalog.capabilities.${capability.id}.description`,
          capability.description
        );
        return (
          <section
            key={capability.id}
            aria-label={t('config.toolCatalog.capabilityAria', { name: capabilityName })}
          >
            <button
              type="button"
              onClick={() => toggleCapability(toolIds)}
              className="flex w-full items-start gap-2.5 border-b border-neutral-200 bg-neutral-50 px-3 py-2 text-left transition-colors hover:bg-neutral-100/80 focus:outline-hidden dark:border-zinc-800 dark:bg-zinc-800/50 dark:hover:bg-zinc-800"
            >
              <span
                className={`mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center border transition-colors ${
                  allSelected
                    ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
                    : someSelected
                      ? 'border-zinc-500 bg-zinc-500 text-white dark:border-zinc-400 dark:bg-zinc-400 dark:text-zinc-900'
                      : 'border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-900'
                }`}
              >
                {allSelected && (
                  <svg
                    className="h-2.5 w-2.5"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={3}
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                  </svg>
                )}
                {someSelected && !allSelected && <span className="h-0.5 w-2 bg-current" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center justify-between gap-2">
                  <span className="truncate font-sans text-xs font-semibold leading-tight text-zinc-900 dark:text-zinc-100">
                    {capabilityName}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
                    {activeCount}/{capability.tools.length}
                  </span>
                </span>
                {capabilityDescription && (
                  <span className="mt-0.5 block font-sans text-[11px] font-normal leading-snug text-neutral-500 dark:text-zinc-400">
                    {capabilityDescription}
                  </span>
                )}
              </span>
            </button>
            <div className={`flex flex-col gap-1.5 ${compact ? 'px-2.5 py-2' : 'p-2.5 pl-4'}`}>
              {capability.tools.map((tool) => {
                const isLocked = locked.has(tool.id) || Boolean(tool.builtin);
                // A builtin reads as on whatever the saved selection says — the
                // server equips it either way, and a cleared checkbox would be a
                // lie about what the agent can do.
                const active = selected.includes(tool.id) || isLocked;
                const isDenied = !isLocked && deniedSet.has(tool.id);
                const aiActive = activatedByAI.has(tool.id) && !active && !isDenied;
                // An empty checkbox means two different things. Most tools stay
                // in the ToolSearch pool and the agent can load them mid-task;
                // a non-deferrable one is the only kind unchecking truly denies.
                const isOff = !active && !aiActive && !isDenied && tool.deferrable === false;
                const toolName = translated(`config.toolCatalog.tools.${tool.id}.name`, tool.name);
                const toolDescription = translated(
                  `config.toolCatalog.tools.${tool.id}.description`,
                  tool.description
                );
                return (
                  <div
                    key={tool.id}
                    className={`flex w-full border text-left transition-colors ${
                      isLocked
                        ? 'border-neutral-200 bg-neutral-300/35 text-zinc-700 dark:border-zinc-800 dark:bg-zinc-800/50 dark:text-zinc-300'
                        : isDenied
                          ? 'border-neutral-200 bg-neutral-50/70 text-neutral-500 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-500'
                          : active || aiActive
                            ? 'border-neutral-300 bg-neutral-50 text-zinc-900 hover:border-neutral-400 dark:border-zinc-700 dark:bg-zinc-800/70 dark:text-zinc-100 dark:hover:border-zinc-500'
                            : 'border-neutral-200 bg-white text-zinc-800 hover:border-neutral-400 hover:bg-neutral-50/60 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800/40'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => toggleTool(tool.id)}
                      disabled={isLocked}
                      title={isLocked ? t('config.toolCatalog.builtinHint') : undefined}
                      className={`flex min-w-0 flex-1 items-start gap-2.5 bg-transparent px-2.5 py-2 text-left focus:outline-hidden ${isLocked ? 'cursor-default' : ''}`}
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center border transition-colors ${
                          isLocked
                            ? 'border-neutral-400 bg-neutral-500 text-white dark:border-zinc-500 dark:bg-zinc-500 dark:text-zinc-950'
                            : active || aiActive
                              ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
                              : 'border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-900'
                        }`}
                      >
                        {active && (
                          <svg
                            className="h-2.5 w-2.5"
                            fill="none"
                            viewBox="0 0 24 24"
                            stroke="currentColor"
                            strokeWidth={3}
                          >
                            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                          </svg>
                        )}
                        {aiActive && (
                          <span className="font-mono text-[8px] font-semibold leading-none">
                            AI
                          </span>
                        )}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`font-sans text-xs leading-tight ${
                              active || aiActive ? 'font-semibold' : 'font-medium'
                            } ${isDenied ? 'line-through' : ''}`}
                          >
                            {toolName}
                          </span>
                          {isLocked && (
                            <span className="inline-flex items-center gap-1 border border-neutral-300 bg-white/80 px-1.5 py-px font-sans text-[10px] font-medium text-neutral-600 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
                              <svg
                                className="h-2.5 w-2.5"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth={2.2}
                                aria-hidden="true"
                              >
                                <rect x="5" y="11" width="14" height="10" rx="1" />
                                <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                              </svg>
                              {t('config.toolCatalog.builtin')}
                            </span>
                          )}
                          {isDenied && (
                            <span
                              title={t('config.toolCatalog.deniedHint')}
                              className="border border-brutal-red/30 bg-brutal-red/6 px-1.5 py-px font-sans text-[10px] font-medium text-brutal-red dark:border-brutal-red/35 dark:bg-brutal-red/12"
                            >
                              {t('config.toolCatalog.denied')}
                            </span>
                          )}
                          {isOff && (
                            <span
                              title={t('config.toolCatalog.offHint')}
                              className="border border-neutral-200 bg-neutral-100 px-1.5 py-px font-sans text-[10px] font-medium text-neutral-500 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-400"
                            >
                              {t('config.toolCatalog.off')}
                            </span>
                          )}
                          {tool.requiresApproval && (
                            <span className="border border-neutral-200 bg-white px-1.5 py-px font-sans text-[10px] font-medium text-neutral-600 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400">
                              {t('config.toolCatalog.approval')}
                            </span>
                          )}
                        </span>
                        {toolDescription && (
                          <span className="mt-0.5 block font-sans text-[11px] font-normal leading-snug text-neutral-500 dark:text-zinc-400">
                            {toolDescription}
                          </span>
                        )}
                        {tool.runtimeName && (
                          <span className="mt-1 block font-mono text-[10px] text-neutral-400 dark:text-zinc-500">
                            {tool.runtimeName}
                          </span>
                        )}
                      </span>
                    </button>
                    {onDeniedChange && !isLocked && (
                      <button
                        type="button"
                        title={t(
                          isDenied ? 'config.toolCatalog.allowHint' : 'config.toolCatalog.denyHint'
                        )}
                        aria-label={t(
                          isDenied ? 'config.toolCatalog.allowTool' : 'config.toolCatalog.denyTool',
                          { name: toolName }
                        )}
                        aria-pressed={isDenied}
                        onClick={() => toggleDenied(tool.id)}
                        className={`flex w-8 shrink-0 items-center justify-center border-l border-neutral-200 transition-colors focus:outline-hidden dark:border-zinc-800 ${
                          isDenied
                            ? 'bg-brutal-red/8 text-brutal-red hover:bg-brutal-red/15 dark:bg-brutal-red/15 dark:hover:bg-brutal-red/25'
                            : 'text-neutral-400 hover:bg-neutral-100 hover:text-zinc-700 dark:text-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-200'
                        }`}
                      >
                        <svg
                          className="h-3.5 w-3.5"
                          fill="none"
                          viewBox="0 0 24 24"
                          stroke="currentColor"
                          strokeWidth={2}
                          aria-hidden="true"
                        >
                          <circle cx="12" cy="12" r="9" />
                          <path strokeLinecap="round" d="M5.6 5.6l12.8 12.8" />
                        </svg>
                      </button>
                    )}
                    {aiActive && onDeactivate && (
                      <button
                        type="button"
                        title={t('config.toolCatalog.deactivate')}
                        aria-label={t('config.toolCatalog.deactivateTool', { name: toolName })}
                        onClick={() => onDeactivate(tool.id)}
                        className="flex w-8 shrink-0 items-center justify-center border-l border-neutral-200 text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-zinc-900 focus:outline-hidden dark:border-zinc-700/80 dark:text-zinc-400 dark:hover:bg-zinc-700/60 dark:hover:text-zinc-100"
                      >
                        <svg
                          className="h-3.5 w-3.5"
                          fill="none"
                          viewBox="0 0 24 24"
                          stroke="currentColor"
                          strokeWidth={2}
                        >
                          <path
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            d="M6 18L18 6M6 6l12 12"
                          />
                        </svg>
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
      <p className="px-3 py-2.5 font-sans text-[11px] font-normal leading-relaxed text-neutral-500 dark:text-zinc-400">
        {t('config.toolCatalog.searchableNote')}
      </p>
    </div>
  );
}
