import { invoke, isDesktop, listen, type Unlisten } from '../../lib/desktop';
import {
  hasLocalDictation,
  localLanguage,
  languagePacks,
  type DictationPreference,
  type DictationLanguage,
  dictationLanguages,
  dictationFiles,
  type DictationPack,
  preference,
} from '../../lib/voice/localDictation';
import { BrutalDialog } from '../BrutalDialog';
import { BrutalRange } from '../BrutalRange';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import {
  MagnifyingGlassIcon,
  PlayIcon,
  StopIcon,
  TrashIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { BrutalSelect } from '../BrutalSelect';
import { BrutalOnOff } from '../BrutalOnOff';
import { SettingsCard } from './SettingsCard';
import { ModelPicker, stripModelPrefix } from '../ModelPicker';
import {
  realtimeModelVoiceOptions,
  resetRealtimeForModel,
  resetSpeechForModel,
  speechModelOptions,
} from './speechModels';
import { speechQueue } from '../../lib/speechPlayback';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ShortcutRecorder } from './ShortcutRecorder';
import { MAX_WAKE_PHRASES, WakePhraseEditor } from './WakePhraseEditor';
import { getApiBase } from '../../lib/api';
import { SaveSequence } from '../../lib/saveSequence';
import { useI18n } from '../../i18n';
import { useSystemVoices } from '../chat/SpeechPlayer';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { VOICE_SETTINGS_EVENT } from '../../hooks/useWakeWord';

interface PackProgress {
  received: number;
  total: number;
  stage: 'downloading' | 'verifying' | 'unpacking';
}

interface VoiceSettings {
  autoplay: boolean;
  engine: 'system' | 'api';
  voice: string;
  speed: number;
  pitch: number;
  volume: number;
  language: string;
  response_format: string;
  instructions: string;
  realtime_model: string;
  realtime_voice: string;
  realtime_instructions: string;
  realtime_speed: number;
  realtime_language?: string;
  realtime_start_sensitivity?: 'auto' | 'low' | 'high';
  wake_word?: boolean;
  wake_phrases?: string[];
  wake_sensitivity?: number;
  voice_hotkey?: string;
}

// The GET response also includes read-only metadata rejected by the update endpoint.
export function editableVoiceSettings(rawData: Partial<VoiceSettings>): VoiceSettings {
  return {
    autoplay: rawData.autoplay !== false,
    engine: rawData.engine ?? 'system',
    voice: rawData.voice ?? '',
    speed: rawData.speed ?? 1,
    pitch: rawData.pitch ?? 1,
    volume: rawData.volume ?? 1,
    language: rawData.language ?? '',
    response_format: rawData.response_format ?? 'auto',
    instructions: rawData.instructions ?? '',
    realtime_model: rawData.realtime_model ?? '',
    realtime_voice: rawData.realtime_voice ?? '',
    realtime_instructions: rawData.realtime_instructions ?? '',
    realtime_speed: rawData.realtime_speed ?? 1,
    realtime_start_sensitivity: rawData.realtime_start_sensitivity ?? 'auto',
    realtime_language: rawData.realtime_language,
    wake_word: rawData.wake_word,
    wake_phrases: rawData.wake_phrases,
    wake_sensitivity: rawData.wake_sensitivity,
    voice_hotkey: rawData.voice_hotkey,
  };
}

interface WakeStatus {
  packages: boolean;
  model: boolean;
  unknown_words: string[];
}

/**
 * Make the wake word ready to listen: install the plugin's packages, then
 * the model, as far as either is missing. Returns an i18n key and params for
 * what is still wrong, or null when the wake word can listen.
 */
interface WakeProblem {
  key: string;
  params?: Record<string, unknown>;
  words?: string[];
}

const NOT_INSTALLED: WakeStatus = { packages: false, model: false, unknown_words: [] };

async function prepareWakeWord(onInstalling: () => void): Promise<WakeProblem | null> {
  const plugin = `${getApiBase()}/plugins/wake-word`;
  // The plugin's API exists only while the plugin is on; 404 means not installed.
  const read = async (response: Response): Promise<WakeStatus> => {
    if (response.status === 404) return NOT_INSTALLED;
    if (!response.ok) throw new Error();
    return (await response.json()) as WakeStatus;
  };
  let status = await read(await fetch(`${plugin}/api/status`));
  if (!status.packages) {
    onInstalling();
    const installed = await fetch(`${plugin}/install`, { method: 'POST' });
    if (!installed.ok) return { key: 'voice.wake.errors.install_failed' };
    status = await read(await fetch(`${plugin}/api/status`));
  }
  if (!status.model) {
    onInstalling();
    const downloaded = await fetch(`${plugin}/api/model`, { method: 'POST' });
    if (!downloaded.ok) return { key: 'voice.wake.errors.download_failed' };
    status = await read(downloaded);
  }
  if (!status.packages) return { key: 'voice.wake.errors.not_installed' };
  if (status.unknown_words.length)
    return {
      key: 'voice.wake.errors.unknown_words',
      params: { words: status.unknown_words.join(', ') },
      words: status.unknown_words,
    };
  return null;
}

interface RealtimeOption {
  id: string;
  label: string;
  configured: boolean;
  /** true: words stream while you speak; false: only after you finish; null: unmeasured. */
  live_captions?: boolean | null;
}

type PreviewTarget = 'tts' | 'realtime';

interface PreviewState {
  target: PreviewTarget;
  status: 'loading' | 'playing';
}

interface PreviewError {
  target: PreviewTarget;
  message: string;
}

