import { ArrowUpIcon, ArrowDownIcon, XMarkIcon } from '@heroicons/react/24/outline';
import React, { useEffect, useRef, useState } from 'react';
import { useI18n } from '../../i18n';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalOnOff } from '../BrutalOnOff';
import {
  isInputSuggestionEnabled,
  onInputSuggestionEnabledChange,
  setInputSuggestionEnabled,
} from '../../lib/inputSuggestion';
import { SettingsHeader } from './SettingsHeader';
import { SettingsPage } from './SettingsCard';
import { isImeComposing } from '../../lib/ime';

interface ModelRolesTabProps {
  inlineVoiceModel?: boolean;
  roleModels: Record<string, string[]>;
  suggestions: Record<string, string[]>;
  unregisteredModels: string[];
  onOpenVoiceSettings?: () => void;
  onChange: (roles: Record<string, string[]>) => void;
  codeMode?: boolean;
  onCodeModeChange?: (enabled: boolean) => void;
}

type FallbackBehavior = 'none' | 'primary' | 'cheap' | 'decision' | 'vision-primary';

const ROLES: { key: string; labelKey: string; descKey: string; fallback: FallbackBehavior }[] = [
  { key: 'primary', labelKey: 'roles.primary', descKey: 'roles.primaryDesc', fallback: 'none' },
  { key: 'cheap', labelKey: 'roles.cheap', descKey: 'roles.cheapDesc', fallback: 'primary' },
  { key: 'decision', labelKey: 'roles.decision', descKey: 'roles.decisionDesc', fallback: 'cheap' },
  { key: 'title', labelKey: 'roles.autoTitle', descKey: 'roles.autoTitleDesc', fallback: 'cheap' },
  {
    key: 'suggestion',
    labelKey: 'roles.suggestion',
    descKey: 'roles.suggestionDesc',
    fallback: 'cheap',
  },
  {
    key: 'memory_extraction',
    labelKey: 'roles.memoryExtraction',
    descKey: 'roles.memoryExtractionDesc',
    fallback: 'cheap',
  },
  { key: 'dream', labelKey: 'roles.dream', descKey: 'roles.dreamDesc', fallback: 'primary' },
  {
    key: 'goal_judge',
    labelKey: 'roles.goalJudge',
    descKey: 'roles.goalJudgeDesc',
    fallback: 'decision',
  },
  {
    key: 'permission_review',
    labelKey: 'roles.permissionReview',
    descKey: 'roles.permissionReviewDesc',
    fallback: 'decision',
  },
  {
    key: 'vision',
    labelKey: 'roles.vision',
    descKey: 'roles.visionDesc',
    fallback: 'vision-primary',
  },
  {
    key: 'embedding',
    labelKey: 'roles.embedding',
    descKey: 'roles.embeddingDesc',
    fallback: 'none',
  },
  {
    key: 'image_generation',
    labelKey: 'roles.imageGeneration',
    descKey: 'roles.imageGenerationDesc',
    fallback: 'none',
  },
  {
    key: 'image_edit',
    labelKey: 'roles.imageEdit',
    descKey: 'roles.imageEditDesc',
    fallback: 'none',
  },
  {
    key: 'video_generation',
    labelKey: 'roles.videoGeneration',
    descKey: 'roles.videoGenerationDesc',
    fallback: 'none',
  },
  { key: 'tts', labelKey: 'roles.tts', descKey: 'roles.ttsDesc', fallback: 'none' },
  {
    key: 'transcription',
    labelKey: 'roles.transcription',
    descKey: 'roles.transcriptionDesc',
    fallback: 'none',
  },
  {
    key: 'decision_model',
    labelKey: 'roles.decisionModel',
    descKey: 'roles.decisionModelDesc',
    fallback: 'none',
  },
];

/** Strip leading `provider/` prefix for compact display while keeping nested namespaces intact. */
export function stripModelPrefix(modelId: string): string {
  const slash = modelId.indexOf('/');
  return slash > 0 && slash < modelId.length - 1 ? modelId.slice(slash + 1) : modelId;
}

