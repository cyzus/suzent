import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowPathIcon,
  ChevronDownIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  StarIcon,
} from '@heroicons/react/24/outline';
import { StarIcon as StarSolidIcon } from '@heroicons/react/24/solid';

import { useI18n } from '../../i18n';
import {
  ApiField,
  ApiProvider,
  Model,
  ProviderRegion,
  CustomProviderPayload,
  fetchChatGPTStatus,
  logoutChatGPT,
  startChatGPTLogin,
  UserConfig,
} from '../../lib/api';
import type { ChatGPTLoginResponse, ChatGPTStatusResponse } from '../../types/api';
import { BrutalButton } from '../BrutalButton';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { SettingsHeader } from './SettingsHeader';
import { SettingsPage } from './SettingsCard';
import {
  getProviderInitials,
  getProviderVisual,
  normalizeProviderLogoUrl,
} from '../../lib/providerVisuals';
import { isImeComposing } from '../../lib/ime';

// Shared styling for the trailing action buttons attached to credential inputs
// (Change / Save / Cancel). Color denotes hierarchy; everything else stays consistent.
const FIELD_ACTION_BASE =
  'shrink-0 min-w-18 px-3 text-xs font-medium text-center border border-neutral-300 dark:border-zinc-600 whitespace-nowrap transition-colors';
const FIELD_ACTION_OUTLINE =
  'bg-white dark:bg-zinc-900 text-neutral-800 dark:text-white hover:bg-neutral-50 dark:hover:bg-zinc-800';
const FIELD_ACTION_PRIMARY =
  'border-neutral-900 bg-neutral-900 text-white hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 dark:hover:bg-white disabled:opacity-40 disabled:cursor-not-allowed';

const UNIFIED_PROVIDER_LIST_CLASS =
  'border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900 [&>*:not(.hidden)~*:not(.hidden)]:border-t [&>*:not(.hidden)~*:not(.hidden)]:border-neutral-200 dark:[&>*:not(.hidden)~*:not(.hidden)]:border-zinc-800';

type ProviderTab = 'credentials' | 'models';

function modelMetaTags(model: Model, t: ReturnType<typeof useI18n>['t']): string[] {
  const tags: string[] = [];
  if (model.context_length) {
    tags.push(
      t('settings.providers.modelContext', { count: model.context_length.toLocaleString() })
    );
  }
  if (model.supports_vision) tags.push(t('settings.providers.modelVision'));
  if (model.supports_reasoning) tags.push(t('settings.providers.modelReasoning'));
  if (model.supports_function_calling) tags.push(t('settings.providers.modelTools'));
  return tags;
}

interface ModelStarListProps {
  models: Model[];
  selected: string[];
  onChange: (next: string[]) => void;
  emptyMessage: string;
  emptyAction?: React.ReactNode;
  maxHeightClass?: string;
}