export function VoiceSettingsCard({
  transcriptionModels = [],
  transcriptionSuggestions = [],
  onTranscriptionChange,
  onToggleStar,
  suggestions = [],
  unregisteredModels = [],
  starredModels,
  providerLabels,
  onModelsSaved,
}: {
  transcriptionModels?: string[];
  transcriptionSuggestions?: string[];
  onTranscriptionChange?: (models: string[]) => void;
  onToggleStar?: (model: string) => void;
  suggestions?: string[];
  unregisteredModels?: string[];
  starredModels?: string[];
  providerLabels?: Record<string, string>;
  onModelsSaved?: (models: string[]) => void;
}): React.ReactElement {
  const [models, setModelsState] = useState<string[]>([]);
  const [customVoice, setCustomVoice] = useState(false);
  const [customRealtimeVoice, setCustomRealtimeVoice] = useState(false);
  const [defaultRealtimeModel, setDefaultRealtimeModel] = useState('');
  const modelOptions = speechModelOptions(models[0] || '');
  const { locale, t } = useI18n();
  const voices = useSystemVoices();
  const [settings, setSettings] = useState<VoiceSettings | null>(null);
  const [realtimeOptions, setRealtimeOptions] = useState<RealtimeOption[]>([]);
  const [failed, setFailed] = useState(false);
  const [wakeProblem, setWakeProblem] = useState<WakeProblem | null>(null);
  const [previewState, setPreviewState] = useState<PreviewState | null>(null);
  const [previewError, setPreviewError] = useState<PreviewError | null>(null);
  // Only edits are saved, not what was just loaded.
  const dirty = useRef(false);
  const pending = useRef<{ settings: VoiceSettings; models: string[] } | null>(null);
  // The wake setup last checked, so slider moves do not re-run the install.
  const wakeCheckedFor = useRef<string | null>(null);
  const previewAbort = useRef<AbortController | null>(null);
  const previewAudio = useRef<HTMLAudioElement | null>(null);
  const previewUrl = useRef<string | null>(null);
  const previewToken = useRef(0);

  const effectiveRealtimeModel =
    settings?.realtime_model || defaultRealtimeModel || realtimeOptions[0]?.id || '';
  const realtimeVoiceOptions = realtimeModelVoiceOptions(effectiveRealtimeModel);

  const stopPreview = () => {
    previewToken.current += 1;
    previewAbort.current?.abort();
    previewAbort.current = null;
    if (previewAudio.current) {
      previewAudio.current.pause();
      previewAudio.current.src = '';
      previewAudio.current = null;
    }
    if (previewUrl.current) {
      URL.revokeObjectURL(previewUrl.current);
      previewUrl.current = null;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setPreviewState(null);
  };

  useEffect(() => () => stopPreview(), []);

  useEffect(() => {
    let cancelled = false;
    void fetch(`${getApiBase()}/config/voice`)
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const {
          tts_models = [],
          realtime_options = [],
          default_realtime_model = '',
          ...rawData
        } = (await response.json()) as Partial<VoiceSettings> & {
          tts_models?: string[];
          realtime_options?: RealtimeOption[];
          default_realtime_model?: string;
        };
        const data = editableVoiceSettings(rawData);
        if (!cancelled) {
          const compatible =
            data.engine === 'api'
              ? { ...resetSpeechForModel(data, tts_models[0] || ''), voice: data.voice }
              : data;
          dirty.current =
            compatible.speed !== data.speed ||
            compatible.response_format !== data.response_format ||
            compatible.instructions !== data.instructions;
          setSettings(compatible);
          setModelsState(tts_models);
          setRealtimeOptions(realtime_options);
          setDefaultRealtimeModel(default_realtime_model);
          setCustomVoice(
            !!data.voice && !speechModelOptions(tts_models[0] || '').voices.includes(data.voice)
          );
          const initialEffectiveRealtime =
            data.realtime_model || default_realtime_model || realtime_options[0]?.id || '';
          setCustomRealtimeVoice(
            !!data.realtime_voice &&
              !realtimeModelVoiceOptions(initialEffectiveRealtime).voices.includes(
                data.realtime_voice
              )
          );
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  const update = (patch: Partial<VoiceSettings>) => {
    dirty.current = true;
    setSettings((value) => (value ? { ...value, ...patch } : value));
  };
  const setModels = (next: string[]) => {
    dirty.current = true;
    setModelsState(next);
  };
  const persist = async (next: VoiceSettings, nextModels: string[]) => {
    pending.current = null;
    const ticket = saves.current.begin();
    try {
      const response = await fetch(`${getApiBase()}/config/voice`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...next, tts_models: nextModels }),
      });
      if (!response.ok) throw new Error();
      const saved = (await response.json()) as {
        default_realtime_model?: string;
        realtime_options?: RealtimeOption[];
      };
      saves.current.land(ticket, saved);
      if (saves.current.isNewest(ticket)) {
        if (typeof saved.default_realtime_model === 'string') {
          setDefaultRealtimeModel(saved.default_realtime_model);
        }
        if (Array.isArray(saved.realtime_options)) {
          setRealtimeOptions(saved.realtime_options);
        }
      }
      setFailed(false);
    } catch {
      if (saves.current.isNewest(ticket)) setFailed(true);
      return;
    }
    // A newer save is on its way and will set up and publish its own settings.
    if (!saves.current.isNewest(ticket)) return;
    speechQueue.setAutoplay(next.autoplay !== false);
    onModelsSaved?.(nextModels);
    const wakeSetup = next.wake_word ? JSON.stringify(next.wake_phrases ?? []) : null;
    if (wakeSetup !== wakeCheckedFor.current) {
      wakeCheckedFor.current = wakeSetup;
      setWakeProblem(null);
      if (wakeSetup) {
        const problem = await prepareWakeWord(() => {
          if (wakeCheckedFor.current === wakeSetup)
            setWakeProblem({ key: 'voice.wake.installing' });
        }).catch(() => ({ key: 'voice.wake.errors.install_failed' }));
        if (wakeCheckedFor.current === wakeSetup) setWakeProblem(problem);
      }
    }
    // The chat window listens and registers the shortcut with these. Always
    // the newest saved settings: preparing the wake word can outlast later saves.
    window.dispatchEvent(new CustomEvent(VOICE_SETTINGS_EVENT, { detail: saves.current.latest() }));
  };
  const saves = useRef(new SaveSequence<unknown>());
  const persistRef = useRef(persist);
  persistRef.current = persist;
  useEffect(() => {
    if (!settings || !dirty.current) return;
    pending.current = { settings, models };
    const timer = window.setTimeout(() => void persistRef.current(settings, models), 600);
    return () => window.clearTimeout(timer);
  }, [settings, models]);
  // Leaving the page within the debounce still saves the last edit.
  useEffect(
    () => () => {
      const last = pending.current;
      if (last) void persistRef.current(last.settings, last.models);
    },
    []
  );

  const runPreview = async (target: PreviewTarget) => {
    if (!settings) return;
    if (previewState?.target === target) {
      stopPreview();
      return;
    }
    stopPreview();
    setPreviewError(null);
    const token = previewToken.current;

    if (target === 'tts' && settings.engine === 'system') {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
        setPreviewError({ target, message: t('speech.noSystemVoices') });
        return;
      }
      const utterance = new SpeechSynthesisUtterance(t('speech.previewSample'));
      const matchedVoice = voices.find((v) => v.voiceURI === settings.voice);
      if (matchedVoice) utterance.voice = matchedVoice;
      if (settings.language.trim()) utterance.lang = settings.language.trim();
      utterance.rate = settings.speed;
      utterance.pitch = settings.pitch;
      utterance.volume = settings.volume;
      utterance.onend = () => {
        if (previewToken.current === token) setPreviewState(null);
      };
      utterance.onerror = () => {
        if (previewToken.current === token) {
          setPreviewState(null);
          setPreviewError({ target, message: t('voice.settings.previewFailed') });
        }
      };
      setPreviewState({ target, status: 'playing' });
      window.speechSynthesis.speak(utterance);
      return;
    }

    const controller = new AbortController();
    previewAbort.current = controller;
    setPreviewState({ target, status: 'loading' });

    const body =
      target === 'realtime'
        ? {
            mode: 'realtime',
            locale,
            realtime_model: settings.realtime_model,
            realtime_voice: settings.realtime_voice,
            realtime_instructions: settings.realtime_instructions,
            realtime_speed: settings.realtime_speed,
          }
        : {
            mode: 'tts',
            locale,
            tts_model: models[0] || undefined,
            voice: settings.voice,
            speed: settings.speed,
            response_format: settings.response_format,
            instructions: settings.instructions,
          };

    try {
      const response = await fetch(`${getApiBase()}/config/voice/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      if (!response.ok) {
        let message = t('voice.settings.previewFailed');
        try {
          const data = (await response.json()) as { error?: string };
          if (data.error) message = data.error;
        } catch {
          // Keep fallback error copy when response is not JSON.
        }
        throw new Error(message);
      }
      const blob = await response.blob();
      if (previewToken.current !== token) return;
      const objectUrl = URL.createObjectURL(blob);
      previewUrl.current = objectUrl;
      const audio = new Audio(objectUrl);
      audio.volume = target === 'tts' ? settings.volume : 1;
      previewAudio.current = audio;
      audio.onended = () => {
        if (previewToken.current === token) stopPreview();
      };
      audio.onerror = () => {
        if (previewToken.current === token) {
          stopPreview();
          setPreviewError({ target, message: t('voice.settings.previewFailed') });
        }
      };
      setPreviewState({ target, status: 'playing' });
      await audio.play();
    } catch (error) {
      if (controller.signal.aborted || previewToken.current !== token) return;
      stopPreview();
      const message =
        error instanceof Error && error.message ? error.message : t('voice.settings.previewFailed');
      setPreviewError({ target, message });
    }
  };

  const renderPreviewButton = (target: PreviewTarget, disabled: boolean) => {
    const active = previewState?.target === target;
    const loading = active && previewState?.status === 'loading';
    const label = active
      ? loading
        ? t('voice.settings.previewing')
        : t('voice.settings.stopPreview')
      : t('voice.settings.preview');
    return (
      <BrutalButton
        type="button"
        size="xs"
        surface="flat"
        variant={active ? 'primary' : 'default'}
        disabled={disabled && !active}
        onClick={() => void runPreview(target)}
      >
        {active ? (
          <StopIcon className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <PlayIcon className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        {label}
      </BrutalButton>
    );
  };

  const fieldLabelClass = 'block text-xs font-medium text-neutral-600 dark:text-zinc-400';
  const fieldClass =
    'mt-1.5 block w-full border border-neutral-300 bg-white px-3 py-2 text-sm font-normal text-neutral-900 placeholder:text-neutral-400 dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:placeholder:text-zinc-500 focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400';

  const ttsPreviewDisabled =
    !settings || (settings.engine === 'system' ? !voices.length : !models[0]);
  const realtimePreviewDisabled = !settings || !realtimeOptions.some((option) => option.configured);

  const ttsSliders = settings
    ? ([
        ...(settings.engine === 'system' || modelOptions.speed ? ['speed'] : []),
        ...(settings.engine === 'system' ? ['pitch'] : []),
        'volume',
      ] as ('speed' | 'pitch' | 'volume')[])
    : [];
  const ttsSliderGrid =
    ttsSliders.length === 3 ? 'sm:grid-cols-3' : ttsSliders.length === 2 ? 'sm:grid-cols-2' : '';

  const [section, setSection] = useState<'tts' | 'realtime' | 'dictation'>('tts');
  const [dictationLanguage, setDictationLanguage] = useState<DictationPreference>(localLanguage);
  const [localAvailable, setLocalAvailable] = useState(false);
  const [installed, setInstalled] = useState<string[]>([]);
  const [progress, setProgress] = useState<PackProgress | null>(null);
  const [pendingPack, setPendingPack] = useState('');
  const [packError, setPackError] = useState(false);
  const [pendingLanguage, setPendingLanguage] = useState('');
  const [removePack, setRemovePack] = useState<DictationPack | null>(null);
  const [query, setQuery] = useState('');
  const options = useMemo(
    () => (section === 'dictation' && dictationLanguage ? dictationLanguages(locale, t) : []),
    [locale, t, section, dictationLanguage]
  );
  const matching = options.filter(({ search }) => search.includes(query.trim().toLowerCase()));
  const list = useRef<HTMLDivElement>(null);
  const preferred = locale === 'zh-CN' ? ['zh-Hans', 'zh-Hant', 'yue', 'en'] : ['en'];
  const rank = (code: DictationLanguage, pack: string): number => {
    if (code === dictationLanguage) return 0;
    if (installed.includes(pack)) return 1;
    const index = preferred.indexOf(code);
    return index < 0 ? 2 + preferred.length : 2 + index;
  };
  matching.sort((a, b) => rank(a.code, a.pack) - rank(b.code, b.pack));
  const packName = (pack: DictationPack): string =>
    new Intl.ListFormat(locale).format(
      options.filter((item) => item.pack === pack).map((item) => item.label)
    );
  const selectDictation = (value: DictationPreference): void => {
    setPackError(false);
    localStorage.setItem(preference, value);
    setDictationLanguage(value);
    list.current?.scrollTo(0, 0);
    if (!value && !localAvailable) setSection('tts');
  };
  const updatePacks = async (
    action: 'packs' | 'download' | 'delete',
    pack = '',
    activate?: DictationLanguage
  ): Promise<void> => {
    setPendingLanguage(activate ?? '');
    setPendingPack(pack);
    setPackError(false);
    let unsubscribe: Unlisten | undefined;
    try {
      if (action === 'download') {
        unsubscribe = await listen<PackProgress>('dictation-progress', setProgress);
      }
      const packs = await invoke<string[]>('dictation', { action, pack });
      setInstalled(packs);
      if (
        action === 'delete' &&
        dictationLanguage &&
        dictationLanguage !== 'tinyasr' &&
        languagePacks[dictationLanguage] === pack &&
        localLanguage() === dictationLanguage
      ) {
        selectDictation('tinyasr');
      }
      if (activate && localLanguage() === dictationLanguage) {
        if (!packs.includes(languagePacks[activate])) throw new Error('Missing language pack');
        selectDictation(activate);
      }
    } catch {
      setPackError(true);
    } finally {
      unsubscribe?.();
      setProgress(null);
      setPendingLanguage('');
      setPendingPack('');
    }
  };
  useEffect(() => {
    void hasLocalDictation().then((available) => {
      setLocalAvailable(available);
      if (available) void updatePacks('packs');
    });
  }, []);
  const hasRealtimeSpeed = realtimeVoiceOptions.speed;
  const hasRealtimeSensitivity =
    !effectiveRealtimeModel || effectiveRealtimeModel.startsWith('gemini/');
  const pickerProps = {
    layout: 'expanded' as const,
    providerLabels,
    starredModels,
    onToggleStar,
    unregisteredModels: new Set(unregisteredModels),
  };
  const realtimeAuto = defaultRealtimeModel
    ? t('voice.settings.auto') + ' · ' + stripModelPrefix(defaultRealtimeModel)
    : t('voice.settings.auto');
  const realtimeLabels = Object.fromEntries(
    realtimeOptions.map((option) => [
      option.id,
      option.live_captions === false
        ? option.label + ' · ' + t('voice.settings.captionsAfterSpeech')
        : option.label,
    ])
  );
  const realtimeIds = [
    ...new Set([
      ...realtimeOptions.map((option) => option.id),
      ...(settings?.realtime_model ? [settings.realtime_model] : []),
    ]),
  ];
  const percent =
    progress && progress.total > 0
      ? Math.min(100, Math.floor((progress.received * 100) / progress.total))
      : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <BrutalSegmentedTabs<typeof section>
          ariaLabel={t('speech.title')}
          value={section}
          size="sm"
          className="max-w-full"
          tabClassName="min-w-0 px-3 py-1.5 text-sm font-medium normal-case tracking-normal"
          tabs={[
            { id: 'tts', label: t('speech.controls') },
            { id: 'realtime', label: t('voice.settings.title') },
            { id: 'dictation', label: t('voice.dictation.tab') },
          ]}
          onChange={(next) => {
            if (section === next) return;
            if (previewState) stopPreview();
            setPreviewError(null);
            setSection(next);
          }}
        />
        {settings &&
          section !== 'dictation' &&
          renderPreviewButton(
            section,
            section === 'tts' ? ttsPreviewDisabled : realtimePreviewDisabled
          )}
      </div>
      {section === 'dictation' && (
        <SettingsCard className="space-y-5">
          {(localAvailable || dictationLanguage) && (
            <div>
              <BrutalSegmentedTabs<'configured' | 'local'>
                size="sm"
                ariaLabel={t('voice.dictation.method')}
                value={dictationLanguage ? 'local' : 'configured'}
                tabs={[
                  { id: 'configured', label: t('voice.dictation.server') },
                  { id: 'local', label: t('voice.dictation.local') },
                ]}
                onChange={(value) => {
                  if (pendingPack) return;
                  if (value === 'configured') selectDictation('');
                  else if (localAvailable && !dictationLanguage) selectDictation('tinyasr');
                }}
              />
            </div>
          )}
          {!dictationLanguage && (
            <div className="space-y-1.5">
              <span className={fieldLabelClass}>{t('settings.roles.transcription')}</span>
              <ModelPicker
                {...pickerProps}
                label={
                  transcriptionModels[0]
                    ? stripModelPrefix(transcriptionModels[0])
                    : t('voice.settings.auto')
                }
                title={transcriptionModels[0]}
                selectedValue={transcriptionModels[0] ?? ''}
                autoLabel={t('voice.settings.auto')}
                options={[
                  ...new Set([
                    ...transcriptionSuggestions,
                    ...unregisteredModels,
                    ...transcriptionModels,
                  ]),
                ]}
                onSelect={(model) =>
                  onTranscriptionChange?.(
                    model
                      ? [model, ...transcriptionModels.slice(1).filter((id) => id !== model)]
                      : []
                  )
                }
              />
              {transcriptionModels.length > 1 && (
                <p className="text-xs text-neutral-500 dark:text-zinc-400">
                  {t('speech.savedBackups', { count: transcriptionModels.length - 1 })}
                </p>
              )}
            </div>
          )}
          {dictationLanguage &&
            (localAvailable ? (
              <div className="space-y-4">
                <div className="relative">
                  <MagnifyingGlassIcon
                    aria-hidden="true"
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-500"
                  />
                  <input
                    type="search"
                    className={fieldClass + ' pl-9!'}
                    value={query}
                    aria-label={t('voice.dictation.search')}
                    placeholder={t('voice.dictation.search')}
                    disabled={Boolean(pendingPack)}
                    onChange={(event) => {
                      setQuery(event.target.value);
                      list.current?.scrollTo(0, 0);
                    }}
                  />
                </div>
                {packError && (
                  <p role="alert" className="text-sm text-brutal-red">
                    {t('voice.dictation.packError')}
                  </p>
                )}
                <div
                  ref={list}
                  className="max-h-[min(52vh,28rem)] divide-y divide-neutral-200 overflow-y-auto overscroll-contain border-y border-neutral-200 dark:divide-zinc-800 dark:border-zinc-800"
                >
                  {!matching.length && (
                    <p className="py-4 text-center text-sm text-neutral-500">
                      {t('voice.dictation.empty')}
                    </p>
                  )}
                  {matching.map(({ code, label, pack }) => {
                    const cached = installed.includes(pack);
                    const active = cached && code === dictationLanguage;
                    const busy = pendingLanguage === code;
                    const action = t(cached ? 'voice.dictation.use' : 'voice.dictation.download');
                    return (
                      <div key={code} className="py-2 pr-2 text-sm">
                        <div className="flex min-h-8 items-center gap-3">
                          <span className="min-w-0 flex-1">{label}</span>
                          {cached ? (
                            <BrutalIconButton
                              type="button"
                              label={t('voice.dictation.remove') + ' ' + packName(pack)}
                              disabled={Boolean(pendingPack)}
                              onClick={() => setRemovePack(pack)}
                            >
                              <TrashIcon className="h-4 w-4" aria-hidden="true" />
                            </BrutalIconButton>
                          ) : (
                            <span className="shrink-0 text-xs tabular-nums text-neutral-500 dark:text-zinc-400">
                              {busy && progress
                                ? t('voice.dictation.' + progress.stage)
                                : Math.round(dictationFiles[pack].archiveSize / 1048576) + ' MiB'}
                            </span>
                          )}
                          {active ? (
                            <span className="min-w-16 text-center text-xs font-medium">
                              {t('voice.dictation.inUse')}
                            </span>
                          ) : (
                            <BrutalButton
                              type="button"
                              size="xs"
                              surface="flat"
                              className="min-w-16 shrink-0"
                              aria-label={action + ' ' + label}
                              disabled={Boolean(pendingPack)}
                              onClick={() =>
                                cached
                                  ? selectDictation(code)
                                  : void updatePacks('download', pack, code)
                              }
                            >
                              {busy
                                ? percent === null
                                  ? t('voice.dictation.updating')
                                  : percent + '%'
                                : action}
                            </BrutalButton>
                          )}
                        </div>
                        {busy && progress && (
                          <progress
                            className="mt-1 block h-1 w-full accent-neutral-800 dark:accent-zinc-200"
                            aria-label={label}
                            value={percent ?? undefined}
                            max={100}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
                {removePack && (
                  <BrutalDialog
                    open
                    onClose={() => setRemovePack(null)}
                    message={t('voice.dictation.confirmRemove', { name: packName(removePack) })}
                    actions={[
                      { label: t('common.cancel') },
                      {
                        label: t('voice.dictation.remove'),
                        tone: 'danger',
                        onClick: () => updatePacks('delete', removePack),
                      },
                    ]}
                  />
                )}
                {!installed.length && !packError && (
                  <p className="mt-2 text-xs text-neutral-500 dark:text-zinc-400">
                    {t('voice.dictation.packHint')}
                  </p>
                )}
              </div>
            ) : (
              <p role="alert" className="text-sm text-brutal-red">
                {t('voice.dictation.localError')}
              </p>
            ))}
        </SettingsCard>
      )}
      {section === 'tts' && (
        <SettingsCard>
          {settings && (
            <fieldset className="space-y-4 text-sm">
              {/* Autoplay toggle */}
              <label className="flex items-center justify-between gap-4 border-b border-neutral-200 pb-4 dark:border-zinc-800">
                <span className="font-medium text-neutral-900 dark:text-zinc-100">
                  {t('speech.autoplay')}
                </span>
                <BrutalOnOff
                  checked={settings.autoplay !== false}
                  onChange={(autoplay) => update({ autoplay })}
                />
              </label>

              {/* Engine selector */}
              <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
                <div className="min-w-0">
                  <span className="block font-medium text-neutral-900 dark:text-zinc-100">
                    {t('speech.engine')}
                  </span>
                </div>
                <BrutalSegmentedTabs<'system' | 'api'>
                  ariaLabel={t('speech.engine')}
                  size="sm"
                  className="w-fit shrink-0"
                  value={settings.engine}
                  tabs={[
                    { id: 'system', label: t('speech.system'), title: t('speech.systemHelp') },
                    { id: 'api', label: t('speech.api') },
                  ]}
                  onChange={(engine) => {
                    setCustomVoice(false);
                    update(
                      engine === 'api'
                        ? { ...resetSpeechForModel(settings, models[0] || ''), engine: 'api' }
                        : { engine: 'system', voice: '' }
                    );
                  }}
                />
              </div>

              {/* Engine-specific controls */}
              <div className="grid grid-cols-1 gap-4 border-t border-neutral-200 pt-4 dark:border-zinc-800 sm:grid-cols-2">
                {settings.engine === 'api' && (
                  <div className="space-y-1.5 sm:col-span-2">
                    <span className={fieldLabelClass}>{t('speech.model')}</span>
                    <div className="flex items-center gap-1.5">
                      <div className="min-w-0 flex-1">
                        <ModelPicker
                          label={
                            models[0]
                              ? stripModelPrefix(models[0])
                              : t('settings.roles.chooseModel')
                          }
                          title={models[0]}
                          selectedValue={models[0]}
                          {...pickerProps}
                          options={[...new Set([...suggestions, ...unregisteredModels, ...models])]}
                          onSelect={(model) => {
                            if (model === models[0]) return;
                            setModels([model, ...models.slice(1).filter((id) => id !== model)]);
                            update(resetSpeechForModel(settings, model));
                            setCustomVoice(false);
                          }}
                        />
                      </div>
                      {models.length > 0 && (
                        <BrutalIconButton
                          variant="default"
                          onClick={() => {
                            setModels([]);
                            update({ voice: '' });
                            setCustomVoice(false);
                          }}
                          label={t('settings.roles.clearRole')}
                          className="h-[30px]! w-[30px]! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
                        >
                          <XMarkIcon className="h-4 w-4" aria-hidden="true" />
                        </BrutalIconButton>
                      )}
                    </div>
                    {models.length > 1 && (
                      <p className="text-xs text-neutral-500 dark:text-zinc-400">
                        {t('speech.savedBackups', { count: models.length - 1 })}
                      </p>
                    )}
                  </div>
                )}

                {settings.engine === 'system' ? (
                  <>
                    <label className={fieldLabelClass}>
                      {t('speech.voice')}
                      <BrutalSelect
                        className="mt-1.5"
                        menuSize="compact"
                        value={settings.voice}
                        searchable={voices.length > 10}
                        searchPlaceholder={t('voice.settings.searchVoices')}
                        onChange={(voice) => update({ voice })}
                        options={[
                          { value: '', label: t('speech.defaultVoice') },
                          ...(settings.voice &&
                          !voices.some((voice) => voice.voiceURI === settings.voice)
                            ? [{ value: settings.voice, label: settings.voice }]
                            : []),
                          ...voices.map((voice) => ({
                            value: voice.voiceURI,
                            label: `${voice.name} (${voice.lang})`,
                          })),
                        ]}
                      />
                    </label>
                    <label className={fieldLabelClass}>
                      {t('speech.language')}
                      <input
                        className={fieldClass}
                        value={settings.language}
                        placeholder={locale}
                        maxLength={40}
                        onChange={(e) => update({ language: e.target.value })}
                      />
                    </label>
                    {!voices.length && (
                      <p
                        role="status"
                        className="text-xs text-neutral-500 dark:text-zinc-400 sm:col-span-2"
                      >
                        {t('speech.noSystemVoices')}
                      </p>
                    )}
                  </>
                ) : (
                  <>
                    <label className={fieldLabelClass}>
                      {t('speech.voice')}
                      {modelOptions.voices.length > 0 && (
                        <BrutalSelect
                          className="mt-1.5"
                          menuSize="compact"
                          value={customVoice ? '__custom__' : settings.voice}
                          searchable={modelOptions.voices.length > 10}
                          searchPlaceholder={t('voice.settings.searchVoices')}
                          onChange={(value) => {
                            setCustomVoice(value === '__custom__');
                            update({ voice: value === '__custom__' ? '' : value });
                          }}
                          options={[
                            { value: '', label: t('speech.providerDefault') },
                            ...modelOptions.voices.map((voice) => ({ value: voice, label: voice })),
                            { value: '__custom__', label: t('speech.customVoice') },
                          ]}
                        />
                      )}
                      {(customVoice || !modelOptions.voices.length) && (
                        <input
                          aria-label={t('speech.customVoice')}
                          className={fieldClass}
                          value={settings.voice}
                          maxLength={200}
                          placeholder={t('voice.settings.customVoicePlaceholder')}
                          onChange={(event) => update({ voice: event.target.value })}
                        />
                      )}
                    </label>
                    <label className={fieldLabelClass}>
                      {t('speech.format')}
                      <BrutalSelect
                        className="mt-1.5"
                        value={settings.response_format}
                        onChange={(response_format) => update({ response_format })}
                        options={modelOptions.formats.map((format) => ({
                          value: format,
                          label: format === 'auto' ? t('speech.autoFormat') : format.toUpperCase(),
                        }))}
                      />
                    </label>
                    {modelOptions.instructions && (
                      <label className={`${fieldLabelClass} sm:col-span-2`}>
                        {t('speech.instructions')}
                        <textarea
                          className={fieldClass}
                          value={settings.instructions}
                          rows={2}
                          maxLength={4000}
                          onChange={(e) => update({ instructions: e.target.value })}
                        />
                      </label>
                    )}
                  </>
                )}
              </div>

              {/* Playback sliders */}
              <div
                className={`grid grid-cols-1 gap-x-6 gap-y-4 border-t border-neutral-200 pt-4 dark:border-zinc-800 ${ttsSliderGrid}`}
              >
                {ttsSliders.map((key) => (
                  <BrutalRange
                    key={key}
                    label={t(`speech.${key}`)}
                    value={settings[key]}
                    valueText={
                      key === 'volume'
                        ? `${Math.round(settings[key] * 100)}%`
                        : key === 'speed'
                          ? `${settings[key].toFixed(2)}×`
                          : settings[key].toFixed(2)
                    }
                    min={key === 'speed' ? 0.25 : 0}
                    max={key === 'speed' ? 4 : key === 'pitch' ? 2 : 1}
                    step={0.05}
                    onChange={(value) => update({ [key]: value })}
                  />
                ))}
              </div>

              {previewError?.target === 'tts' && (
                <p role="alert" className="text-xs font-normal text-brutal-red">
                  {previewError.message}
                </p>
              )}
            </fieldset>
          )}
        </SettingsCard>
      )}
      {section === 'realtime' && settings && (
        <SettingsCard>
          <fieldset className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
            <div className="space-y-1.5 min-w-0 sm:col-span-2">
              <span className={fieldLabelClass}>{t('voice.settings.model')}</span>
              <ModelPicker
                {...pickerProps}
                label={
                  settings.realtime_model ? stripModelPrefix(settings.realtime_model) : realtimeAuto
                }
                title={realtimeLabels[settings.realtime_model] ?? settings.realtime_model}
                selectedValue={settings.realtime_model}
                autoLabel={realtimeAuto}
                modelLabels={realtimeLabels}
                allowCustom={false}
                options={realtimeIds}
                disabledModels={
                  new Set(
                    realtimeIds.filter(
                      (id) =>
                        !realtimeOptions.some((option) => option.id === id && option.configured)
                    )
                  )
                }
                onSelect={(realtime_model) => {
                  const nextEffective =
                    realtime_model || defaultRealtimeModel || realtimeOptions[0]?.id || '';
                  const reset = resetRealtimeForModel(
                    settings,
                    effectiveRealtimeModel,
                    nextEffective
                  );
                  update({
                    realtime_model,
                    realtime_voice: reset.realtime_voice,
                    realtime_speed: reset.realtime_speed,
                  });
                  setCustomRealtimeVoice(
                    !!reset.realtime_voice &&
                      !realtimeModelVoiceOptions(nextEffective).voices.includes(
                        reset.realtime_voice
                      )
                  );
                }}
              />{' '}
            </div>
            <label className={fieldLabelClass}>
              {t('voice.settings.voice')}
              {realtimeVoiceOptions.voices.length > 0 && (
                <BrutalSelect
                  className="mt-1.5"
                  menuSize="compact"
                  value={customRealtimeVoice ? '__custom__' : settings.realtime_voice}
                  searchable={realtimeVoiceOptions.voices.length > 10}
                  searchPlaceholder={t('voice.settings.searchVoices')}
                  onChange={(value) => {
                    setCustomRealtimeVoice(value === '__custom__');
                    update({ realtime_voice: value === '__custom__' ? '' : value });
                  }}
                  options={[
                    { value: '', label: t('voice.settings.providerDefault') },
                    ...realtimeVoiceOptions.voices.map((voice) => ({
                      value: voice,
                      label: voice,
                    })),
                    { value: '__custom__', label: t('speech.customVoice') },
                  ]}
                />
              )}
              {(customRealtimeVoice || !realtimeVoiceOptions.voices.length) && (
                <input
                  aria-label={t('speech.customVoice')}
                  className={fieldClass}
                  value={settings.realtime_voice}
                  maxLength={200}
                  placeholder={
                    realtimeVoiceOptions.customVoiceExample
                      ? t('voice.settings.customVoiceExample', {
                          example: realtimeVoiceOptions.customVoiceExample,
                        })
                      : t('voice.settings.customVoicePlaceholder')
                  }
                  onChange={(event) => update({ realtime_voice: event.target.value })}
                />
              )}
            </label>
            {hasRealtimeSpeed && (
              <div
                className={
                  hasRealtimeSensitivity ? 'flex flex-col justify-center' : 'sm:col-span-2'
                }
              >
                <BrutalRange
                  label={t('voice.settings.speed')}
                  value={settings.realtime_speed ?? 1}
                  valueText={`${(settings.realtime_speed ?? 1).toFixed(2)}×`}
                  min={0.25}
                  max={1.5}
                  step={0.05}
                  onChange={(realtime_speed) => update({ realtime_speed })}
                />
              </div>
            )}
            {hasRealtimeSensitivity && (
              <label className={fieldLabelClass + (hasRealtimeSpeed ? '' : ' sm:col-span-2')}>
                {t('voice.settings.sensitivity')}
                <BrutalSelect
                  className="mt-1.5"
                  value={settings.realtime_start_sensitivity ?? 'auto'}
                  onChange={(value) =>
                    update({
                      realtime_start_sensitivity:
                        value as VoiceSettings['realtime_start_sensitivity'],
                    })
                  }
                  options={[
                    { value: 'auto', label: t('voice.settings.sensitivityAuto') },
                    { value: 'low', label: t('voice.settings.sensitivityLow') },
                    { value: 'high', label: t('voice.settings.sensitivityHigh') },
                  ]}
                />
              </label>
            )}
            <label className={`${fieldLabelClass} sm:col-span-2`}>
              {t('voice.settings.instructions')}
              <textarea
                className={fieldClass}
                value={settings.realtime_instructions}
                rows={2}
                maxLength={2000}
                placeholder={t('voice.settings.instructionsPlaceholder')}
                onChange={(event) => update({ realtime_instructions: event.target.value })}
              />
            </label>
            {!realtimeOptions.some((option) => option.configured) && (
              <p className="text-xs text-neutral-500 dark:text-zinc-400 sm:col-span-2">
                {t('voice.settings.noneConfigured')}
              </p>
            )}
            {previewError?.target === 'realtime' && (
              <p role="alert" className="text-xs font-normal text-brutal-red sm:col-span-2">
                {previewError.message}
              </p>
            )}
          </fieldset>
        </SettingsCard>
      )}

      {section === 'realtime' && settings && (
        <SettingsCard>
          <fieldset className="space-y-4 text-sm">
            {/* Wake word toggle */}
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <span className="block font-medium text-neutral-900 dark:text-zinc-100">
                  {t('voice.wake.enabled')}
                </span>
                <p className="mt-0.5 text-xs text-neutral-500 dark:text-zinc-400">
                  {t('voice.wake.enabledHint')}
                </p>
              </div>
              <BrutalOnOff
                checked={!!settings.wake_word}
                onChange={(wake_word) => update({ wake_word })}
                aria-label={t('voice.wake.enabled')}
              />
            </div>

            {settings.wake_word && (
              <div className="grid grid-cols-1 gap-5 border-t border-neutral-200 pt-4 dark:border-zinc-800 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] sm:items-start">
                <div>
                  <div className="flex items-baseline justify-between gap-2">
                    <span id="wake-phrases-label" className={fieldLabelClass}>
                      {t('voice.wake.phrases')}
                    </span>
                    <span className="font-mono text-xs tabular-nums text-neutral-400 dark:text-zinc-500">
                      {(settings.wake_phrases ?? []).filter((p) => p.trim()).length}/
                      {MAX_WAKE_PHRASES}
                    </span>
                  </div>
                  <WakePhraseEditor
                    labelledBy="wake-phrases-label"
                    value={settings.wake_phrases ?? []}
                    onChange={(wake_phrases) => update({ wake_phrases })}
                    invalidWords={wakeProblem?.words}
                  />
                  {wakeProblem ? (
                    <p
                      role="status"
                      className={`mt-1.5 text-xs ${
                        wakeProblem.key === 'voice.wake.installing'
                          ? 'text-neutral-500 dark:text-zinc-400'
                          : 'text-brutal-red'
                      }`}
                    >
                      {t(wakeProblem.key, wakeProblem.params)}
                    </p>
                  ) : (
                    <p className="mt-1.5 text-xs text-neutral-500 dark:text-zinc-400">
                      {t('voice.wake.phrasesHint')}
                    </p>
                  )}
                </div>
                <div>
                  <BrutalRange
                    label={t('voice.wake.sensitivity')}
                    value={settings.wake_sensitivity ?? 0.5}
                    valueText={`${Math.round((settings.wake_sensitivity ?? 0.5) * 100)}%`}
                    min={0}
                    max={1}
                    step={0.05}
                    onChange={(wake_sensitivity) => update({ wake_sensitivity })}
                  />
                </div>
              </div>
            )}

            {isDesktop() && (
              <div className="flex flex-col gap-2 border-t border-neutral-200 pt-4 dark:border-zinc-800 sm:flex-row sm:items-center sm:justify-between">
                <span
                  id="voice-shortcut-label"
                  className="font-medium"
                  title={t('voice.wake.hotkeyHint')}
                >
                  {t('voice.wake.hotkey')}
                </span>
                <ShortcutRecorder
                  labelledBy="voice-shortcut-label"
                  value={settings.voice_hotkey ?? ''}
                  onChange={(voice_hotkey) => update({ voice_hotkey })}
                  className="shrink-0 sm:w-64"
                />
              </div>
            )}
          </fieldset>
        </SettingsCard>
      )}

      {!settings && !failed && section !== 'dictation' && (
        <div role="status" className="h-20 animate-pulse bg-neutral-100 dark:bg-zinc-800" />
      )}
      {failed && (
        <p role="alert" className="text-right text-sm text-red-600 dark:text-red-400">
          {t('speech.failed')}
        </p>
      )}
    </div>
  );
}