function modelProviderPrefix(modelId: string): string | null {
  const slash = modelId.indexOf('/');
  return slash > 0 && slash < modelId.length - 1 ? modelId.slice(0, slash) : null;
}

const ROLE_ROW_GRID_CLASS =
  'group grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-4 py-3 text-left hover:bg-neutral-50 focus-visible:outline-solid focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-neutral-400 dark:hover:bg-zinc-900 dark:focus-visible:outline-zinc-500 sm:grid-cols-[12rem_minmax(0,1fr)_auto]';

// ── Searchable dropdown ──────────────────────────────────────────────────────

interface ModelDropdownProps {
  label: string;
  title?: string;
  options: string[];
  unregisteredModels: Set<string>;
  onSelect: (model: string) => void;
}

export function ModelDropdown({
  label,
  title,
  options,
  unregisteredModels,
  onSelect,
}: ModelDropdownProps) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const ref = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = query.trim()
    ? options.filter((m) => m.toLowerCase().includes(query.toLowerCase()))
    : options;

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    function handle(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
        setQuery('');
      }
    }
    document.addEventListener('mousedown', handle);
    return () => document.removeEventListener('mousedown', handle);
  }, [open]);

  function handleOpen() {
    if (open) {
      setOpen(false);
      setQuery('');
      return;
    }
    setOpen(true);
    setTimeout(() => inputRef.current?.focus(), 0);
  }

  function handleSelect(model: string) {
    onSelect(model);
    setOpen(false);
    setQuery('');
    ref.current?.querySelector('button')?.focus();
  }

  const trimmed = query.trim();
  const isExistingOption = options.includes(trimmed);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={handleOpen}
        aria-expanded={open}
        title={title}
        className="w-full flex items-center justify-between gap-2 px-3 py-1.5 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 dark:text-white font-mono font-bold text-xs hover:border-neutral-400 hover:bg-neutral-50 focus:outline-none focus-visible:outline-none focus-visible:border-neutral-500 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 dark:focus-visible:border-zinc-400 transition-colors"
      >
        <span className="min-w-0 truncate">{label}</span>
        <span className="text-[10px] opacity-60">▼</span>
      </button>

      {open && (
        <div className="mt-2 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800">
          <div className="border-b border-neutral-200 dark:border-zinc-700">
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (isImeComposing(e)) return;
                if (e.key === 'Enter' && trimmed && options.includes(trimmed))
                  handleSelect(trimmed);
                if (e.key === 'Escape') {
                  setOpen(false);
                  setQuery('');
                  ref.current?.querySelector('button')?.focus();
                }
              }}
              aria-label={t('settings.roles.searchPlaceholder')}
              placeholder={t('settings.roles.searchPlaceholder')}
              className="w-full px-3 py-2 font-mono text-xs bg-neutral-50 dark:bg-zinc-700 dark:text-white focus:outline-hidden"
              spellCheck={false}
            />
          </div>

          {/* Option list */}
          <ul className="max-h-48 overflow-y-auto">
            {filtered.length === 0 && !trimmed && (
              <li className="px-3 py-2 text-xs text-neutral-400 dark:text-neutral-500 italic">
                {t('settings.roles.noModelsFound')}
              </li>
            )}
            {filtered.map((m) => {
              const provider = modelProviderPrefix(m);
              return (
                <li key={m}>
                  <button
                    type="button"
                    onClick={() => handleSelect(m)}
                    className="flex w-full items-center justify-between gap-2 border-b border-neutral-100 px-3 py-2 text-left font-mono text-xs hover:bg-neutral-100 dark:border-zinc-700 dark:text-white dark:hover:bg-zinc-700"
                    title={m}
                  >
                    <span className="min-w-0 truncate">{stripModelPrefix(m)}</span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {provider && (
                        <span className="font-sans text-[11px] text-neutral-400 dark:text-zinc-500">
                          {provider}
                        </span>
                      )}
                      {unregisteredModels.has(m) && (
                        <span className="border border-amber-200/80 bg-amber-50/70 px-1.5 py-0.5 font-sans text-[10px] font-medium text-amber-800 dark:border-amber-500/30 dark:bg-amber-950/30 dark:text-amber-300">
                          {t('settings.roles.unverified')}
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              );
            })}
            {trimmed.includes('/') && !isExistingOption && filtered.length === 0 && (
              <li>
                <button
                  type="button"
                  onClick={() => handleSelect(trimmed)}
                  className="w-full text-left px-3 py-2 font-mono text-xs font-bold hover:bg-neutral-100 dark:hover:bg-zinc-700 border-t border-neutral-200 dark:border-zinc-700 truncate dark:text-white"
                  title={trimmed}
                >
                  + {t('settings.roles.addCustom', { id: trimmed })}
                </button>
              </li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}

interface RoleRowProps {
  role: (typeof ROLES)[number];
  selected: string[];
  inherited: string[];
  source: string | null;
  suggestions: string[];
  unregisteredModels: string[];
  onChange: (models: string[]) => void;
  /** Role-specific controls shown at the top of the open row. */
  extra?: React.ReactNode;
  /** Replaces the status line when the role's feature is switched off. */
  offStatus?: string;
}

function RoleRow({
  role,
  selected,
  inherited,
  source,
  suggestions,
  unregisteredModels,
  onChange,
  extra,
  offStatus,
}: RoleRowProps): React.ReactElement {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<string[]>([]);
  const [inherit, setInherit] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const label = t(`settings.${role.labelKey}`);
  const effective = selected.length ? selected : inherited;
  const isInherited = !selected.length && inherited.length > 0;

  function close(): void {
    setEditing(false);
    trigger.current?.focus();
  }

  function move(index: number, offset: number): void {
    const next = [...draft];
    [next[index], next[index + offset]] = [next[index + offset], next[index]];
    setDraft(next);
  }

  return (
    <div className={editing ? 'bg-neutral-50 dark:bg-zinc-900' : ''}>
      <button
        ref={trigger}
        type="button"
        aria-expanded={editing}
        aria-controls={`role-editor-${role.key}`}
        onClick={() => {
          if (editing) close();
          else {
            setDraft([...selected]);
            setInherit(role.fallback !== 'none' && selected.length === 0);
            setEditing(true);
          }
        }}
        className={ROLE_ROW_GRID_CLASS}
      >
        <span className="text-sm font-semibold text-neutral-900 dark:text-white">{label}</span>
        <span className="col-start-1 row-start-2 min-w-0 sm:col-start-2 sm:row-start-1">
          <span
            className={`block truncate font-mono text-xs ${effective.length ? '' : 'font-sans text-neutral-400'} ${offStatus ? 'text-neutral-400 line-through' : ''}`}
            title={effective.join(', ')}
          >
            {effective[0] ? stripModelPrefix(effective[0]) : t('settings.roles.notConfigured')}
            {effective.length > 1 && (
              <span className="ml-2 font-sans text-neutral-500 dark:text-neutral-400">
                +{effective.length - 1}
              </span>
            )}
          </span>
          <span className="mt-1 block text-[11px] text-neutral-500 dark:text-neutral-400">
            {offStatus
              ? offStatus
              : isInherited
                ? t('settings.roles.fromRole', { role: source })
                : selected.length
                  ? t('settings.roles.customStatus')
                  : t('settings.roles.chooseModel')}
          </span>
        </span>
        <span className="col-start-2 row-start-1 row-span-2 flex items-center gap-2 text-xs text-neutral-500 dark:text-neutral-400 sm:col-start-3 sm:row-span-1">
          <span
            className={`h-1.5 w-1.5 rounded-full ${offStatus ? 'bg-neutral-300 dark:bg-zinc-600' : selected.length ? 'bg-emerald-500/80 dark:bg-emerald-400/80' : isInherited ? 'bg-neutral-400 dark:bg-zinc-500' : 'bg-neutral-300 dark:bg-zinc-600'}`}
            aria-hidden="true"
          />
          <span aria-hidden="true">{editing ? '−' : '+'}</span>
        </span>
      </button>
      {editing && (
        <div
          id={`role-editor-${role.key}`}
          className="space-y-3 border-t border-neutral-200 px-4 pb-4 pt-3 dark:border-zinc-700"
        >
          <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
            {t(`settings.${role.descKey}`)}
          </p>
          {extra}
          {role.fallback !== 'none' && (
            <fieldset className="flex flex-wrap gap-4 text-xs font-bold">
              <legend className="sr-only">{t('settings.roles.modelSource')}</legend>
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="radio"
                  name={`source-${role.key}`}
                  checked={inherit}
                  onChange={() => setInherit(true)}
                />
                {t('settings.roles.inheritMode')}
              </label>
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="radio"
                  name={`source-${role.key}`}
                  checked={!inherit}
                  onChange={() => setInherit(false)}
                />
                {t('settings.roles.customMode')}
              </label>
            </fieldset>
          )}
          {inherit ? (
            <p className="wrap-break-word text-xs text-neutral-600 dark:text-neutral-400">
              {inherited.length
                ? t('settings.roles.inheritPreview', {
                    role: source,
                    model: stripModelPrefix(inherited[0]),
                  })
                : t('settings.roles.parentMissing')}
            </p>
          ) : (
            <div className="space-y-3">
              <p className="text-xs font-bold">{t('settings.roles.firstChoice')}</p>
              <ModelDropdown
                label={draft[0] ? stripModelPrefix(draft[0]) : t('settings.roles.chooseModel')}
                title={draft[0]}
                options={[...new Set([...suggestions, ...unregisteredModels])]}
                unregisteredModels={new Set(unregisteredModels)}
                onSelect={(id) => {
                  const model = id.trim();
                  if (model) setDraft([model, ...draft.slice(1).filter((item) => item !== model)]);
                }}
              />
              {draft.length > 0 && role.fallback === 'none' && (
                <BrutalButton type="button" size="xs" surface="flat" onClick={() => setDraft([])}>
                  {t('settings.roles.clearRole')}
                </BrutalButton>
              )}
              {draft.length > 0 && (
                <details className="border-t border-neutral-200 pt-3 dark:border-zinc-700">
                  <summary className="cursor-pointer text-xs font-bold">
                    {t('settings.roles.backupModels', { count: draft.length - 1 })}
                  </summary>
                  <div className="mt-3 space-y-3">
                    <p className="text-[11px] text-neutral-500 dark:text-neutral-400">
                      {t('settings.roles.modelOrder')}
                    </p>
                    <ol className="space-y-2">
                      {draft.slice(1).map((model, offset) => {
                        const index = offset + 1;
                        return (
                          <li
                            key={model}
                            className="flex flex-wrap items-center gap-2 border border-neutral-200 bg-white p-2 dark:border-zinc-700 dark:bg-zinc-800"
                          >
                            <span
                              className="min-w-0 flex-1 break-all font-mono text-xs"
                              title={model}
                            >
                              {stripModelPrefix(model)}
                            </span>
                            <div className="flex gap-1">
                              <BrutalIconButton
                                type="button"
                                variant="default"
                                disabled={index === 1}
                                onClick={() => move(index, -1)}
                                label={`${t('settings.roles.moveUp')}: ${model}`}
                              >
                                <ArrowUpIcon className="h-4 w-4" aria-hidden="true" />
                              </BrutalIconButton>
                              <BrutalIconButton
                                type="button"
                                variant="default"
                                disabled={index === draft.length - 1}
                                onClick={() => move(index, 1)}
                                label={`${t('settings.roles.moveDown')}: ${model}`}
                              >
                                <ArrowDownIcon className="h-4 w-4" aria-hidden="true" />
                              </BrutalIconButton>
                              <BrutalIconButton
                                type="button"
                                variant="default"
                                onClick={() => setDraft(draft.filter((id) => id !== model))}
                                label={`${t('common.remove')}: ${model}`}
                              >
                                <XMarkIcon className="h-4 w-4" aria-hidden="true" />
                              </BrutalIconButton>
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                    <ModelDropdown
                      label={t('settings.roles.addBackup')}
                      options={[...new Set([...suggestions, ...unregisteredModels])].filter(
                        (id) => !draft.includes(id)
                      )}
                      unregisteredModels={new Set(unregisteredModels)}
                      onSelect={(id) => {
                        const model = id.trim();
                        if (model && !draft.includes(model)) setDraft([...draft, model]);
                      }}
                    />
                  </div>
                </details>
              )}
            </div>
          )}
          <div className="flex items-center justify-end gap-2 border-t border-neutral-200 pt-3 dark:border-zinc-700">
            <BrutalButton
              size="sm"
              surface="flat"
              type="button"
              onClick={close}
            >
              {t('common.cancel')}
            </BrutalButton>
            <BrutalButton
              size="sm"
              type="button"
              variant="primary"
              disabled={!inherit && role.fallback !== 'none' && draft.length === 0}
              onClick={() => {
                onChange(inherit ? [] : draft);
                close();
              }}
            >
              {t('settings.roles.applyChanges')}
            </BrutalButton>
          </div>
        </div>
      )}
    </div>
  );
}

export function ModelRolesTab({
  inlineVoiceModel = false,
  roleModels,
  suggestions,
  unregisteredModels,
  onChange,
  onOpenVoiceSettings,
  codeMode = false,
  onCodeModeChange,
}: ModelRolesTabProps): React.ReactElement {
  const { t } = useI18n();
  const [suggestionsEnabled, setSuggestionsEnabled] = useState(isInputSuggestionEnabled);
  useEffect(() => onInputSuggestionEnabledChange(setSuggestionsEnabled), []);

  function resolveParent(fallback: FallbackBehavior): { models: string[]; source: string | null } {
    if (fallback === 'none') return { models: [], source: null };
    if (fallback === 'vision-primary')
      return {
        models: (roleModels.primary || []).filter((model) => suggestions.vision?.includes(model)),
        source: t('settings.roles.primary'),
      };
    const parent = ROLES.find((role) => role.key === fallback)!;
    const models = roleModels[fallback] || [];
    return models.length
      ? { models, source: t(`settings.${parent.labelKey}`) }
      : resolveParent(parent.fallback);
  }

  function renderRole(role: (typeof ROLES)[number]): React.ReactElement {
    if (role.key === 'tts' && !inlineVoiceModel) {
      const ttsModel = roleModels.tts?.[0];
      return (
        <button
          key="tts"
          type="button"
          onClick={onOpenVoiceSettings}
          disabled={!onOpenVoiceSettings}
          className={ROLE_ROW_GRID_CLASS}
        >
          <span className="text-sm font-semibold text-neutral-900 dark:text-white">
            {t('settings.roles.tts')}
          </span>
          <span className="col-start-1 row-start-2 min-w-0 sm:col-start-2 sm:row-start-1">
            <span
              className={`block truncate font-mono text-xs ${ttsModel ? '' : 'font-sans text-neutral-400'}`}
              title={ttsModel}
            >
              {ttsModel ? stripModelPrefix(ttsModel) : t('settings.roles.notConfigured')}
            </span>
          </span>
          <span className="col-start-2 row-start-1 row-span-2 flex items-center justify-end text-xs text-neutral-500 transition-colors group-hover:text-neutral-900 dark:text-neutral-400 dark:group-hover:text-white sm:col-start-3 sm:row-span-1">
            {t('speech.openSettings')}
          </span>
        </button>
      );
    }
    const { models, source } = resolveParent(role.fallback);
    return (
      <RoleRow
        key={role.key}
        role={role}
        selected={roleModels[role.key] || []}
        inherited={models}
        source={source}
        suggestions={suggestions[role.key] || []}
        unregisteredModels={
          role.key === 'image_edit' ? suggestions._image_edit_unknown || [] : unregisteredModels
        }
        onChange={(selected) => onChange({ ...roleModels, [role.key]: selected })}
        offStatus={
          role.key === 'suggestion' && !suggestionsEnabled
            ? t('settings.roles.suggestionOff')
            : undefined
        }
        extra={
          role.key === 'suggestion' && (
            <label className="flex cursor-pointer items-center justify-between gap-3 border border-neutral-200 bg-white px-3 py-2 text-xs font-bold dark:border-zinc-700 dark:bg-zinc-800">
              {t('settings.roles.suggestionToggle')}
              <BrutalOnOff
                size="sm"
                checked={suggestionsEnabled}
                onChange={setInputSuggestionEnabled}
                aria-label={t('settings.roles.suggestionToggle')}
              />
            </label>
          )
        }
      />
    );
  }

  const groups = [
    { key: 'defaultsGroup', roles: ['primary', 'cheap', 'decision'] },
    { key: 'tasksGroup', roles: ['title', 'suggestion', 'memory_extraction', 'dream'] },
    {
      key: 'specialistsGroup',
      roles: [
        'vision',
        'embedding',
        'image_generation',
        'image_edit',
        'video_generation',
        'tts',
        'transcription',
        'decision_model',
      ],
    },
  ];

  return (
    <SettingsPage>
      <SettingsHeader
        title={t('settings.roles.title')}
        subtitle={t('settings.roles.compactIntro')}
      />
      {groups.map((group) => (
        <section key={group.key} aria-labelledby={`roles-${group.key}`}>
          <h3
            id={`roles-${group.key}`}
            className="mb-2 text-xs font-medium text-neutral-500 dark:text-zinc-400"
          >
            {t(`settings.roles.${group.key}`)}
          </h3>
          <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-white">
            {ROLES.filter((role) => group.roles.includes(role.key)).map(renderRole)}
            {group.key === 'defaultsGroup' && (
              <details>
                <summary className="cursor-pointer px-4 py-3 text-xs text-neutral-500 focus-visible:outline-solid focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-neutral-400 dark:text-neutral-400 dark:focus-visible:outline-zinc-500">
                  {t('settings.roles.advancedDecision')}
                  <span className="ml-2">
                    {t('settings.roles.overrideCount', {
                      count: ['goal_judge', 'permission_review'].filter(
                        (key) => roleModels[key]?.length
                      ).length,
                    })}
                  </span>
                </summary>
                <div className="divide-y divide-neutral-200 border-t border-neutral-200 dark:divide-zinc-700 dark:border-zinc-700">
                  {ROLES.filter((role) => role.fallback === 'decision').map(renderRole)}
                </div>
              </details>
            )}
          </div>
        </section>
      ))}
      {onCodeModeChange && (
        <section aria-labelledby="roles-code-mode">
          <h3
            id="roles-code-mode"
            className="mb-2 text-xs font-medium text-neutral-500 dark:text-zinc-400"
          >
            {t('settings.roles.behaviorGroup')}
          </h3>
          <label className="flex cursor-pointer items-center justify-between gap-4 border border-neutral-200 bg-white px-4 py-3 dark:border-zinc-700 dark:bg-zinc-900 dark:text-white">
            <span className="min-w-0">
              <span className="block text-sm font-bold">{t('settings.roles.codeMode')}</span>
              <span className="mt-1 block text-xs text-neutral-500 dark:text-neutral-400">
                {t('settings.roles.codeModeDesc')}
              </span>
            </span>
            <BrutalOnOff
              checked={codeMode}
              onChange={onCodeModeChange}
              aria-label={t('settings.roles.codeMode')}
            />
          </label>
        </section>
      )}
    </SettingsPage>
  );
}