function ModelStarList({
  models,
  selected,
  onChange,
  emptyMessage,
  emptyAction,
  maxHeightClass = 'max-h-80',
}: ModelStarListProps): React.ReactElement {
  const { t } = useI18n();

  const toggle = (modelId: string) => {
    const next = selected.includes(modelId)
      ? selected.filter((id) => id !== modelId)
      : [...selected, modelId];
    onChange(next);
  };

  return (
    <div
      className={`border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900 overflow-y-auto scrollbar-thin ${maxHeightClass}`}
    >
      {models.length === 0 ? (
        <div className="px-4 py-8 text-center text-xs text-neutral-500 dark:text-zinc-400">
          <p>{emptyMessage}</p>
          {emptyAction && <div className="mt-2">{emptyAction}</div>}
        </div>
      ) : (
        <div className="divide-y divide-neutral-100 dark:divide-zinc-800/80">
          {models.map((model) => {
            const active = selected.includes(model.id);
            const tags = modelMetaTags(model, t);
            const displayName = model.name || model.id;
            const showId = Boolean(model.name && model.name !== model.id);

            return (
              <button
                key={model.id}
                type="button"
                aria-pressed={active}
                onClick={() => toggle(model.id)}
                className={`group/model flex w-full min-w-0 items-start gap-3 border-l-2 px-3.5 py-2.5 text-left transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-neutral-500 ${
                  active
                    ? 'border-l-neutral-900 bg-neutral-50/90 hover:bg-neutral-100/70 dark:border-l-zinc-200 dark:bg-zinc-800/40 dark:hover:bg-zinc-800/70'
                    : 'border-l-transparent bg-white hover:bg-neutral-50/70 dark:bg-zinc-900 dark:hover:bg-zinc-800/30'
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center transition-colors ${
                    active
                      ? 'text-amber-500 dark:text-amber-400'
                      : 'text-neutral-300 group-hover/model:text-neutral-500 dark:text-zinc-600 dark:group-hover/model:text-zinc-400'
                  }`}
                >
                  {active ? (
                    <StarSolidIcon className="h-4 w-4" />
                  ) : (
                    <StarIcon className="h-4 w-4 stroke-[1.75]" />
                  )}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                    <span
                      className={`truncate text-xs leading-snug ${
                        active
                          ? 'font-semibold text-neutral-900 dark:text-white'
                          : 'font-medium text-neutral-800 dark:text-zinc-200'
                      }`}
                      title={model.id}
                    >
                      {displayName}
                    </span>
                    {showId && (
                      <span className="truncate font-mono text-[11px] text-neutral-400 dark:text-zinc-500">
                        {model.id}
                      </span>
                    )}
                  </span>
                  {(tags.length > 0 || model.description) && (
                    <span className="mt-1 flex flex-wrap items-center gap-1.5">
                      {tags.map((tag) => (
                        <span
                          key={tag}
                          className="border border-neutral-200/80 bg-neutral-50 px-1.5 py-0.5 text-[10px] leading-none text-neutral-500 dark:border-zinc-700/80 dark:bg-zinc-800/70 dark:text-zinc-400"
                        >
                          {tag}
                        </span>
                      ))}
                      {model.description && (
                        <span className="truncate text-[11px] text-neutral-500 dark:text-zinc-400">
                          {model.description}
                        </span>
                      )}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

interface ProvidersTabProps {
  onboarding?: boolean;
  onCredentialDraftChange?: (dirty: boolean) => void;
  providers: ApiProvider[];
  apiKeys: Record<string, string>;
  userConfigs: Record<string, UserConfig>;
  showKey: Record<string, boolean>;
  activeTabs: Record<string, ProviderTab>;
  verifying: Record<string, boolean>;
  verification?: Record<string, { success: boolean; message: string }>;
  onKeyChange: (key: string, val: string) => void;
  onToggleShowKey: (key: string) => void;
  onTabChange: (providerId: string, tab: ProviderTab) => void;
  onConfigChange: (providerId: string, config: UserConfig) => void;
  onAddCustomModel: (providerId: string, modelId: string) => void;
  onVerify: (provider: ApiProvider) => void;
  onAddProvider: (payload: CustomProviderPayload) => Promise<void>;
  onDeleteProvider: (providerId: string) => Promise<void>;
  onChatGPTAuthChanged?: () => Promise<void> | void;
}

// ─── KeyStatusBadge ──────────────────────────────────────────────────────────

function KeyStatusDot({ fields }: { fields: ApiField[] }) {
  const { t } = useI18n();
  const secretFields = fields.filter((f) => f.type === 'secret');
  if (secretFields.length === 0) return null;
  const hasKey = secretFields.some((f) => f.isSet);
  if (!hasKey) return null;

  return (
    <span
      title={t('settings.providers.keySet')}
      aria-label={t('settings.providers.keySet')}
      className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
    />
  );
}

// ─── ProviderIcon ────────────────────────────────────────────────────────────

export function ProviderIcon({ provider }: { provider: ApiProvider }) {
  const [imgFailed, setImgFailed] = useState(false);
  // Built-in SVG icons are white silhouettes rendered in monochrome ink;
  // raster PNG icons (e.g. litellm.png) stay grayscale so internal artwork stays legible.
  const bundledLogo = getProviderVisual(provider.id)?.logoUrl;
  const customLogo = bundledLogo ? undefined : normalizeProviderLogoUrl(provider.logo_url);
  const logoUrl = bundledLogo ?? customLogo;
  const isBundledRaster =
    !!bundledLogo &&
    (provider.id === 'litellm_proxy' ||
      /\.png(?:$|\?)|^data:image\/png/i.test(bundledLogo));
  const initials = getProviderInitials(provider.label);

  if (logoUrl && !imgFailed) {
    return (
      <div className="flex h-6 w-6 shrink-0 items-center justify-center">
        <img
          src={logoUrl}
          alt={provider.label}
          className={`h-5 w-5 object-contain ${
            bundledLogo
              ? isBundledRaster
                ? 'grayscale opacity-80 dark:opacity-90'
                : 'brightness-0 opacity-75 dark:brightness-100 dark:opacity-85'
              : ''
          }`}
          onError={() => setImgFailed(true)}
        />
      </div>
    );
  }

  return (
    <div className="flex h-6 w-6 shrink-0 items-center justify-center bg-neutral-100 text-[10px] font-semibold text-neutral-600 select-none dark:bg-zinc-800 dark:text-zinc-300">
      {initials}
    </div>
  );
}

// ─── RegionPicker ────────────────────────────────────────────────────────────

/** The provider's *_BASE_URL field, which a region choice writes. */
export function baseUrlField(provider: ApiProvider): ApiField | undefined {
  return provider.fields.find((field) => field.key.endsWith('BASE_URL'));
}

/**
 * The region whose endpoint is in use: the saved Base URL's, the first when
 * none is saved, or none when the saved one matches no region (a custom URL).
 */
function activeRegion(provider: ApiProvider, baseUrl: string): ProviderRegion | undefined {
  const regions = provider.regions ?? [];
  const trimmed = baseUrl.trim().replace(/\/+$/, '');
  if (!trimmed) return regions[0];
  return regions.find((region) => region.base_url.replace(/\/+$/, '') === trimmed);
}

export function regionName(region: ProviderRegion, locale: string): string {
  return locale.startsWith('zh') && region.name_zh ? region.name_zh : region.name;
}

interface RegionPickerProps {
  provider: ApiProvider;
  selected?: ProviderRegion;
  custom: boolean;
  onSelect: (region: ProviderRegion) => void;
  onCustom: () => void;
}

function RegionPicker({ provider, selected, custom, onSelect, onCustom }: RegionPickerProps) {
  const { t, locale } = useI18n();
  const regions = provider.regions ?? [];
  const label = provider.region_label === 'plan' ? 'plan' : 'region';
  const chip = (active: boolean) =>
    `border px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider transition-colors ${
      active
        ? 'border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
        : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:hover:border-zinc-500 dark:hover:bg-zinc-800'
    }`;
  return (
    <div className="space-y-1.5">
      <span className="block text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400 tracking-wider">
        {t(`settings.providers.regionPicker.${label}`)}
      </span>
      <div role="radiogroup" className="flex flex-wrap gap-1.5">
        {regions.map((region) => {
          const active = !custom && selected?.id === region.id;
          return (
            <button
              key={region.id}
              type="button"
              role="radio"
              aria-checked={active}
              title={region.base_url}
              onClick={() => onSelect(region)}
              className={chip(active)}
            >
              {regionName(region, locale)}
            </button>
          );
        })}
        <button
          type="button"
          role="radio"
          aria-checked={custom}
          onClick={onCustom}
          className={chip(custom)}
        >
          {t('settings.providers.regionPicker.custom')}
        </button>
      </div>
      {provider.split_accounts && (
        <p className="text-[10px] text-neutral-500 dark:text-neutral-400">
          {t('settings.providers.regionPicker.splitAccounts')}
        </p>
      )}
    </div>
  );
}

// ─── AddProviderForm ─────────────────────────────────────────────────────────

const CUSTOM_PROTOCOLS = ['openai', 'anthropic'] as const;
type CustomProtocol = (typeof CUSTOM_PROTOCOLS)[number];

/** An id the backend accepts, derived from the display name. */
export function slugifyProviderId(label: string): string {
  const slug = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  if (!slug) return '';
  return (/^[a-z]/.test(slug) ? slug : `p_${slug}`).slice(0, 40);
}

/**
 * The provider a custom endpoint becomes: an API key field and a Base URL
 * field of its own, so both stay editable on its card afterwards.
 */
export function buildCustomProvider(form: {
  id: string;
  label: string;
  protocol: CustomProtocol;
  baseUrl: string;
  apiKey: string;
}): { payload: CustomProviderPayload; keyField: string; baseUrlField: string } {
  const prefix = `CUSTOM_${form.id.toUpperCase()}`;
  const keyField = `${prefix}_API_KEY`;
  const baseUrlFieldKey = `${prefix}_BASE_URL`;
  const baseUrl = form.baseUrl.trim().replace(/\/+$/, '');
  return {
    keyField,
    baseUrlField: baseUrlFieldKey,
    payload: {
      id: form.id,
      label: form.label.trim(),
      api_type: form.protocol,
      base_url: baseUrl,
      env_keys: [keyField],
      fields: [
        { key: keyField, label: 'API Key', placeholder: 'sk-...', type: 'secret' },
        { key: baseUrlFieldKey, label: 'Base URL', placeholder: baseUrl, type: 'text' },
      ],
      default_models: [],
      ...(!form.apiKey.trim() && { api_key_optional: true }),
    },
  };
}

interface AddProviderFormProps {
  onSave: (payload: CustomProviderPayload, keys: Record<string, string>) => Promise<void>;
  onCancel: () => void;
}

function AddProviderForm({ onSave, onCancel }: AddProviderFormProps) {
  const { t } = useI18n();
  const [saving, setSaving] = useState(false);
  const [label, setLabel] = useState('');
  const [id, setId] = useState('');
  const [idEdited, setIdEdited] = useState(false);
  const [protocol, setProtocol] = useState<CustomProtocol>('openai');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [showApiKey, setShowApiKey] = useState(false);
  const [error, setError] = useState('');

  const providerId = idEdited ? id : slugifyProviderId(label);
  const inputClass =
    'w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 dark:text-white dark:placeholder-neutral-500';
  const labelClass =
    'block text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400 tracking-wider';

  const handleSave = async () => {
    if (!label.trim()) {
      setError(t('settings.providers.addForm.nameRequired'));
      return;
    }
    if (!/^[a-z][a-z0-9_]{0,39}$/.test(providerId)) {
      setError(t('settings.providers.addForm.idInvalid'));
      return;
    }
    if (!/^https?:\/\/\S+$/.test(baseUrl.trim())) {
      setError(t('settings.providers.addForm.baseUrlInvalid'));
      return;
    }
    setSaving(true);
    setError('');
    const custom = buildCustomProvider({ id: providerId, label, protocol, baseUrl, apiKey });
    try {
      await onSave(custom.payload, {
        [custom.baseUrlField]: custom.payload.base_url ?? '',
        ...(apiKey.trim() && { [custom.keyField]: apiKey.trim() }),
      });
    } catch (e: any) {
      setError(e.message || t('settings.providers.addForm.saveFailed'));
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4 border border-neutral-200 bg-white p-4 dark:border-zinc-700 dark:bg-zinc-900 sm:p-5">
      <div>
        <h3 className="text-base font-semibold tracking-tight text-neutral-900 dark:text-white">
          {t('settings.providers.addForm.title')}
        </h3>
        <p className="text-xs text-neutral-500 dark:text-neutral-400">
          {t('settings.providers.addForm.subtitle')}
        </p>
      </div>

      <div className="space-y-1">
        <label htmlFor="custom-provider-name" className={labelClass}>
          {t('settings.providers.addForm.name')} *
        </label>
        <input
          id="custom-provider-name"
          type="text"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder="My Relay"
          className={inputClass}
        />
        <p className="flex flex-wrap items-center gap-1 text-[10px] text-neutral-500 dark:text-neutral-400">
          <span>{t('settings.providers.addForm.id')}</span>
          <input
            type="text"
            aria-label={t('settings.providers.addForm.id')}
            value={providerId}
            onChange={(e) => {
              setIdEdited(true);
              setId(e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '_'));
            }}
            placeholder="my_relay"
            className="min-w-0 flex-1 border-b border-dashed border-neutral-400 bg-transparent font-mono text-[10px] focus:outline-hidden dark:text-white"
          />
        </p>
      </div>

      <div className="space-y-1.5">
        <span className={labelClass}>{t('settings.providers.addForm.protocol')}</span>
        <div role="radiogroup" className="grid gap-2 sm:grid-cols-2">
          {CUSTOM_PROTOCOLS.map((option) => {
            const active = protocol === option;
            return (
              <button
                key={option}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => setProtocol(option)}
                className={`border p-2.5 text-left transition-colors ${
                  active
                    ? 'border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
                    : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:hover:border-zinc-500 dark:hover:bg-zinc-800'
                }`}
              >
                <span className="block text-xs font-semibold">
                  {t(`settings.providers.addForm.protocols.${option}`)}
                </span>
                <span className="block font-mono text-[10px] opacity-70">
                  {option === 'openai' ? '/chat/completions' : '/messages'}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="space-y-1">
        <label htmlFor="custom-provider-base-url" className={labelClass}>
          {t('settings.providers.addForm.baseUrl')} *
        </label>
        <input
          id="custom-provider-base-url"
          type="url"
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
          placeholder={
            protocol === 'openai' ? 'https://api.example.com/v1' : 'https://api.example.com'
          }
          className={inputClass}
        />
        <p className="text-[10px] text-neutral-500 dark:text-neutral-400">
          {t(`settings.providers.addForm.baseUrlHint.${protocol}`)}
        </p>
      </div>

      <div className="space-y-1">
        <label htmlFor="custom-provider-api-key" className={labelClass}>
          {t('settings.providers.addForm.apiKey')}
        </label>
        <div className="flex">
          <input
            id="custom-provider-api-key"
            type={showApiKey ? 'text' : 'password'}
            autoComplete="off"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="sk-..."
            className={`${inputClass} ${apiKey ? 'border-r-0' : ''}`}
          />
          {apiKey && (
            <button
              type="button"
              onClick={() => setShowApiKey((v) => !v)}
              title={t(`settings.providers.${showApiKey ? 'hideKey' : 'showKey'}`)}
              className="w-9 shrink-0 border border-neutral-300 bg-white font-mono text-xs hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:hover:bg-zinc-800"
            >
              {showApiKey ? '○' : '●'}
            </button>
          )}
        </div>
        <p className="text-[10px] text-neutral-500 dark:text-neutral-400">
          {t('settings.providers.addForm.apiKeyHint')}
        </p>
      </div>

      {error && (
        <p role="alert" className="text-red-600 text-xs font-bold">
          {error}
        </p>
      )}

      <div className="flex gap-3 justify-end pt-2">
        <button
          type="button"
          onClick={onCancel}
          className="px-4 py-2 text-xs font-bold uppercase border border-neutral-300 hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:text-white transition-colors"
        >
          {t('common.cancel')}
        </button>
        <BrutalButton
          variant="dark"
          onClick={handleSave}
          disabled={saving}
          className="text-xs px-4 py-2 font-semibold"
        >
          {saving ? t('common.saving') : t('settings.providers.addForm.save')}
        </BrutalButton>
      </div>
    </div>
  );
}

function ChatGPTProviderCard({
  provider,
  config,
  onConfigChange,
  onAuthChanged,
  onVerify,
  verifying,
  verification,
}: {
  provider: ApiProvider;
  config: UserConfig;
  onConfigChange: (providerId: string, config: UserConfig) => void;
  onAuthChanged?: () => Promise<void> | void;
  onVerify: (provider: ApiProvider) => void;
  verifying: boolean;
  verification?: { success: boolean; message: string };
}): React.ReactElement {
  const { t } = useI18n();
  const [status, setStatus] = useState<ChatGPTStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [pendingLogin, setPendingLogin] = useState<ChatGPTLoginResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    setLoading(true);
    try {
      const result = await fetchChatGPTStatus();
      setStatus(result);
      setError(result?.error ?? null);
      if (result?.connected && config.enabled_models.length === 0) {
        const defaults = provider.default_models.map((m) => m.id);
        if (defaults.length > 0) {
          onConfigChange(provider.id, { ...config, enabled_models: defaults });
        }
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, [provider.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Poll /chatgpt/status until connected, while device code is displayed
  useEffect(() => {
    if (!pendingLogin) return;
    const timer = setInterval(async () => {
      const result = await fetchChatGPTStatus();
      if (result?.connected) {
        setPendingLogin(null);
        setStatus(result);
        if (config.enabled_models.length === 0) {
          const defaults = provider.default_models.map((m) => m.id);
          if (defaults.length > 0)
            onConfigChange(provider.id, { ...config, enabled_models: defaults });
        }
        await onAuthChanged?.();
      }
    }, 3000);
    return () => clearInterval(timer);
  }, [pendingLogin]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSignIn = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await startChatGPTLogin();
      if (result.success) {
        setPendingLogin(result);
      } else {
        setError(result.error ?? 'Failed to start login');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleDisconnect = async () => {
    setLoading(true);
    setError(null);
    setPendingLogin(null);
    try {
      await logoutChatGPT();
      await refresh();
      await onAuthChanged?.();
    } finally {
      setLoading(false);
    }
  };

  const statusKey = status?.status ?? 'not_logged_in';
  const connected = status?.connected === true;
  const allModels =
    provider.models.length > 0 ? [...provider.models] : [...(provider.default_models || [])];

  for (const model of provider.models || []) {
    const index = allModels.findIndex((x) => x.id === model.id);
    if (index === -1) allModels.push(model);
    else allModels[index] = { ...allModels[index], ...model };
  }

  for (const modelId of config.custom_models) {
    if (!allModels.find((x) => x.id === modelId)) {
      allModels.push({ id: modelId, name: modelId });
    }
  }

  for (const modelId of config.enabled_models) {
    if (!allModels.find((x) => x.id === modelId)) {
      allModels.push({ id: modelId, name: modelId });
    }
  }
  const statusLabel = t(`settings.providers.chatgpt.status.${statusKey}` as any);
  const statusActionLabel = connected
    ? t('settings.providers.chatgpt.disconnect')
    : t('settings.providers.chatgpt.signIn');

  return (
    <details className="group bg-white dark:bg-zinc-900 dark:text-white">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-neutral-50 group-open:bg-neutral-50/70 dark:hover:bg-zinc-800/50 dark:group-open:bg-zinc-800/40 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-neutral-500 [&::-webkit-details-marker]:hidden">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <ProviderIcon provider={provider} />
          <div className="flex items-center gap-2 min-w-0">
            <span
              className="text-sm font-semibold leading-tight text-neutral-900 dark:text-white truncate"
              title={provider.label}
            >
              {provider.label}
            </span>
            {connected && (
              <span
                title={statusLabel}
                aria-label={statusLabel}
                className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
              />
            )}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          {config.enabled_models.length > 0 && (
            <span className="text-xs font-medium tabular-nums text-neutral-500 dark:text-zinc-400">
              {t('settings.providers.enabledCount', { count: config.enabled_models.length })}
            </span>
          )}
          <ChevronDownIcon
            aria-hidden="true"
            className="h-4 w-4 shrink-0 text-neutral-400 transition-transform group-open:rotate-180 dark:text-zinc-500"
          />
        </div>
      </summary>

      <div className="flex flex-1 flex-col gap-4 border-t border-neutral-200 bg-neutral-50/40 p-4 dark:border-zinc-800 dark:bg-zinc-950/30">
        <div className="flex flex-wrap items-center justify-between gap-3 border border-neutral-200 bg-white p-3 dark:border-zinc-700 dark:bg-zinc-900">
          <div className="flex min-w-0 items-center gap-2" role="status">
            <span
              className={`h-2 w-2 shrink-0 rounded-full ${
                connected
                  ? 'bg-emerald-500 dark:bg-emerald-400'
                  : 'bg-neutral-300 dark:bg-zinc-600'
              }`}
              aria-hidden="true"
            />
            <span className="text-xs font-medium text-neutral-800 dark:text-zinc-200">
              {loading
                ? t('settings.providers.chatgpt.loadingStatus')
                : pendingLogin
                  ? t('settings.providers.chatgpt.waiting')
                  : statusLabel}
            </span>
          </div>
          <BrutalButton
            type="button"
            variant="default"
            surface="flat"
            size="xs"
            onClick={connected ? handleDisconnect : handleSignIn}
            disabled={loading || !!pendingLogin}
            title={pendingLogin ? statusLabel : statusActionLabel}
          >
            {statusActionLabel}
          </BrutalButton>
        </div>
        {pendingLogin && (
          <div className="space-y-3 p-3 border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900">
            <p className="text-xs font-medium text-neutral-700 dark:text-neutral-300">
              {t('settings.providers.chatgpt.awaitingAuth')}
            </p>
            <a
              href={pendingLogin.verify_url}
              target="_blank"
              rel="noreferrer"
              className="block text-xs font-mono underline underline-offset-2 text-neutral-600 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100 break-all"
            >
              {pendingLogin.verify_url}
            </a>
            <div className="flex flex-col gap-2">
              <span className="inline-flex w-fit max-w-full font-mono text-xl sm:text-2xl font-bold tracking-[0.22em] border border-neutral-300 bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-800 px-3 py-2 dark:text-white select-all whitespace-nowrap overflow-x-auto">
                {pendingLogin.user_code}
              </span>
              <span className="text-[11px] text-neutral-400 animate-pulse">
                {t('settings.providers.chatgpt.waiting')}
              </span>
            </div>
          </div>
        )}

        {error && (
          <div className="border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 px-3 py-2">
            <p className="text-xs font-medium text-red-700 dark:text-red-200">{error}</p>
          </div>
        )}

        {(pendingLogin || loading) && (
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-end gap-2 border-b border-neutral-200 dark:border-zinc-800 pb-3">
            <span className="text-xs text-neutral-500 dark:text-zinc-400 sm:mr-auto">
              {loading
                ? t('settings.providers.chatgpt.loadingStatus')
                : t('settings.providers.chatgpt.subtitle')}
            </span>
            <div className="flex gap-2 sm:justify-end">
              {pendingLogin && (
                <button
                  onClick={() => setPendingLogin(null)}
                  disabled={loading}
                  className="px-3 py-1.5 text-xs font-medium border border-neutral-300 dark:border-zinc-600 text-neutral-600 dark:text-neutral-300 bg-white dark:bg-zinc-900 hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 disabled:opacity-50"
                >
                  Cancel
                </button>
              )}
            </div>
          </div>
        )}

        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0 text-xs text-neutral-500 dark:text-zinc-400">
              <span className="font-semibold text-neutral-800 dark:text-zinc-200">
                {t('settings.providers.modelsTab')}
              </span>
              <span className="text-neutral-300 dark:text-zinc-700">·</span>
              <span className="tabular-nums">
                {t('settings.providers.modelsAvailable', { count: String(allModels.length) })}
              </span>
            </div>
            <BrutalButton
              type="button"
              variant="default"
              surface="flat"
              size="xs"
              onClick={() => onVerify(provider)}
              disabled={verifying || !connected}
              className="shrink-0"
            >
              <ArrowPathIcon
                className={`h-3.5 w-3.5 ${verifying ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              {verifying ? t('settings.providers.fetching') : t('settings.providers.fetch')}
            </BrutalButton>
          </div>
          {verification && (
            <p
              role="status"
              className={`border-l-2 px-3 py-2 text-xs ${verification.success ? 'border-emerald-500' : 'border-brutal-red'}`}
            >
              {verification.message}
            </p>
          )}
          <ModelStarList
            models={allModels}
            selected={config.enabled_models}
            onChange={(newVal) =>
              onConfigChange(provider.id, { ...config, enabled_models: newVal })
            }
            emptyMessage={t('settings.providers.noModelsFound')}
            maxHeightClass="max-h-56"
          />
        </div>
      </div>
    </details>
  );
}

// ─── ProviderCatalog ─────────────────────────────────────────────────────────

const CATALOG_GROUPS = ['global', 'china', 'relay', 'local'] as const;

interface ProviderCatalogProps {
  providers: ApiProvider[];
  showCustom: boolean;
  renderProvider: (provider: ApiProvider) => React.ReactNode;
  customForm: React.ReactNode;
  customOpen: boolean;
  onCustom: () => void;
}

const ProviderCatalog = React.forwardRef<HTMLElement, ProviderCatalogProps>(
  function ProviderCatalog(
    { providers, showCustom, renderProvider, customForm, customOpen, onCustom },
    ref
  ) {
    const { t } = useI18n();
    // The backend already puts China first for Chinese users.
    const order = [...new Set([...providers.map((p) => p.group ?? 'global'), ...CATALOG_GROUPS])];
    const tile =
      'flex min-w-0 cursor-pointer items-center gap-3 border border-neutral-200 bg-white p-2.5 text-left transition-colors hover:border-neutral-400 hover:bg-neutral-50 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-neutral-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-white dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:focus-visible:outline-zinc-300';
    return (
      <section
        ref={ref}
        aria-labelledby="provider-catalog-title"
        className="space-y-5 border-t border-neutral-200 pt-5 dark:border-zinc-800"
      >
        <div>
          <h3
            id="provider-catalog-title"
            className="text-sm font-semibold tracking-tight text-neutral-900 dark:text-white sm:text-base"
          >
            {t('settings.providers.catalog.title')}
          </h3>
        </div>
        {order.map((group) => {
          const members = providers.filter((p) => (p.group ?? 'global') === group);
          if (members.length === 0) return null;
          return (
            <div key={group} className="space-y-2">
              <h4 className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
                {t(`settings.providers.catalog.groups.${group}`)}
              </h4>
              <div className={UNIFIED_PROVIDER_LIST_CLASS}>{members.map(renderProvider)}</div>
            </div>
          );
        })}
        {showCustom && (
          <div className="space-y-2">
            {customOpen ? (
              customForm
            ) : (
              <button type="button" onClick={onCustom} className={`${tile} w-full`}>
                <span className="flex h-8 w-8 shrink-0 items-center justify-center text-neutral-500 dark:text-zinc-400">
                  <PlusIcon className="h-5 w-5" />
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold text-neutral-900 dark:text-white">
                    {t('settings.providers.catalog.customTitle')}
                  </span>
                  <span className="block text-xs text-neutral-500 dark:text-neutral-400">
                    {t('settings.providers.catalog.customHint')}
                  </span>
                </span>
              </button>
            )}
          </div>
        )}
      </section>
    );
  }
);

// ─── ProvidersTab ─────────────────────────────────────────────────────────────

export function ProvidersTab({
  onboarding = false,
  onCredentialDraftChange,
  providers,
  apiKeys,
  userConfigs,
  showKey,
  activeTabs,
  verifying,
  verification = {},
  onKeyChange,
  onToggleShowKey,
  onTabChange,
  onConfigChange,
  onAddCustomModel,
  onVerify,
  onAddProvider,
  onDeleteProvider,
  onChatGPTAuthChanged,
}: ProvidersTabProps): React.ReactElement {
  const { t } = useI18n();
  const providerPanels = useRef<Record<string, HTMLElement | null>>({});
  const [jumpTarget, setJumpTarget] = useState<string | null>(null);
  useEffect(() => {
    if (!jumpTarget) return;
    const panel = providerPanels.current[jumpTarget];
    const details = panel instanceof HTMLDetailsElement ? panel : panel?.querySelector('details');
    if (details) {
      details.open = true;
      details.scrollIntoView({ block: 'nearest' });
      details.querySelector('summary')?.focus();
    }
    setJumpTarget(null);
  }, [jumpTarget]);
  const enabledGroups = providers
    .map((provider) => ({
      provider,
      models: [
        ...new Set((userConfigs[provider.id] || provider.user_config)?.enabled_models || []),
      ],
    }))
    .filter((group) => group.models.length > 0);
  const enabledCount = enabledGroups.reduce((total, group) => total + group.models.length, 0);
  const [query, setQuery] = useState('');
  const [modelQueries, setModelQueries] = useState<Record<string, string>>({});
  const [modelDrafts, setModelDrafts] = useState<Record<string, string>>({});
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [showAddForm, setShowAddForm] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  // Tracks which secret field keys are currently in edit mode (user clicked "Change")
  const [editingFields, setEditingFields] = useState<Set<string>>(new Set());
  // Providers whose Base URL is being typed by hand rather than picked.
  const [customRegion, setCustomRegion] = useState<Set<string>>(new Set());
  useEffect(() => {
    onCredentialDraftChange?.(editingFields.size > 0 || Object.keys(keyDrafts).length > 0);
  }, [editingFields, keyDrafts, onCredentialDraftChange]);

  const startEditing = (fieldKey: string) => {
    setEditingFields((prev) => new Set(prev).add(fieldKey));
    setKeyDrafts((prev) => ({ ...prev, [fieldKey]: '' }));
  };

  const cancelEditing = (field: ApiField) => {
    // Backing out of a custom Base URL goes back to the region picker.
    setCustomRegion((prev) => {
      const owners = providers.filter((p) => p.fields.some((f) => f.key === field.key));
      if (!owners.some((p) => prev.has(p.id))) return prev;
      const next = new Set(prev);
      for (const owner of owners) next.delete(owner.id);
      return next;
    });
    setEditingFields((prev) => {
      const s = new Set(prev);
      s.delete(field.key);
      return s;
    });
    setKeyDrafts((prev) => {
      const next = { ...prev };
      delete next[field.key];
      return next;
    });
  };

  // Only committed drafts enter the parent autosave state.
  const confirmEditing = (field: ApiField) => {
    onKeyChange(field.key, keyDrafts[field.key] ?? '');
    setKeyDrafts((prev) => {
      const next = { ...prev };
      delete next[field.key];
      return next;
    });
    setEditingFields((prev) => {
      const s = new Set(prev);
      s.delete(field.key);
      return s;
    });
  };

  const isConfigured = (provider: ApiProvider) =>
    provider.user_defined ||
    ((userConfigs[provider.id] || provider.user_config)?.enabled_models?.length ?? 0) > 0 ||
    provider.fields.some((field) => field.isSet || !!apiKeys[field.key]);
  const matches = (provider: ApiProvider) =>
    `${provider.label} ${provider.id}`.toLowerCase().includes(query.trim().toLowerCase());
  // Onboarding keeps the flat list; Settings lists only what is in use.
  const listed = onboarding ? providers : providers.filter(isConfigured);
  const catalog = onboarding ? [] : providers.filter((provider) => !isConfigured(provider));
  const showCatalog = !onboarding;

  const handleSaveProvider = async (
    payload: CustomProviderPayload,
    keys: Record<string, string>
  ) => {
    await onAddProvider(payload);
    for (const [key, value] of Object.entries(keys)) onKeyChange(key, value);
    setShowAddForm(false);
    setQuery('');
    setJumpTarget(payload.id);
  };

  const handleDelete = async (providerId: string) => {
    setDeletingId(providerId);
    try {
      await onDeleteProvider(providerId);
    } finally {
      setDeletingId(null);
    }
  };

  const renderProvider = (provider: ApiProvider): React.ReactNode => {
    const visible = matches(provider);
    const activeTab = activeTabs[provider.id] || 'credentials';
    const conf = userConfigs[provider.id] || { enabled_models: [], custom_models: [] };
    const isEnabled = conf.enabled_models.length > 0;
    const regionField = provider.regions?.length ? baseUrlField(provider) : undefined;
    const savedBaseUrl = regionField
      ? (keyDrafts[regionField.key] ?? apiKeys[regionField.key] ?? '')
      : '';
    const region = regionField ? activeRegion(provider, savedBaseUrl) : undefined;
    // A saved URL that is none of the regions' was typed by hand.
    const customBaseUrl =
      !!regionField && (customRegion.has(provider.id) || (!!savedBaseUrl.trim() && !region));
    const keyUrl = (!customBaseUrl && region?.key_url) || provider.key_url;

    if (provider.id === 'chatgpt') {
      return (
        <div
          key={provider.id}
          ref={(element) => {
            providerPanels.current[provider.id] = element;
          }}
          className={visible ? '' : 'hidden'}
        >
          <ChatGPTProviderCard
            provider={provider}
            config={conf}
            onConfigChange={onConfigChange}
            onAuthChanged={onChatGPTAuthChanged}
            onVerify={onVerify}
            verifying={!!verifying[provider.id]}
            verification={verification[provider.id]}
          />
        </div>
      );
    }

    const allModels =
      provider.models.length > 0 ? [...provider.models] : [...(provider.default_models || [])];

    for (const model of provider.models || []) {
      const index = allModels.findIndex((x) => x.id === model.id);
      if (index === -1) allModels.push(model);
      else allModels[index] = { ...allModels[index], ...model };
    }

    for (const modelId of conf.custom_models) {
      if (!allModels.find((x) => x.id === modelId)) {
        allModels.push({ id: modelId, name: modelId });
      }
    }

    for (const modelId of conf.enabled_models) {
      if (!allModels.find((x) => x.id === modelId)) {
        allModels.push({ id: modelId, name: modelId });
      }
    }

    return (
      <details
        ref={(element) => {
          providerPanels.current[provider.id] = element;
        }}
        key={provider.id}
        className={`${visible ? '' : 'hidden'} group bg-white dark:bg-zinc-900 dark:text-white`}
      >
        {/* Provider Header */}
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-neutral-50 group-open:bg-neutral-50/70 dark:hover:bg-zinc-800/50 dark:group-open:bg-zinc-800/40 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-neutral-500 [&::-webkit-details-marker]:hidden">
          <div className="flex flex-1 items-center gap-3 min-w-0">
            <ProviderIcon provider={provider} />
            <div className="flex flex-col min-w-0">
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className="block max-w-full truncate text-sm font-semibold leading-tight text-neutral-900 dark:text-white"
                  title={provider.label}
                >
                  {provider.label}
                </span>
                <KeyStatusDot
                  fields={provider.fields.map((field) => ({
                    ...field,
                    isSet: field.isSet || !!apiKeys[field.key],
                  }))}
                />
              </div>
              {provider.user_defined && !onboarding && (
                <span className="text-[11px] text-neutral-400 dark:text-zinc-500">
                  {t('settings.providers.customProvider')}
                </span>
              )}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-3">
            {isEnabled && (
              <span className="text-xs font-medium tabular-nums text-neutral-500 dark:text-zinc-400">
                {t('settings.providers.enabledCount', { count: conf.enabled_models.length })}
              </span>
            )}
            <ChevronDownIcon
              aria-hidden="true"
              className="h-4 w-4 shrink-0 text-neutral-400 transition-transform group-open:rotate-180 dark:text-zinc-500"
            />
          </div>
        </summary>

        {/* Expanded Workspace */}
        <div className="border-t border-neutral-200 bg-neutral-50/40 dark:border-zinc-800 dark:bg-zinc-950/30">
          <div className="flex flex-1 flex-col gap-4 p-4">
            <BrutalSegmentedTabs<'credentials' | 'models'>
              tabs={[
                {
                  id: 'credentials',
                  label: t('settings.providers.apiKeysTab'),
                },
                {
                  id: 'models',
                  label: t('settings.providers.modelsTab'),
                  trailing: (
                    <span className="font-mono text-[11px] font-normal tabular-nums text-neutral-400 dark:text-zinc-400">
                      {allModels.length}
                    </span>
                  ),
                },
              ]}
              value={activeTab}
              onChange={(next) => onTabChange(provider.id, next)}
              className="w-full"
              tabClassName="flex-1 gap-1.5 px-3 py-1.5 text-xs font-semibold normal-case tracking-normal"
            />
            {activeTab === 'credentials' && (
              <div className="space-y-4">
                {regionField && (
                  <RegionPicker
                    provider={provider}
                    selected={region}
                    custom={customBaseUrl}
                    onSelect={(picked) => {
                      setCustomRegion((prev) => {
                        const next = new Set(prev);
                        next.delete(provider.id);
                        return next;
                      });
                      onKeyChange(regionField.key, picked.base_url);
                    }}
                    onCustom={() => {
                      setCustomRegion((prev) => new Set(prev).add(provider.id));
                      startEditing(regionField.key);
                    }}
                  />
                )}
                {keyUrl && (
                  <a
                    href={keyUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-block text-xs font-medium underline underline-offset-2 text-neutral-600 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100"
                  >
                    {t('settings.providers.getKey', { provider: provider.label })}
                  </a>
                )}
                {provider.fields.map((field) => {
                  // A picked region already says where requests go.
                  if (field.key === regionField?.key && !customBaseUrl) return null;
                  const val = keyDrafts[field.key] ?? apiKeys[field.key] ?? '';
                  const isConfigured =
                    (field.isSet || !!apiKeys[field.key]) &&
                    !editingFields.has(field.key) &&
                    keyDrafts[field.key] === undefined;
                  const isEnvKey = field.source === 'env'; // display-only hint

                  return (
                    <div key={field.key} className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <label className="text-xs font-medium text-neutral-600 dark:text-zinc-400">
                          {field.label}
                        </label>
                        {isConfigured && (
                          <span className="text-[11px] text-neutral-400 dark:text-zinc-500">
                            {t(`settings.providers.${isEnvKey ? 'environmentValue' : 'savedValue'}`)}
                          </span>
                        )}
                      </div>

                      {isConfigured ? (
                        /* Locked/display state */
                        <div className="flex gap-0 min-w-0">
                          <div className="flex-1 min-w-0 flex items-center bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2">
                            <span className="font-mono text-xs text-neutral-500 dark:text-neutral-400 truncate">
                              {field.type === 'secret' ? '••••••••' : val}
                            </span>
                          </div>
                          <button
                            onClick={() => startEditing(field.key)}
                            className={`border-l-0 ${FIELD_ACTION_BASE} ${FIELD_ACTION_OUTLINE}`}
                          >
                            {t('settings.providers.changeKey')}
                          </button>
                        </div>
                      ) : (
                        /* Edit state */
                        (() => {
                          const isEditing = editingFields.has(field.key);
                          const showToggle = field.type === 'secret' && val.length > 0;
                          // Confirm/Cancel pair only when actively editing a previously-set field
                          const showConfirm = keyDrafts[field.key] !== undefined;
                          const showCancel = isEditing || keyDrafts[field.key] !== undefined;
                          const canConfirm = val.trim().length > 0;
                          const hasRight = showToggle || showConfirm || showCancel;
                          return (
                            <div className="flex gap-0">
                              <div className="relative flex-1">
                                <input
                                  type={
                                    field.type === 'secret'
                                      ? showKey[field.key]
                                        ? 'text'
                                        : 'password'
                                      : 'text'
                                  }
                                  aria-label={field.label}
                                  autoComplete="off"
                                  value={val}
                                  onChange={(e) =>
                                    setKeyDrafts((prev) => ({
                                      ...prev,
                                      [field.key]: e.target.value,
                                    }))
                                  }
                                  onKeyDown={(e) => {
                                    if (isImeComposing(e)) return;
                                    if (e.key === 'Enter' && canConfirm) confirmEditing(field);
                                  }}
                                  placeholder={field.placeholder}
                                  autoFocus={isEditing}
                                  className={`w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 transition-colors dark:text-white ${hasRight ? 'border-r-0' : ''}`}
                                />
                              </div>
                              {showToggle && (
                                <button
                                  onClick={() => onToggleShowKey(field.key)}
                                  className={`w-9 flex items-center justify-center bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 hover:bg-neutral-50 dark:hover:bg-zinc-800 font-mono text-xs dark:text-white select-none ${showConfirm || showCancel ? 'border-r-0' : ''}`}
                                  title={
                                    showKey[field.key]
                                      ? t('settings.providers.hideKey')
                                      : t('settings.providers.showKey')
                                  }
                                >
                                  {showKey[field.key] ? '○' : '●'}
                                </button>
                              )}
                              {showConfirm && (
                                <button
                                  onClick={() => confirmEditing(field)}
                                  disabled={!canConfirm}
                                  className={`${FIELD_ACTION_BASE} ${FIELD_ACTION_PRIMARY} ${showCancel ? 'border-r-0' : ''}`}
                                >
                                  {t('common.save')}
                                </button>
                              )}
                              {showCancel && (
                                <button
                                  onClick={() => cancelEditing(field)}
                                  className={`${FIELD_ACTION_BASE} ${FIELD_ACTION_OUTLINE}`}
                                >
                                  {t('common.cancel')}
                                </button>
                              )}
                            </div>
                          );
                        })()
                      )}
                    </div>
                  );
                })}
                {provider.fields.length === 0 && (
                  <p className="text-xs text-neutral-400 italic">
                    {t('settings.providers.noCredentials')}
                  </p>
                )}
              </div>
            )}

            {activeTab === 'credentials' && (
              <div className="space-y-2">
                <BrutalButton
                  size="sm"
                  variant="default"
                  surface="flat"
                  disabled={
                    verifying[provider.id] ||
                    provider.fields.some(
                      (field) => keyDrafts[field.key] !== undefined || editingFields.has(field.key)
                    )
                  }
                  onClick={() => onVerify(provider)}
                >
                  {verifying[provider.id]
                    ? t('settings.providers.fetching')
                    : t('settings.providers.testConnection')}
                </BrutalButton>
                <p className="text-[11px] text-neutral-500 dark:text-neutral-400">
                  {t('settings.providers.connectionHint')}
                </p>
              </div>
            )}
            {verification[provider.id] && (
              <p
                role="status"
                className={`border-l-2 px-3 py-2 text-xs ${verification[provider.id].success ? 'border-emerald-500' : 'border-brutal-red'}`}
              >
                {verification[provider.id].message}
              </p>
            )}
            {provider.fields.some(
              (field) => keyDrafts[field.key] !== undefined || editingFields.has(field.key)
            ) && (
              <p className="text-xs text-amber-700 dark:text-amber-300">
                {t('settings.providers.unsavedCredentials')}
              </p>
            )}
            {activeTab === 'models' && (
              <div className="flex flex-col gap-3">
                {/* Single compact toolbar: Search + Add custom ID + Fetch */}
                <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 min-w-0">
                  <div className="relative flex-1 min-w-0">
                    <MagnifyingGlassIcon
                      aria-hidden="true"
                      className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400 dark:text-zinc-500"
                    />
                    <input
                      type="search"
                      value={modelQueries[provider.id] || ''}
                      onChange={(event) =>
                        setModelQueries((prev) => ({
                          ...prev,
                          [provider.id]: event.target.value,
                        }))
                      }
                      placeholder={t('settings.providers.searchModels')}
                      aria-label={t('settings.providers.searchModels')}
                      className="w-full border border-neutral-300 bg-white py-1.5 pl-8 pr-3 text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder:text-zinc-500 dark:focus:border-zinc-400"
                    />
                  </div>

                  <div className="flex sm:w-52 shrink-0">
                    <input
                      type="text"
                      aria-label={t('settings.providers.addModelIdPlaceholder')}
                      value={modelDrafts[provider.id] || ''}
                      onChange={(event) =>
                        setModelDrafts((prev) => ({
                          ...prev,
                          [provider.id]: event.target.value,
                        }))
                      }
                      placeholder={t('settings.providers.addModelIdPlaceholder')}
                      className="min-w-0 flex-1 border border-r-0 border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder:text-zinc-500 dark:focus:border-zinc-400"
                      onKeyDown={(e) => {
                        if (isImeComposing(e)) return;
                        if (e.key === 'Enter' && e.currentTarget.value.trim()) {
                          onAddCustomModel(provider.id, e.currentTarget.value);
                          setModelDrafts((prev) => ({ ...prev, [provider.id]: '' }));
                        }
                      }}
                    />
                    <button
                      type="button"
                      aria-label={t('settings.providers.addModelIdPlaceholder')}
                      disabled={!modelDrafts[provider.id]?.trim()}
                      onClick={() => {
                        onAddCustomModel(provider.id, modelDrafts[provider.id]);
                        setModelDrafts((prev) => ({ ...prev, [provider.id]: '' }));
                      }}
                      className="inline-flex w-8 shrink-0 items-center justify-center border border-neutral-300 bg-neutral-100 text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-200/70 disabled:cursor-not-allowed disabled:opacity-40 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-700"
                    >
                      <PlusIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>

                  <BrutalButton
                    type="button"
                    variant="default"
                    surface="flat"
                    size="xs"
                    onClick={() => onVerify(provider)}
                    disabled={
                      verifying[provider.id] ||
                      provider.fields.some(
                        (field) =>
                          keyDrafts[field.key] !== undefined || editingFields.has(field.key)
                      )
                    }
                    className="h-[30px] shrink-0 px-3"
                  >
                    <ArrowPathIcon
                      className={`h-3.5 w-3.5 ${verifying[provider.id] ? 'animate-spin' : ''}`}
                      aria-hidden="true"
                    />
                    {verifying[provider.id]
                      ? t('settings.providers.fetching')
                      : t('settings.providers.fetch')}
                  </BrutalButton>
                </div>

                {/* Quiet summary row */}
                <div className="flex items-center justify-between text-[11px] text-neutral-500 dark:text-zinc-400">
                  <span className="inline-flex items-center gap-1.5">
                    <StarSolidIcon
                      aria-hidden="true"
                      className={`h-3 w-3 ${
                        conf.enabled_models.length > 0
                          ? 'text-amber-500 dark:text-amber-400'
                          : 'text-neutral-300 dark:text-zinc-600'
                      }`}
                    />
                    <span className="tabular-nums">
                      {t('settings.providers.enabledCount', {
                        count: conf.enabled_models.length,
                      })}
                    </span>
                  </span>
                  <span className="tabular-nums text-neutral-400 dark:text-zinc-500">
                    {t('settings.providers.modelsAvailable', {
                      count: String(allModels.length),
                    })}
                  </span>
                </div>

                {/* Flat Starred Models List */}
                <ModelStarList
                  models={allModels.filter((m) =>
                    `${m.name} ${m.id}`
                      .toLowerCase()
                      .includes((modelQueries[provider.id] || '').trim().toLowerCase())
                  )}
                  selected={conf.enabled_models}
                  onChange={(newVal) =>
                    onConfigChange(provider.id, { ...conf, enabled_models: newVal })
                  }
                  emptyMessage={t('settings.providers.noModelsFound')}
                  emptyAction={
                    !(modelQueries[provider.id] || '').trim() && (
                      <button
                        type="button"
                        disabled={
                          verifying[provider.id] ||
                          provider.fields.some(
                            (field) =>
                              keyDrafts[field.key] !== undefined || editingFields.has(field.key)
                          )
                        }
                        onClick={() => onVerify(provider)}
                        className="underline hover:text-neutral-900 dark:hover:text-white"
                      >
                        {t('settings.providers.fetchModels')}
                      </button>
                    )
                  }
                />
              </div>
            )}
            {provider.user_defined && !onboarding && (
              <div className="border-t border-neutral-200 pt-3 dark:border-zinc-800">
                <BrutalButton
                  size="xs"
                  variant="danger"
                  surface="flat"
                  disabled={deletingId === provider.id}
                  onClick={() => handleDelete(provider.id)}
                >
                  {t('settings.providers.deleteProvider')}
                </BrutalButton>
              </div>
            )}
          </div>
        </div>
      </details>
    );
  };

  return (
    <SettingsPage>
      {!onboarding && <SettingsHeader title={t('settings.providers.title')} />}

      <details className="group border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900 dark:text-white">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-2.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-50 group-open:bg-neutral-50/70 dark:text-zinc-200 dark:hover:bg-zinc-800/50 dark:group-open:bg-zinc-800/40 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-neutral-500 [&::-webkit-details-marker]:hidden">
          <span className="inline-flex min-w-0 items-center gap-2">
            <StarSolidIcon
              aria-hidden="true"
              className={`h-3.5 w-3.5 shrink-0 ${
                enabledCount > 0
                  ? 'text-amber-500 dark:text-amber-400'
                  : 'text-neutral-300 dark:text-zinc-600'
              }`}
            />
            <span className="truncate tabular-nums">
              {t('settings.providers.enabledSummary', {
                models: enabledCount,
                providers: enabledGroups.length,
              })}
            </span>
          </span>
          <ChevronDownIcon
            aria-hidden="true"
            className="h-4 w-4 shrink-0 text-neutral-400 transition-transform group-open:rotate-180 dark:text-zinc-500"
          />
        </summary>
        <div className="space-y-3 border-t border-neutral-200 bg-neutral-50/40 px-4 py-3.5 dark:border-zinc-800 dark:bg-zinc-950/30">
          <p className="text-[11px] text-neutral-500 dark:text-zinc-400">
            {t('settings.providers.enabledSummaryHint')}
          </p>
          {enabledCount === 0 && (
            <p className="text-xs text-neutral-500 dark:text-zinc-400">
              {t('settings.providers.enabledEmpty')}
            </p>
          )}
          {enabledGroups.length > 0 && (
            <div className="divide-y divide-neutral-200/70 dark:divide-zinc-800">
              {enabledGroups.map(({ provider, models }) => (
                <div
                  key={provider.id}
                  className="flex flex-col gap-1.5 py-2.5 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:gap-4"
                >
                  <h3 className="shrink-0 truncate text-xs font-medium text-neutral-600 dark:text-zinc-400 sm:w-36 sm:pt-0.5">
                    {provider.label}
                  </h3>
                  <div className="flex min-w-0 flex-1 flex-wrap gap-1.5">
                    {models.map((id) => {
                      const model = [...provider.models, ...provider.default_models].find(
                        (item) => item.id === id
                      );
                      return (
                        <button
                          key={id}
                          type="button"
                          title={id}
                          onClick={() => {
                            setQuery('');
                            setModelQueries((prev) => ({ ...prev, [provider.id]: '' }));
                            onTabChange(provider.id, 'models');
                            setJumpTarget(provider.id);
                          }}
                          className="group/chip inline-flex max-w-full items-center gap-1 border border-neutral-200 bg-white px-2 py-0.5 text-left text-xs font-medium text-neutral-800 transition-colors hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
                        >
                          <span className="break-all">{model?.name || id}</span>
                          <span
                            aria-hidden="true"
                            className="text-[10px] text-neutral-400 transition-colors group-hover/chip:text-neutral-700 dark:text-zinc-500 dark:group-hover/chip:text-zinc-200"
                          >
                            ↗
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </details>

      <div className="relative">
        <MagnifyingGlassIcon
          aria-hidden="true"
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400 dark:text-zinc-500"
        />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          aria-label={t('settings.providers.searchProviders')}
          placeholder={t('settings.providers.searchProviders')}
          className="w-full border border-neutral-300 focus:outline-hidden focus:border-neutral-500 bg-white py-2 pl-9 pr-3 text-sm dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-zinc-400 dark:focus:border-zinc-400"
        />
      </div>
      {!providers.some(matches) && (
        <p className="text-sm dark:text-white">{t('settings.providers.noMatchingProviders')}</p>
      )}
      {listed.length > 0 && (
        <div className={listed.some(matches) ? UNIFIED_PROVIDER_LIST_CLASS : 'hidden'}>
          {listed.map(renderProvider)}
        </div>
      )}
      {showCatalog && (
        <ProviderCatalog
          providers={catalog.filter(matches)}
          showCustom={!query.trim() || 'custom'.includes(query.trim().toLowerCase())}
          renderProvider={renderProvider}
          customOpen={showAddForm}
          customForm={
            <AddProviderForm onSave={handleSaveProvider} onCancel={() => setShowAddForm(false)} />
          }
          onCustom={() => {
            setShowAddForm(true);
          }}
        />
      )}
      {onboarding && showAddForm && (
        <AddProviderForm onSave={handleSaveProvider} onCancel={() => setShowAddForm(false)} />
      )}
      {onboarding && (
        <BrutalButton surface="flat" size="sm" onClick={() => setShowAddForm((v) => !v)}>
          {t(showAddForm ? 'common.cancel' : 'onboarding.otherProvider')}
        </BrutalButton>
      )}
    </SettingsPage>
  );
}
