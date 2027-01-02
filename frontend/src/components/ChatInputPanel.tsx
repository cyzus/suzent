import { showImageMenu } from './ImageContextMenu';
import { resourcePaths } from '../lib/resourceAPI.generated';
import React from 'react';
import { BrutalSelect } from './BrutalSelect';
import { BrutalDialog } from './BrutalDialog';
import {
  ConfigOptions,
  ChatConfig,
  normalizePermissionMode,
  normalizeThinkingEffort,
  type PermissionMode,
  type ThinkingEffort,
  type ThinkingSupport,
} from '../types/api';
import { FileIcon } from './FileIcon';
import {
  MicrophoneIcon,
  ArrowUpIcon,
  ArrowUturnRightIcon,
  StopIcon,
  XMarkIcon,
  FolderIcon,
  ChatBubbleLeftRightIcon,
  HandRaisedIcon,
  ShieldCheckIcon,
  LockOpenIcon,
  ClipboardDocumentListIcon,
} from '@heroicons/react/24/outline';
import { ComposerAddMenu } from './chat/ComposerAddMenu';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import {
  COMPOSER_INSERT_EVENT,
  type ComposerInsert,
  cleanQuote,
  formatQuote,
  ownsComposerInsert,
} from '../lib/composerInsert';
import { useI18n } from '../i18n';
import { useKnownCommands, usePreloadCommands, useSlashCommands } from '../hooks/useSlashCommands';
import { leadingCommand } from '../lib/leadingCommand';
import {
  getApiBase,
  type RefreshProviderModelsResponse,
  resolveHostFilePath,
  setAcpSessionConfigOption,
  setChatPermissionMode,
  setDefaultPermissionMode,
  shownComputer,
  toggleStarredModel,
} from '../lib/api';
import {
  autoRefreshProviderModels,
  forceRefreshProviderModels,
  syncCachedStarredModels,
} from '../lib/providerModelsRefresh';
import { buildMountedVolumes } from '../lib/volumeMounts';
import { MentionTextArea, type MentionTextAreaHandle } from './chat/MentionTextArea';
import { ghostRemainder } from '../lib/inputSuggestion';
import { useAcpAgents } from '../hooks/useAcpAgents';
import { rememberThinkingForModel, resolveThinkingOnModelSwitch } from '../lib/thinkingMemory';
import { detectDesktopPlatform } from '../lib/titleBarPlatform';
import { acceleratorKeycaps } from '../lib/accelerator';
import {
  MENTION_CATEGORIES,
  groupMentionSuggestions,
  type MentionCategory,
} from '../lib/mentionGroups';
import { useComposerEditorMaxHeight } from '../lib/composerHeight';
import type { VoiceSession } from '../hooks/useVoiceSession';
import { VoiceBar } from './chat/VoiceBar';
import { DictationButtonMeter } from './chat/DictationButtonMeter';
import { VoiceModeIcon } from './VoiceModeIcon';
import { useDictation } from '../hooks/useDictation';
import { isImeComposing } from '../lib/ime';
import { StreamingPeekButton } from './chat/StreamingPeekButton';
import { ComposerEnginePicker } from './chat/ComposerEnginePicker';
import { QuoteCard } from './chat/QuoteCard';

export type ComposerFocusHandle = Pick<MentionTextAreaHandle, 'focus'>;

interface ChatInputPanelProps {
  input: string;
  setInput: React.Dispatch<React.SetStateAction<string>>;
  selectedFiles: File[];
  handleFileSelect: (e: React.ChangeEvent<HTMLInputElement>) => void;
  removeFile: (index: number) => void;
  uploadProgress?: number;
  isUploading?: boolean;
  fileError?: string | null;
  send: () => void;
  /** Cmd/Ctrl+Enter: hold the message until the running turn ends. */
  queue?: () => void;
  config: ChatConfig;
  setConfig: React.Dispatch<React.SetStateAction<ChatConfig>>;
  backendConfig: ConfigOptions | null;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  textareaRef: React.RefObject<HTMLTextAreaElement | null>;
  /** Lets the owner focus the message editor. */
  focusRef?: React.Ref<ComposerFocusHandle>;
  configReady: boolean;
  streamingForCurrentChat: boolean;
  stopStreaming?: () => void; // Optional because only used in footer sometimes
  stopInFlight?: boolean;
  modelSelectDropUp?: boolean;
  modelValue?: string;
  onModelChange?: (model: string, nextThinking?: ThinkingEffort) => void;
  /** Called when switching to or from an external ACP agent on an existing chat, requiring a branch. */
  onRequestForkToEngine?: (selection: {
    targetRuntime: 'native' | 'acp';
    targetModel?: string;
    targetAcpAgentId?: string;
    targetAcpAgentName?: string;
    targetLabel: string;
  }) => void;
  onPaste?: (files: File[]) => void;
  onImageClick?: (src: string) => void;
  currentChatId?: string | null;
  onFileMentionSelected?: (mention: FileMentionSelection) => void;
  /** Predicted next message, shown as ghost text the user can accept. */
  inputSuggestion?: string | null;
  /** Realtime voice session, owned by ChatWindow so it outlives view swaps. */
  voice: VoiceSession;
  showScrollToBottom?: boolean;
  scrollContainerRef?: React.RefObject<HTMLDivElement | null>;
  onScrollToBottom?: () => void;
}

export interface FileMentionSelection {
  name: string;
  path: string;
  type?: 'file' | 'directory';
}

interface FileMentionSuggestion extends Omit<FileMentionSelection, 'type'> {
  type?: 'file' | 'directory' | 'chat';
  root: string;
  size: number;
  mime_type: string;
}

const CJK_END = /[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]$/;
const CJK_START = /^[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]/;

function dictationSuffix(before: string, text: string): string {
  const joined = !before || /\s$/.test(before) || CJK_END.test(before) || CJK_START.test(text);
  return joined ? text : ` ${text}`;
}

const INPUT_TEXT_METRIC_CLASS = 'text-lg leading-7 tracking-normal font-sans font-medium tab-4';
const PERMISSION_MODES: PermissionMode[] = ['default', 'auto', 'full_access'];

/** Shared look for inline muted mode/permission selects inside the toolbar. */
const TOOLBAR_MODE_SELECT_BUTTON_CLASS =
  'h-9! w-auto! max-w-full! min-w-0 gap-1.5! px-2! py-0! font-sans! text-xs! font-semibold! normal-case! tracking-normal! text-neutral-600! dark:text-neutral-400! hover:bg-neutral-100! dark:hover:bg-zinc-700/60! hover:text-brutal-black! dark:hover:text-white!';

function renderPermissionModeIcon(mode: PermissionMode): React.ReactNode {
  if (mode === 'full_access') {
    return <LockOpenIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
  }
  if (mode === 'auto') {
    return <ShieldCheckIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
  }
  return <HandRaisedIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
}

function renderAcpModeIcon(value: string, label?: string): React.ReactNode {
  const text = `${value} ${label ?? ''}`.toLowerCase();
  if (/\b(full|bypass|yolo|danger|unrestricted)\b/.test(text)) {
    return <LockOpenIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
  }
  if (/\b(plan|read)\b/.test(text)) {
    return (
      <ClipboardDocumentListIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />
    );
  }
  if (/\b(auto|smart|accept|edit)\b/.test(text)) {
    return <ShieldCheckIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
  }
  return <HandRaisedIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />;
}

const ImagePreviewThumbnail: React.FC<{
  file: File;
  onImageClick?: (src: string) => void;
}> = ({ file, onImageClick }) => {
  const [previewUrl, setPreviewUrl] = React.useState<string>('');

  React.useEffect(() => {
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);

    // Cleanup URL on unmount or when file changes
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file]);

  if (!previewUrl) return null;

  return (
    <img
      onContextMenu={(e) =>
        showImageMenu(e, {
          src: previewUrl,
          name: file.name,
          open: onImageClick && (() => onImageClick(previewUrl)),
        })
      }
      src={previewUrl}
      alt={file.name}
      className="w-16 h-16 object-cover border border-neutral-200 dark:border-zinc-700 cursor-zoom-in transition-colors hover:border-neutral-400 dark:hover:border-zinc-500"
      onClick={() => onImageClick?.(previewUrl)}
    />
  );
};

export const ChatInputPanel: React.FC<ChatInputPanelProps> = ({
  input,
  setInput,
  selectedFiles,
  handleFileSelect,
  removeFile,
  uploadProgress = 0,
  isUploading = false,
  fileError = null,
  send,
  queue,
  config,
  setConfig,
  backendConfig,
  fileInputRef,
  configReady,
  streamingForCurrentChat,
  stopStreaming,
  stopInFlight = false,
  modelSelectDropUp = true,
  focusRef,
  modelValue,
  onModelChange,
  onRequestForkToEngine,
  onPaste,
  onImageClick,
  currentChatId,
  onFileMentionSelected,
  inputSuggestion = null,
  voice,
  showScrollToBottom = false,
  scrollContainerRef,
  onScrollToBottom,
}) => {
  const isFocal = currentChatId === FOCAL_CHAT_ID;
  // --- Volume Mounting Logic ---
  const { t } = useI18n();
  const isMac = React.useMemo(
    () => detectDesktopPlatform(navigator.userAgent, navigator.platform) === 'macos',
    []
  );
  const queueKey = isMac ? '⌘+Enter' : 'Ctrl+Enter';
  const handsFree = voice.handsFree;
  const wakeListening = handsFree?.wake === 'listening';
  const wakeProblem = handsFree?.wake === 'error' ? handsFree.wakeProblem : null;
  const micTitle = !voice.supported
    ? t(shownComputer() ? 'voice.errors.otherComputer' : 'voice.errors.micUnavailable')
    : [
        t('voice.micButton'),
        wakeListening &&
          handsFree?.phrase &&
          t('voice.wake.sayPhrase', { phrase: handsFree.phrase }),
        wakeProblem &&
          t('voice.wake.notListening', { reason: t(wakeProblem.key, wakeProblem.params) }),
        handsFree?.hotkey &&
          t('voice.shortcut.hint', {
            keys: acceleratorKeycaps(handsFree.hotkey.split('+'), isMac).join(isMac ? '' : '+'),
          }),
      ]
        .filter(Boolean)
        .join('\n');
  const [selectedSuggestion, setSelectedSuggestion] = React.useState(0);
  const [mentionSuggestions, setMentionSuggestions] = React.useState<FileMentionSuggestion[]>([]);
  const [mentionCategory, setMentionCategory] = React.useState<MentionCategory>('all');
  const mentionGroups = React.useMemo(
    () => groupMentionSuggestions(mentionSuggestions, mentionCategory),
    [mentionSuggestions, mentionCategory]
  );
  const visibleMentions = React.useMemo(
    () => mentionGroups.flatMap((group) => group.items),
    [mentionGroups]
  );
  const mentionListRef = React.useRef<HTMLDivElement>(null);
  const [selectedMentionSuggestion, setSelectedMentionSuggestion] = React.useState(0);
  // The `@…` query the caret is currently sitting in, or null when there is
  // no active mention search. Driven by the contenteditable editor.
  const [mentionQuery, setMentionQuery] = React.useState<string | null>(null);
  const [isMentionLoading, setIsMentionLoading] = React.useState(false);
  const [isSavingPermissionMode, setIsSavingPermissionMode] = React.useState(false);
  const [pendingPermissionMode, setPendingPermissionMode] = React.useState<PermissionMode | null>(
    null
  );
  const editorRef = React.useRef<MentionTextAreaHandle | null>(null);
  React.useImperativeHandle(focusRef, () => ({ focus: () => editorRef.current?.focus() }), []);
  const editorMaxHeight = useComposerEditorMaxHeight();
  const isComposingRef = React.useRef(false);
  const mentionActive = mentionQuery !== null;
  const isAcpRuntime = Boolean(config.acp_agent_id);
  const rawSuggestions = useSlashCommands(input, currentChatId);
  const suggestions = isAcpRuntime ? [] : rawSuggestions;
  usePreloadCommands();
  const knownCommands = useKnownCommands();
  const findCommand = React.useCallback(
    (value: string) => (isAcpRuntime ? null : leadingCommand(value, knownCommands)),
    [isAcpRuntime, knownCommands]
  );
  const ghostOverlayRef = React.useRef<HTMLDivElement | null>(null);
  const [dismissedSuggestion, setDismissedSuggestion] = React.useState<string | null>(null);
  // Every new turn clears the suggestion before predicting again, so an Esc
  // only hides the guess on screen, not the same text on a later turn.
  React.useEffect(() => setDismissedSuggestion(null), [inputSuggestion]);
  const ghost =
    configReady &&
    !streamingForCurrentChat &&
    !mentionActive &&
    suggestions.length === 0 &&
    inputSuggestion !== dismissedSuggestion
      ? ghostRemainder(input, inputSuggestion)
      : null;
  const permissionMode = normalizePermissionMode(config.permission_mode ?? 'auto');
  const thinkingEffort = normalizeThinkingEffort(config.thinking);
  const acpAgents = useAcpAgents();

  const validAcpOptions = React.useMemo(
    () =>
      isAcpRuntime && Array.isArray(config.acp_config_options)
        ? config.acp_config_options.filter(
            (opt) => Array.isArray(opt.options) && opt.options.length > 0
          )
        : [],
    [config.acp_config_options, isAcpRuntime]
  );

  const acpPrimaryModeOption = React.useMemo(
    () =>
      validAcpOptions.find(
        (opt) => opt.id === 'mode' || (opt.category === 'mode' && opt.id !== 'collaboration_mode')
      ) ?? null,
    [validAcpOptions]
  );

  const acpModelOption = React.useMemo(
    () =>
      validAcpOptions.find(
        (opt) =>
          opt.id !== acpPrimaryModeOption?.id &&
          (opt.id === 'model' || opt.category === 'model') &&
          opt.options.length > 1
      ) ?? null,
    [acpPrimaryModeOption, validAcpOptions]
  );

  const acpEffortOption = React.useMemo(
    () =>
      validAcpOptions.find(
        (opt) =>
          opt.id !== acpPrimaryModeOption?.id &&
          opt.id !== acpModelOption?.id &&
          (opt.id === 'effort' || opt.category === 'thought_level') &&
          opt.options.length > 1
      ) ?? null,
    [acpModelOption, acpPrimaryModeOption, validAcpOptions]
  );

  const acpSecondaryOptions = React.useMemo(
    () =>
      validAcpOptions.filter(
        (opt) =>
          opt.id !== acpPrimaryModeOption?.id &&
          opt.id !== acpModelOption?.id &&
          opt.id !== acpEffortOption?.id &&
          opt.options.length > 1
      ),
    [acpEffortOption, acpModelOption, acpPrimaryModeOption, validAcpOptions]
  );

  const handleAcpConfigOptionChange = React.useCallback(
    (configId: string, currentValue: string, nextVal: string) => {
      if (!currentChatId || nextVal === currentValue) return;
      setConfig((prev) => ({
        ...prev,
        acp_config_options: (prev.acp_config_options || []).map((o) =>
          o.id === configId ? { ...o, currentValue: nextVal } : o
        ),
      }));
      void setAcpSessionConfigOption({
        chatId: currentChatId,
        configId,
        value: nextVal,
      })
        .then((res) => {
          if (Array.isArray(res.config_options) && res.config_options.length > 0) {
            setConfig((prev) => ({
              ...prev,
              acp_config_options: res.config_options,
            }));
          }
        })
        .catch(() => {});
    },
    [currentChatId, setConfig]
  );

  const acpCwdLabel = React.useMemo(() => {
    if (!isAcpRuntime || !config.acp_cwd) return null;
    const trimmed = config.acp_cwd.replace(/[\\/]+$/, '');
    return trimmed.split(/[\\/]/).pop() || config.acp_cwd;
  }, [config.acp_cwd, isAcpRuntime]);

  // On a new draft (!currentChatId), switching between native models and external
  // ACP agents mutates the draft config directly. On an existing chat, switching
  // to or from an ACP agent is also offered when `onRequestForkToEngine` is wired,
  // branching the conversation cleanly without mutating the original ACP session.
  const canChooseRuntime = !currentChatId || Boolean(onRequestForkToEngine);

  const [discoveredModels, setDiscoveredModels] = React.useState<string[] | null>(null);
  const [discoveredThinkingSupport, setDiscoveredThinkingSupport] = React.useState<Record<
    string,
    ThinkingSupport
  > | null>(null);
  const [starredModelsOverride, setStarredModelsOverride] = React.useState<string[] | null>(null);
  const [refreshingModels, setRefreshingModels] = React.useState(false);

  React.useEffect(() => {
    if (backendConfig?.models) {
      setDiscoveredModels(null);
    }
  }, [backendConfig?.models]);

  React.useEffect(() => {
    if (backendConfig?.modelThinkingSupport) {
      setDiscoveredThinkingSupport(null);
    }
  }, [backendConfig?.modelThinkingSupport]);

  React.useEffect(() => {
    if (backendConfig?.starredModels) {
      setStarredModelsOverride(null);
    }
  }, [backendConfig?.starredModels]);

  const applyModelRefresh = React.useCallback((result: RefreshProviderModelsResponse) => {
    if (result.success && Array.isArray(result.models)) {
      setDiscoveredModels(result.models);
    }
    if (result.success && result.modelThinkingSupport) {
      setDiscoveredThinkingSupport(result.modelThinkingSupport);
    }
    if (result.success && Array.isArray(result.starredModels)) {
      setStarredModelsOverride(result.starredModels);
    }
  }, []);

  const handleRefreshModels = React.useCallback(async () => {
    if (refreshingModels) return;
    setRefreshingModels(true);
    try {
      applyModelRefresh(await forceRefreshProviderModels());
    } finally {
      setRefreshingModels(false);
    }
  }, [applyModelRefresh, refreshingModels]);

  React.useEffect(() => {
    if (!configReady) return;
    const pending = autoRefreshProviderModels();
    if (!pending) return;
    let cancelled = false;
    void pending.then((result) => {
      if (!cancelled) applyModelRefresh(result);
    });
    return () => {
      cancelled = true;
    };
  }, [configReady, applyModelRefresh]);

  const effectiveModels = React.useMemo(() => {
    const base = backendConfig?.models ?? [];
    if (!discoveredModels) return base;
    return Array.from(new Set([...base, ...discoveredModels]));
  }, [backendConfig?.models, discoveredModels]);

  const effectiveModelThinkingSupport = React.useMemo(() => {
    if (!backendConfig?.modelThinkingSupport && !discoveredThinkingSupport) return undefined;
    return {
      ...(backendConfig?.modelThinkingSupport ?? {}),
      ...(discoveredThinkingSupport ?? {}),
    };
  }, [backendConfig?.modelThinkingSupport, discoveredThinkingSupport]);

  const effectiveStarredModels = React.useMemo(
    () => starredModelsOverride ?? backendConfig?.starredModels ?? [],
    [backendConfig?.starredModels, starredModelsOverride]
  );

  const handleToggleStarModel = React.useCallback(
    async (modelId: string, nextStarred: boolean) => {
      if (!modelId) return;
      setStarredModelsOverride((prev) => {
        const current = prev ?? backendConfig?.starredModels ?? [];
        return nextStarred
          ? Array.from(new Set([...current, modelId]))
          : current.filter((m) => m !== modelId);
      });
      const res = await toggleStarredModel(modelId, nextStarred);
      if (res.success && Array.isArray(res.starredModels)) {
        setStarredModelsOverride(res.starredModels);
        syncCachedStarredModels(res.starredModels);
      }
    },
    [backendConfig?.starredModels]
  );

  const activeNativeModel = modelValue ?? config.model;

  const handleSelectAcpAgent = React.useCallback(
    (agentId: string) => {
      if (isAcpRuntime && config.acp_agent_id === agentId) return;
      const agent = acpAgents.find((item) => item.id === agentId);
      const agentName = agent?.name || agentId;
      if (currentChatId && onRequestForkToEngine) {
        onRequestForkToEngine({
          targetRuntime: 'acp',
          targetAcpAgentId: agentId,
          targetAcpAgentName: agentName,
          targetLabel: agentName,
        });
        return;
      }
      setConfig((prev) => ({
        ...prev,
        runtime: 'acp',
        acp_agent_id: agentId,
        acp_agent_name: agentName,
        acp_session_id: undefined,
        acp_config_options: undefined,
      }));
    },
    [acpAgents, config.acp_agent_id, currentChatId, isAcpRuntime, onRequestForkToEngine, setConfig]
  );

  const handleSelectNativeModel = React.useCallback(
    (nextModel: string) => {
      if (!isAcpRuntime && nextModel === activeNativeModel) {
        return;
      }
      const nextSupport = effectiveModelThinkingSupport?.[nextModel] ?? 'effort';
      const nextThinking = resolveThinkingOnModelSwitch(nextModel, nextSupport);

      if (isAcpRuntime) {
        if (currentChatId && onRequestForkToEngine) {
          onRequestForkToEngine({
            targetRuntime: 'native',
            targetModel: nextModel,
            targetLabel: nextModel,
          });
          return;
        }
        setConfig((prev) => ({
          ...prev,
          runtime: 'native',
          acp_agent_id: undefined,
          acp_agent_name: undefined,
          acp_session_id: undefined,
          acp_cwd: undefined,
          acp_config_options: undefined,
          model: nextModel,
          thinking: nextThinking,
        }));
        return;
      }

      if (onModelChange) {
        onModelChange(nextModel, nextThinking);
      } else {
        setConfig((prev) => ({ ...prev, model: nextModel, thinking: nextThinking }));
      }
    },
    [
      activeNativeModel,
      currentChatId,
      effectiveModelThinkingSupport,
      isAcpRuntime,
      onModelChange,
      onRequestForkToEngine,
      setConfig,
    ]
  );
  React.useEffect(() => {
    setSelectedSuggestion(0);
  }, [suggestions.length]);
  const suggestionListRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    suggestionListRef.current
      ?.querySelector('[data-selected="true"]')
      ?.scrollIntoView({ block: 'nearest' });
  }, [selectedSuggestion]);
  React.useEffect(() => {
    setSelectedMentionSuggestion(0);
  }, [visibleMentions]);
  React.useEffect(() => {
    if (mentionQuery === null) setMentionCategory('all');
  }, [mentionQuery]);
  React.useEffect(() => {
    mentionListRef.current
      ?.querySelector('[data-selected="true"]')
      ?.scrollIntoView({ block: 'nearest' });
  }, [selectedMentionSuggestion]);

  const applyPermissionMode = React.useCallback(
    async (nextMode: PermissionMode) => {
      if (isSavingPermissionMode || nextMode === permissionMode) return;

      const previous = permissionMode;
      setConfig((prev) => ({ ...prev, permission_mode: nextMode }));

      setIsSavingPermissionMode(true);
      try {
        if (currentChatId) {
          const state = await setChatPermissionMode(currentChatId, nextMode);
          setConfig((prev) => ({ ...prev, permission_mode: state.mode }));
        } else {
          const state = await setDefaultPermissionMode(nextMode);
          setConfig((prev) => ({ ...prev, permission_mode: state.mode }));
        }
      } catch {
        setConfig((prev) => ({ ...prev, permission_mode: previous }));
      } finally {
        setIsSavingPermissionMode(false);
      }
    },
    [currentChatId, isSavingPermissionMode, permissionMode, setConfig]
  );

  const changeThinkingEffort = React.useCallback(
    (next: ThinkingEffort) => {
      if (activeNativeModel) {
        rememberThinkingForModel(activeNativeModel, next);
      }
      if (next === thinkingEffort) return;
      // The chat store persists the chat config and mirrors it into the user
      // preferences, so the choice also becomes the default for new chats.
      setConfig((prev) => ({ ...prev, thinking: next }));
    },
    [activeNativeModel, setConfig, thinkingEffort]
  );

  const changePermissionMode = React.useCallback(
    (nextMode: PermissionMode) => {
      if (isSavingPermissionMode || nextMode === permissionMode) return;
      if (nextMode === 'full_access') {
        setPendingPermissionMode(nextMode);
        return;
      }
      void applyPermissionMode(nextMode);
    },
    [applyPermissionMode, isSavingPermissionMode, permissionMode]
  );

  React.useEffect(() => {
    if (mentionQuery === null) {
      setMentionSuggestions([]);
      setIsMentionLoading(false);
      return;
    }

    setMentionSuggestions([]);
    setIsMentionLoading(true);
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        setIsMentionLoading(true);
        const params = new URLSearchParams({
          chat_id: currentChatId || 'draft',
          query: mentionQuery,
          limit: '30',
        });
        if (config.sandbox_volumes?.length) {
          params.set('volumes', JSON.stringify(config.sandbox_volumes));
        }
        const chatParams = new URLSearchParams({ limit: '30', search: mentionQuery });
        const [files, chats] = await Promise.allSettled([
          mentionQuery
            ? fetch(`${getApiBase()}/sandbox/mentions?${params}`, {
                signal: controller.signal,
              }).then(async (res) => (res.ok ? (await res.json()).items : []))
            : Promise.resolve([]),
          fetch(`${getApiBase()}${resourcePaths.chats()}?${chatParams}`, {
            signal: controller.signal,
          }).then(async (res) => (res.ok ? (await res.json()).chats : [])),
        ]);
        if (controller.signal.aborted) return;
        const chatItems: FileMentionSuggestion[] =
          chats.status === 'fulfilled' && Array.isArray(chats.value)
            ? chats.value
                .filter((chat: { id: string }) => chat.id !== currentChatId)
                .map((chat: { id: string; title?: string }) => ({
                  name: chat.title || chat.id,
                  path: `chat://${encodeURIComponent(chat.id)}/${encodeURIComponent(chat.title || chat.id)}`,
                  type: 'chat',
                  root: '',
                  size: 0,
                  mime_type: '',
                }))
            : [];
        setMentionSuggestions([
          ...chatItems,
          ...(files.status === 'fulfilled' && Array.isArray(files.value) ? files.value : []),
        ]);
      } catch (err) {
        if (!(err instanceof DOMException && err.name === 'AbortError')) {
          setMentionSuggestions([]);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsMentionLoading(false);
        }
      }
    }, 150);

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [mentionQuery, currentChatId, config.sandbox_volumes]);

  const insertMention = React.useCallback(
    (suggestion: FileMentionSuggestion) => {
      // The editor deletes the active `@query` and drops in an atomic chip;
      // the serialized string form is `@[<path>]` (no quotes, path visible).
      editorRef.current?.insertMention(suggestion.path, suggestion.name);
      setMentionQuery(null);
      setMentionSuggestions([]);
      if (suggestion.type !== 'chat')
        onFileMentionSelected?.({
          name: suggestion.name,
          path: suggestion.path,
          type: suggestion.type,
        });
    },
    [onFileMentionSelected]
  );

  const [quotes, setQuotes] = React.useState<string[]>([]);
  const quotesRef = React.useRef(quotes);
  quotesRef.current = quotes;
  const pendingSubmitRef = React.useRef<'send' | 'queue' | null>(null);
  const pendingDictationSubmitRef = React.useRef<'send' | 'queue' | null>(null);
  const hasContent = !!input.trim() || quotes.length > 0;

  const inputValueRef = React.useRef(input);
  inputValueRef.current = input;
  const dictation = useDictation(
    React.useCallback(
      (text: string) => {
        const mode = pendingDictationSubmitRef.current;
        pendingDictationSubmitRef.current = null;
        const appended = dictationSuffix(inputValueRef.current, text);
        if (mode) {
          if (quotesRef.current.length) {
            const prefix = quotesRef.current.map(formatQuote).join('');
            pendingSubmitRef.current = mode;
            setQuotes([]);
            setInput((prev) => prefix + (prev + appended).replace(/^\s+/, ''));
          } else {
            pendingSubmitRef.current = mode;
            editorRef.current?.appendText(appended);
          }
          return;
        }
        editorRef.current?.appendText(appended);
      },
      [setInput]
    )
  );
  const dictating = dictation.status !== 'idle';
  const preview =
    dictating && dictation.liveText?.trim()
      ? dictationSuffix(input, dictation.liveText.trim())
      : '';
  React.useLayoutEffect(() => {
    const editor = editorRef.current?.element;
    if (editor && preview) editor.scrollTop = editor.scrollHeight;
  }, [preview]);
  const cancelDictation = dictation.cancel;
  const cancelDictationAndPending = React.useCallback(() => {
    pendingDictationSubmitRef.current = null;
    cancelDictation();
  }, [cancelDictation]);
  React.useEffect(() => {
    if (!dictating) return;
    const onKey = (event: KeyboardEvent) => {
      if (isImeComposing(event) || event.key !== 'Escape') return;
      event.preventDefault();
      cancelDictationAndPending();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [dictating, cancelDictationAndPending]);
  // Voice mode takes the mic; a dictation in progress gives way.
  React.useEffect(() => {
    if (voice.active) cancelDictationAndPending();
  }, [voice.active, cancelDictationAndPending]);
  // The composer outlives chat switches; words spoken for one chat must not
  // land in the next chat's draft.
  React.useEffect(() => cancelDictationAndPending, [currentChatId, cancelDictationAndPending]);

  React.useEffect(() => setQuotes([]), [currentChatId]);

  // Quotes ride in the message as Markdown blockquotes. They join the input
  // first and the send waits a render, because send() reads the input prop.
  // Submitting while recording finishes dictation first and then sends once
  // the transcribed text lands in `input`.
  const submit = (mode: 'send' | 'queue'): void => {
    if (dictation.status === 'transcribing') return;
    if (dictation.status === 'recording') {
      pendingDictationSubmitRef.current = mode;
      void dictation.finish().then((inserted) => {
        if (!inserted) pendingDictationSubmitRef.current = null;
      });
      return;
    }
    if (!quotes.length) {
      if (mode === 'queue') queue?.();
      else send();
      return;
    }
    const prefix = quotes.map(formatQuote).join('');
    pendingSubmitRef.current = mode;
    setQuotes([]);
    setInput((prev) => prefix + prev.replace(/^\s+/, ''));
  };

  React.useEffect(() => {
    const mode = pendingSubmitRef.current;
    if (!mode) return;
    pendingSubmitRef.current = null;
    if (mode === 'queue') queue?.();
    else send();
  }, [input, queue, send]);
  const onFileMentionSelectedRef = React.useRef(onFileMentionSelected);
  onFileMentionSelectedRef.current = onFileMentionSelected;

  React.useEffect(() => {
    // A host path resolved for this chat must not land in the next one.
    let active = true;
    const onInsert = (event: Event): void => {
      const editor = editorRef.current;
      const element = editor?.element;
      if (!editor || !element || !ownsComposerInsert(element, event.target)) return;
      const insert = (event as CustomEvent<ComposerInsert>).detail;
      if (insert.kind === 'quote') {
        const quote = cleanQuote(insert.text);
        if (quote) {
          setQuotes((prev) => [...prev, quote]);
          element.focus({ preventScroll: true });
        }
        return;
      }
      void (async () => {
        // Host mode hands the agent real paths, as `@` search does.
        const path =
          config.sandbox_enabled === false
            ? await resolveHostFilePath(insert.path, currentChatId, config.sandbox_volumes).catch(
                () => insert.path
              )
            : insert.path;
        if (!active) return;
        editorRef.current?.insertReference(path, insert.name, insert.point);
        onFileMentionSelectedRef.current?.({
          name: insert.name,
          path,
          type: insert.isDir ? 'directory' : 'file',
        });
      })();
    };
    document.addEventListener(COMPOSER_INSERT_EVENT, onInsert);
    return () => {
      active = false;
      document.removeEventListener(COMPOSER_INSERT_EVENT, onInsert);
    };
  }, [config.sandbox_enabled, config.sandbox_volumes, currentChatId]);

  const dismissMention = React.useCallback(() => {
    setMentionQuery(null);
    setMentionSuggestions([]);
    setIsMentionLoading(false);
  }, []);

  const handleMountFolder = React.useCallback(
    (paths: string[]) => {
      try {
        if (!paths || paths.length === 0) return;

        setConfig((prev) => {
          const currentVolumes = prev.sandbox_volumes || [];
          return { ...prev, sandbox_volumes: buildMountedVolumes(currentVolumes, paths) };
        });
      } catch (err) {
        console.error('Failed to mount folder', err);
      }
    },
    [setConfig]
  );

  const removeVolume = (index: number) => {
    setConfig((prev) => {
      const current = prev.sandbox_volumes || [];
      return {
        ...prev,
        sandbox_volumes: current.filter((_, i) => i !== index),
      };
    });
  };

  return (
    <div className="chat-composer min-w-0 flex flex-col gap-1 relative">
      {onScrollToBottom && (
        <StreamingPeekButton
          visible={
            showScrollToBottom &&
            streamingForCurrentChat &&
            !mentionActive &&
            suggestions.length === 0
          }
          scrollContainerRef={scrollContainerRef}
          onClick={onScrollToBottom}
        />
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit('send');
        }}
        className="bg-white dark:bg-zinc-800 border border-neutral-300 dark:border-zinc-600 focus-within:border-neutral-400 dark:focus-within:border-zinc-500 shadow-sm p-1.5 flex flex-col gap-1 relative group transition-colors duration-200 z-20 text-left"
      >
        {/* Unified file preview section. Capped height + scroll so a large
                batch of attachments never inflates the input box; images wrap into
                a compact grid, files stack as cards. */}
        {quotes.length > 0 && (
          <div className="flex flex-col gap-1.5 p-1 max-h-40 overflow-y-auto">
            {quotes.map((quote, idx) => (
              <QuoteCard
                key={idx}
                text={quote}
                onRemove={() => setQuotes((prev) => prev.filter((_, i) => i !== idx))}
              />
            ))}
          </div>
        )}
        {selectedFiles.length > 0 && (
          <div className="flex flex-col gap-2 p-2 mb-1 max-h-44 overflow-y-auto">
            {/* Images — compact wrapping grid */}
            {selectedFiles.some((f) => f.type.startsWith('image/')) && (
              <div className="flex flex-wrap gap-2">
                {selectedFiles.map(
                  (file, idx) =>
                    file.type.startsWith('image/') && (
                      <div key={idx} className="relative group/image shrink-0">
                        <ImagePreviewThumbnail file={file} onImageClick={onImageClick} />
                        <button
                          type="button"
                          onClick={() => removeFile(idx)}
                          className="absolute -top-1.5 -right-1.5 w-5 h-5 bg-neutral-900/90 hover:bg-brutal-red text-white text-xs flex items-center justify-center font-semibold shadow-xs transition-all opacity-0 group-hover/image:opacity-100"
                          title={t('chatInput.removeFile')}
                        >
                          ×
                        </button>
                      </div>
                    )
                )}
              </div>
            )}

            {/* Non-image files — stacked cards */}
            {selectedFiles.map(
              (file, idx) =>
                !file.type.startsWith('image/') && (
                  <div
                    key={idx}
                    className="flex items-center gap-2 bg-neutral-50/80 dark:bg-zinc-900/60 border border-neutral-200 dark:border-zinc-700 p-2"
                  >
                    <FileIcon mimeType={file.type} className="w-5 h-5 shrink-0" />
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-bold text-brutal-black dark:text-white truncate">
                        {file.name}
                      </div>
                      <div className="text-xs text-neutral-500 dark:text-neutral-400">
                        {(file.size / 1024).toFixed(1)} KB
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeFile(idx)}
                      className="shrink-0 w-6 h-6 text-neutral-400 hover:bg-brutal-red/10 hover:text-brutal-red flex items-center justify-center transition-colors"
                      title={t('chatInput.removeFile')}
                    >
                      <XMarkIcon className="w-4 h-4" />
                    </button>
                  </div>
                )
            )}
          </div>
        )}

        {/* Upload progress bar */}
        {isUploading && (
          <div className="p-2">
            <div className="w-full bg-neutral-200 dark:bg-zinc-700 h-1.5 overflow-hidden">
              <div
                className="h-full bg-brutal-blue transition-all duration-300 flex items-center justify-center"
                style={{ width: `${uploadProgress}%` }}
              >
                <span className="text-xs font-bold text-white">{uploadProgress.toFixed(0)}%</span>
              </div>
            </div>
          </div>
        )}

        {/* Error message */}
        {fileError && (
          <div className="p-2">
            <div className="border border-brutal-red/40 bg-red-50 dark:bg-red-950/30 p-2 text-brutal-red dark:text-red-300 text-xs font-medium">
              {fileError}
            </div>
          </div>
        )}

        {/* Slash command suggestions */}
        {suggestions.length > 0 && (
          <div
            ref={suggestionListRef}
            className="absolute -left-px -right-px bottom-[calc(100%+0.5rem)] border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 shadow-lg max-h-72 overflow-y-auto z-30"
          >
            {suggestions.map((cmd, i) => {
              const showHeader = i === 0 || suggestions[i - 1].category !== cmd.category;
              return (
                <React.Fragment key={cmd.name}>
                  {showHeader && (
                    <div className="px-3 py-1 bg-neutral-200 dark:bg-zinc-900 border-y border-neutral-300 dark:border-zinc-700 text-xs font-bold text-neutral-500 uppercase tracking-wider first:border-t-0">
                      {cmd.category || 'Commands'}
                    </div>
                  )}
                  <div
                    data-selected={i === selectedSuggestion}
                    className={`group flex items-baseline gap-3 px-3 py-2 text-sm ${!input.includes(' ') || cmd.isOption ? 'cursor-pointer ' : ''}${i === selectedSuggestion && (!input.includes(' ') || cmd.isOption) ? 'is-active bg-neutral-100 dark:bg-zinc-700 text-neutral-900 dark:text-white font-semibold' : 'hover:bg-neutral-50 dark:hover:bg-zinc-700/60 text-neutral-800 dark:text-neutral-200'}`}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      if (!input.includes(' ') || cmd.isOption) {
                        const textToInsert =
                          cmd.isOption && cmd.parentCmd
                            ? `${cmd.parentCmd} ${cmd.aliases[0]} `
                            : `${cmd.aliases?.[0] || cmd.usage} `;
                        editorRef.current?.insertCommand(textToInsert);
                      }
                    }}
                  >
                    <span className="font-bold font-mono shrink-0">{cmd.aliases[0]}</span>
                    <span className="text-neutral-500 dark:text-neutral-400 group-[.is-active]:text-brutal-black/70 truncate">
                      {cmd.description}
                    </span>
                    <span className="ml-auto font-mono text-xs text-neutral-400 dark:text-neutral-500 group-[.is-active]:text-brutal-black/60 shrink-0">
                      {cmd.usage}
                    </span>
                  </div>
                </React.Fragment>
              );
            })}
          </div>
        )}

        {mentionActive && (
          <div
            ref={mentionListRef}
            className="absolute -left-px -right-px bottom-[calc(100%+0.5rem)] border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 shadow-lg overflow-hidden max-h-60 overflow-y-auto z-40 font-normal"
          >
            <div className="sticky top-0 z-10 flex gap-1 px-2 py-1.5 bg-white dark:bg-zinc-800 border-b-2 border-neutral-200 dark:border-zinc-600">
              {MENTION_CATEGORIES.map((category) => (
                <button
                  key={category}
                  type="button"
                  aria-pressed={mentionCategory === category}
                  className={`px-2 py-0.5 text-xs font-semibold border focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${mentionCategory === category ? 'border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900' : 'border-transparent text-neutral-500 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-zinc-700'}`}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => setMentionCategory(category)}
                >
                  {t(`chatInput.mentionCategory_${category}`)}
                </button>
              ))}
            </div>
            {visibleMentions.length > 0 ? (
              visibleMentions.map((suggestion, i) => (
                <React.Fragment key={suggestion.path}>
                  {(i === 0 || visibleMentions[i - 1].type !== suggestion.type) && (
                    <div className="px-3 pt-2 pb-1 text-[11px] font-bold text-neutral-500 dark:text-neutral-400">
                      {t(`chatInput.mentionCategory_${suggestion.type || 'file'}`)}
                    </div>
                  )}
                  <div
                    data-selected={i === selectedMentionSuggestion}
                    onMouseEnter={() => setSelectedMentionSuggestion(i)}
                    className={`flex items-center gap-2 border-l-2 pl-2.5 pr-3 py-2 text-sm leading-5 cursor-pointer ${i === selectedMentionSuggestion ? 'border-neutral-900 dark:border-zinc-200 bg-neutral-100 dark:bg-zinc-700/70 text-neutral-900 dark:text-neutral-100' : 'border-transparent hover:bg-neutral-50 dark:hover:bg-zinc-700/50 text-neutral-800 dark:text-white'}`}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      insertMention(suggestion);
                    }}
                  >
                    <div className="w-4 h-4 shrink-0 flex items-center justify-center text-neutral-600 dark:text-neutral-300">
                      {suggestion.type === 'chat' ? (
                        <ChatBubbleLeftRightIcon className="w-4 h-4 stroke-[1.5]" />
                      ) : suggestion.type === 'directory' ? (
                        <FolderIcon className="w-4 h-4 stroke-[1.5]" />
                      ) : (
                        <FileIcon
                          mimeType={suggestion.mime_type || 'application/octet-stream'}
                          className="w-4 h-4 stroke-[1.5]"
                        />
                      )}
                    </div>
                    <div
                      className="min-w-0 flex-1 flex items-baseline gap-3"
                      title={suggestion.name}
                    >
                      <div className="min-w-0 flex-1 font-medium truncate">{suggestion.name}</div>
                      {suggestion.type !== 'chat' && (
                        <div
                          className="max-w-[45%] truncate text-[11px] text-neutral-400 dark:text-neutral-500"
                          title={suggestion.path}
                        >
                          {suggestion.path}
                        </div>
                      )}
                    </div>
                  </div>
                </React.Fragment>
              ))
            ) : (
              <div className="px-3 py-3 text-sm text-neutral-500 dark:text-neutral-400">
                {(mentionQuery?.length ?? 0) < 1
                  ? t('chatInput.fileMentionTypeToSearch')
                  : isMentionLoading
                    ? t('chatInput.fileMentionSearching')
                    : t('chatInput.fileMentionNoResults')}
              </div>
            )}
          </div>
        )}

        {/* Outside the editor's box: its placeholder and ghost overlays cover
            that box with `absolute inset-0` and would paint over the bar. */}
        {(voice.active || !isAcpRuntime) && <VoiceBar voice={voice} />}
        <div className="relative">
          {!preview &&
            !input &&
            !ghost &&
            configReady &&
            streamingForCurrentChat &&
            !voice.active &&
            !dictating && (
              <div
                className={
                  'pointer-events-none absolute inset-0 px-2 py-1.5 text-neutral-400 dark:text-neutral-500 ' +
                  INPUT_TEXT_METRIC_CLASS
                }
              >
                {t('chatInput.placeholderRedirect', { queueKey })
                  .split(/(Ctrl\+Enter|⌘\+Enter|Enter)/)
                  .map((part, index) =>
                    part.endsWith('Enter') ? (
                      <span
                        key={index}
                        className="inline-flex items-center gap-1 align-baseline whitespace-nowrap"
                      >
                        {part !== 'Enter' && (
                          <>
                            <kbd className="inline-flex h-6 items-center rounded-[2px] border border-neutral-300 dark:border-zinc-600 px-1.5 font-sans text-sm font-medium leading-none">
                              {part.slice(0, -6)}
                            </kbd>
                            <span className="text-sm">+</span>
                          </>
                        )}
                        <kbd
                          aria-label="Enter"
                          className="inline-flex h-6 min-w-6 items-center justify-center rounded-[2px] border border-neutral-300 dark:border-zinc-600 px-1 font-sans text-base font-medium leading-none"
                        >
                          <span aria-hidden="true">↵</span>
                        </kbd>
                      </span>
                    ) : (
                      <React.Fragment key={index}>{part}</React.Fragment>
                    )
                  )}
              </div>
            )}
          {!preview && ghost && (
            <div
              ref={ghostOverlayRef}
              aria-hidden="true"
              className={`pointer-events-none absolute inset-0 overflow-hidden px-2 py-1.5 whitespace-pre-wrap wrap-break-word text-left ${INPUT_TEXT_METRIC_CLASS}`}
            >
              <span className="invisible">{input}</span>
              <span className="text-neutral-400 dark:text-neutral-500">{ghost}</span>
              <kbd className="ml-2 inline-flex h-6 items-center align-baseline rounded-[2px] border border-neutral-300 dark:border-zinc-600 px-1.5 font-sans text-sm font-medium leading-none text-neutral-400 dark:text-neutral-500">
                {t('chatInput.suggestionAcceptKey')}
              </kbd>
            </div>
          )}
          <MentionTextArea
            ref={editorRef}
            dictationPreview={preview}
            value={input}
            onChange={setInput}
            onQueryChange={setMentionQuery}
            findCommand={findCommand}
            onScroll={(e) => {
              if (ghostOverlayRef.current) {
                ghostOverlayRef.current.scrollTop = e.currentTarget.scrollTop;
              }
            }}
            disabled={!configReady}
            style={{ maxHeight: editorMaxHeight }}
            className={`mention-editor block w-full overflow-y-auto min-h-[40px] bg-transparent focus:outline-hidden caret-brutal-black dark:caret-white border-none px-2 py-1.5 whitespace-pre-wrap wrap-break-word selection:bg-brutal-blue/30 text-left text-brutal-black dark:text-white ${INPUT_TEXT_METRIC_CLASS}`}
            placeholder={
              ghost
                ? ''
                : !configReady
                  ? t('chatInput.placeholderLoading').toUpperCase()
                  : voice.active
                    ? t('voice.composerPlaceholder')
                    : dictation.status === 'recording'
                      ? t('voice.dictation.placeholderRecording')
                      : dictation.status === 'transcribing'
                        ? t('voice.dictation.transcribing')
                        : streamingForCurrentChat
                          ? ''
                          : !isAcpRuntime && voice.supported && wakeListening && handsFree?.phrase
                            ? t('chatInput.placeholderWake', { phrase: handsFree.phrase })
                            : t('chatInput.placeholderReady')
            }
            onCompositionStart={() => {
              isComposingRef.current = true;
            }}
            onCompositionEnd={() => {
              window.setTimeout(() => {
                isComposingRef.current = false;
              }, 0);
            }}
            onKeyDown={(e) => {
              // Every key the IME consumes — Enter to commit, arrows and Escape
              // in its candidate list — belongs to it, not to send or suggestions.
              if (isComposingRef.current || isImeComposing(e)) return;

              // Ahead of mention and slash-command handling, which treat any
              // Enter as accept-and-send and would redirect the running turn.
              if (e.key === 'Enter' && queue && (e.metaKey || e.ctrlKey) && !e.shiftKey) {
                e.preventDefault();
                if (configReady && (hasContent || dictation.status === 'recording')) {
                  submit('queue');
                }
                return;
              }

              if (mentionActive && visibleMentions.length > 0) {
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setSelectedMentionSuggestion((i) => Math.max(0, i - 1));
                  return;
                }
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setSelectedMentionSuggestion((i) => Math.min(visibleMentions.length - 1, i + 1));
                  return;
                }
                if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
                  e.preventDefault();
                  insertMention(visibleMentions[selectedMentionSuggestion]);
                  return;
                }
                if (e.key === 'Escape') {
                  e.preventDefault();
                  dismissMention();
                  return;
                }
              }
              if (mentionActive && visibleMentions.length === 0) {
                if (e.key === 'Escape') {
                  e.preventDefault();
                  dismissMention();
                  return;
                }
                if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey && input.trim() === '@')) {
                  e.preventDefault();
                  return;
                }
              }

              const hasSpace = input.includes(' ');
              const activeCmd = suggestions[selectedSuggestion];
              const isOptionMode = hasSpace && activeCmd?.isOption;

              if (suggestions.length > 0 && (!hasSpace || isOptionMode)) {
                // Intercept navigation and autocomplete ONLY if typing the command word OR navigating mapped options
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setSelectedSuggestion((i) => Math.max(0, i - 1));
                  return;
                }
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setSelectedSuggestion((i) => Math.min(suggestions.length - 1, i + 1));
                  return;
                }
                if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
                  e.preventDefault();
                  if (activeCmd) {
                    const textToInsert =
                      activeCmd.isOption && activeCmd.parentCmd
                        ? `${activeCmd.parentCmd} ${activeCmd.aliases[0]} `
                        : `${activeCmd.aliases?.[0] || activeCmd.usage} `;

                    // If the user completely typed out the command (e.g. "/node list")
                    // pressing Enter should send it rather than just expanding the trailing space.
                    if (e.key === 'Enter' && input.trim() === textToInsert.trim()) {
                      if (configReady && input.trim()) {
                        send();
                      }
                    } else {
                      editorRef.current?.insertCommand(textToInsert);
                    }
                  }
                  return;
                }
                if (e.key === 'Escape') {
                  setInput('');
                  return;
                }
              } else if (suggestions.length > 0 && hasSpace && !isOptionMode) {
                // Passive hint mode: Escape clears, but Enter/Tab/Arrows act normally
                if (e.key === 'Escape') {
                  setInput('');
                  return;
                }
              }

              if (ghost) {
                const noModifiers = !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey;
                if (
                  noModifiers &&
                  (e.key === 'Tab' || (e.key === 'ArrowRight' && editorRef.current?.isCaretAtEnd()))
                ) {
                  e.preventDefault();
                  editorRef.current?.appendText(ghost);
                  return;
                }
                if (e.key === 'Escape') {
                  e.preventDefault();
                  setDismissedSuggestion(inputSuggestion);
                  return;
                }
              }

              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                if (configReady && (hasContent || dictation.status === 'recording')) {
                  submit('send');
                }
              }
            }}
            onPaste={(e) => {
              if (onPaste && e.clipboardData) {
                // Method 1: Get files directly (works for all file types pasted)
                const files = Array.from(e.clipboardData.files || []);

                // Method 2: Fallback to items for screenshot/image data
                if (files.length === 0) {
                  const items = Array.from(e.clipboardData.items);
                  items.forEach((item) => {
                    if (item.kind === 'file') {
                      const file = item.getAsFile();
                      if (file) {
                        files.push(file);
                      }
                    }
                  });
                }

                if (files.length > 0) {
                  e.preventDefault();
                  onPaste(files);
                }
              }
            }}
          />
        </div>

        {/* Unified A+ single-row toolbar */}
        <div className="chat-composer-toolbar flex items-center gap-1.5 px-1 pb-0.5 min-w-0 overflow-x-clip">
          {/* Left: "+" menu + permission/mode select + optional ACP working dir. The
              Focal Agent works through project sessions, which carry their own folders
              and does not expose a per-chat permission selector. */}
          <input
            ref={fileInputRef}
            type="file"
            accept="*"
            multiple
            onChange={handleFileSelect}
            className="hidden"
          />
          <ComposerAddMenu
            onAttachFiles={() => fileInputRef.current?.click()}
            onSlashCommand={isAcpRuntime ? undefined : () => editorRef.current?.appendText('/')}
            slashCommandDisabled={input.length > 0}
            onMention={() =>
              editorRef.current?.appendText(input && !/\s$/.test(input) ? ' @' : '@')
            }
            folders={
              isFocal || isAcpRuntime
                ? undefined
                : {
                    activeVolumes: config.sandbox_volumes || [],
                    onMount: handleMountFolder,
                    onRemoveVolume: removeVolume,
                  }
            }
            disabled={!configReady || streamingForCurrentChat || isUploading}
          />

          {isAcpRuntime && acpPrimaryModeOption ? (
            <div
              className="chat-composer-mode min-w-0 shrink"
              title={acpPrimaryModeOption.description || acpPrimaryModeOption.name}
            >
              {(() => {
                const activeChoice = acpPrimaryModeOption.options.find(
                  (c) => c.value === acpPrimaryModeOption.currentValue
                );
                const activeLabel = activeChoice?.name || acpPrimaryModeOption.currentValue;
                return (
                  <BrutalSelect
                    value={acpPrimaryModeOption.currentValue}
                    selectedLabel={
                      <span className="inline-flex items-center gap-1.5 min-w-0 max-w-full">
                        {renderAcpModeIcon(acpPrimaryModeOption.currentValue, activeLabel)}
                        <span className="chat-composer-mode-label truncate">{activeLabel}</span>
                      </span>
                    }
                    onChange={(nextVal) =>
                      handleAcpConfigOptionChange(
                        acpPrimaryModeOption.id,
                        acpPrimaryModeOption.currentValue,
                        nextVal
                      )
                    }
                    options={acpPrimaryModeOption.options.map((choice) => ({
                      value: choice.value,
                      label: choice.name || choice.value,
                      icon: renderAcpModeIcon(choice.value, choice.name),
                      hint: choice.description || undefined,
                    }))}
                    dropUp={true}
                    hideChevron={true}
                    variant="ghost"
                    disabled={!configReady || streamingForCurrentChat || !currentChatId}
                    className="inline-block w-auto max-w-full"
                    buttonClassName={TOOLBAR_MODE_SELECT_BUTTON_CLASS}
                    dropdownClassName="min-w-[216px] max-w-[290px] [&_button]:px-2.5 [&_button]:py-1.5 [&_button]:text-xs [&_button]:font-semibold [&_button]:normal-case [&_button]:border-b [&_button:last-child]:border-b-0"
                  />
                );
              })()}
            </div>
          ) : (
            !isFocal && (
              <div
                className="chat-composer-mode min-w-0 shrink"
                title={t(`chatWindow.permissionModeDescriptions.${permissionMode}`)}
              >
                <BrutalSelect
                  value={permissionMode}
                  selectedLabel={
                    <span
                      className={`inline-flex items-center gap-1.5 min-w-0 max-w-full ${
                        permissionMode === 'full_access' ? 'text-amber-600 dark:text-amber-400' : ''
                      }`}
                    >
                      {renderPermissionModeIcon(permissionMode)}
                      <span className="chat-composer-mode-label truncate">
                        {t(`chatWindow.permissionModeInputLabels.${permissionMode}`)}
                      </span>
                    </span>
                  }
                  onChange={(value) => changePermissionMode(value as PermissionMode)}
                  options={PERMISSION_MODES.map((option) => ({
                    value: option,
                    label: t(`chatWindow.permissionModeInputLabels.${option}`),
                    icon: renderPermissionModeIcon(option),
                    hint: t(`chatWindow.permissionModeDescriptions.${option}`),
                  }))}
                  dropUp={true}
                  hideChevron={true}
                  variant="ghost"
                  disabled={!configReady || streamingForCurrentChat || isSavingPermissionMode}
                  className="inline-block w-auto max-w-full"
                  buttonClassName={TOOLBAR_MODE_SELECT_BUTTON_CLASS}
                  dropdownClassName="w-[212px]! [&_button]:px-2.5 [&_button]:py-1.5 [&_button]:text-xs [&_button]:font-semibold [&_button]:normal-case [&_button]:border-b [&_button:last-child]:border-b-0"
                />
              </div>
            )
          )}

          {acpCwdLabel && (
            <span
              title={config.acp_cwd}
              className="chat-composer-cwd inline-flex min-w-0 max-w-[132px] items-center gap-1 px-1.5 py-0.5 text-xs font-sans font-medium text-neutral-500 dark:text-neutral-400"
            >
              <FolderIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />
              <span className="truncate">{acpCwdLabel}</span>
            </span>
          )}

          {/* Spacer */}
          <div className="flex-1 min-w-0" />
          {!voice.active && dictating && (
            <>
              <span className="sr-only" role="status" aria-live="polite">
                {dictation.status === 'recording'
                  ? t('voice.dictation.recording')
                  : t('voice.dictation.transcribing')}
              </span>
              {dictation.liveText?.trim() && (
                <span className="sr-only" data-testid="dictation-live-text" aria-live="polite">
                  {dictation.liveText.trim()}
                </span>
              )}
            </>
          )}

          {/* Right: unified engine + thinking/ACP config picker (shrinks) + action button (fixed) */}
          {configReady && (
            <ComposerEnginePicker
              isAcpRuntime={isAcpRuntime}
              currentModel={activeNativeModel}
              acpAgentId={config.acp_agent_id}
              acpAgentName={config.acp_agent_name}
              models={effectiveModels}
              starredModels={effectiveStarredModels}
              acpAgents={acpAgents}
              canChooseRuntime={canChooseRuntime}
              isExistingChat={Boolean(currentChatId)}
              dropUp={modelSelectDropUp}
              thinkingEffort={thinkingEffort}
              onThinkingChange={changeThinkingEffort}
              modelThinkingSupport={effectiveModelThinkingSupport}
              thinkingDisabled={!configReady || streamingForCurrentChat}
              acpModelOption={acpModelOption}
              acpEffortOption={acpEffortOption}
              acpSecondaryOptions={acpSecondaryOptions}
              onAcpConfigOptionChange={handleAcpConfigOptionChange}
              acpConfigDisabled={!configReady || streamingForCurrentChat || !currentChatId}
              onSelectModel={handleSelectNativeModel}
              onSelectAcpAgent={handleSelectAcpAgent}
              onToggleStar={handleToggleStarModel}
              onRefresh={handleRefreshModels}
              refreshing={refreshingModels}
              placeholder={t('chatInput.modelPlaceholder').toUpperCase()}
              lockedTitle={t('chatWindow.acpAgentLocked')}
            />
          )}

          {dictation.supported && !voice.active && (
            <button
              type="button"
              onClick={() =>
                dictation.status === 'recording' ? void dictation.finish() : void dictation.start()
              }
              disabled={!configReady || dictation.status === 'transcribing'}
              aria-pressed={dictation.status === 'recording'}
              aria-busy={dictation.status === 'transcribing' || undefined}
              title={
                dictation.status === 'recording'
                  ? t('voice.dictation.doneHint')
                  : dictation.status === 'transcribing'
                    ? t('voice.dictation.transcribing')
                    : t('voice.dictation.button')
              }
              aria-label={
                dictation.status === 'recording'
                  ? t('voice.dictation.done')
                  : dictation.status === 'transcribing'
                    ? t('voice.dictation.transcribing')
                    : t('voice.dictation.button')
              }
              className={`w-9 h-9 inline-flex items-center justify-center shrink-0 transition-colors disabled:opacity-50 disabled:cursor-not-allowed focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue ${
                dictation.status === 'recording'
                  ? 'bg-brutal-red text-white hover:opacity-90'
                  : dictation.status === 'transcribing'
                    ? 'bg-neutral-100 text-neutral-600 dark:bg-zinc-700/60 dark:text-zinc-300'
                    : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-zinc-700/60 hover:text-brutal-black dark:hover:text-white'
              }`}
            >
              {dictation.status === 'recording' ? (
                <DictationButtonMeter level={dictation.micLevel} />
              ) : dictation.status === 'transcribing' ? (
                <span
                  aria-hidden="true"
                  className="h-4 w-4 rounded-full border-2 border-current border-t-transparent animate-spin"
                />
              ) : (
                <MicrophoneIcon className="w-5 h-5 stroke-2" aria-hidden="true" />
              )}
            </button>
          )}

          {/* Action button: redirect (streaming + text/dictating) → stop (streaming) →
              send (has text, dictating, active voice call, or ACP runtime) → voice (empty native input).
              While a call is live, the voice bar's ✕ is the single way to end it. */}
          {stopStreaming && streamingForCurrentChat && (hasContent || dictating) ? (
            <button
              type="submit"
              className="w-9 h-9 inline-flex items-center justify-center transition-colors p-0 text-sm font-semibold disabled:opacity-35 disabled:cursor-not-allowed shrink-0 bg-neutral-900 hover:bg-neutral-800 text-white dark:bg-zinc-100 dark:hover:bg-white dark:text-zinc-900 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
              disabled={!configReady || dictation.status === 'transcribing'}
              title={t('chatInput.redirectAgent')}
              aria-label={t('chatInput.redirectAgent')}
            >
              <ArrowUturnRightIcon className="w-4 h-4 stroke-[2]" aria-hidden="true" />
            </button>
          ) : stopStreaming && streamingForCurrentChat ? (
            <button
              type="button"
              onClick={(e) => {
                e.preventDefault();
                stopStreaming();
              }}
              className="w-9 h-9 inline-flex items-center justify-center transition-opacity p-0 text-sm font-semibold disabled:opacity-45 disabled:cursor-not-allowed text-white shrink-0 bg-brutal-red hover:opacity-90 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
              disabled={stopInFlight}
              title={stopInFlight ? t('chatInput.stopping') : t('chatInput.stopGenerating')}
              aria-label={stopInFlight ? t('chatInput.stopping') : t('chatInput.stopGenerating')}
              aria-busy={stopInFlight}
            >
              <StopIcon className="w-4 h-4 fill-current" aria-hidden="true" />
            </button>
          ) : isAcpRuntime || hasContent || voice.active || dictating ? (
            <button
              type="submit"
              className="relative w-9 h-9 inline-flex items-center justify-center transition-colors p-0 text-sm font-semibold disabled:opacity-35 disabled:cursor-not-allowed text-white dark:text-zinc-900 shrink-0 bg-neutral-900 hover:bg-neutral-800 dark:bg-zinc-100 dark:hover:bg-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
              disabled={
                streamingForCurrentChat ||
                !configReady ||
                (!hasContent && dictation.status !== 'recording') ||
                dictation.status === 'transcribing'
              }
              title={t('chatInput.sendMessage')}
              aria-label={t('chatInput.sendMessage')}
            >
              <ArrowUpIcon className="w-4 h-4 stroke-[2.25]" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => voice.start(currentChatId ?? null)}
              className="relative w-9 h-9 inline-flex items-center justify-center transition-colors p-0 text-sm font-semibold disabled:opacity-35 disabled:cursor-not-allowed text-white dark:text-zinc-900 shrink-0 bg-neutral-900 hover:bg-neutral-800 dark:bg-zinc-100 dark:hover:bg-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
              disabled={streamingForCurrentChat || !configReady || !voice.supported || dictating}
              title={micTitle}
              aria-label={voice.supported ? t('voice.micButton') : t('voice.errors.micUnavailable')}
              aria-description={micTitle.split('\n').slice(1).join('. ') || undefined}
            >
              <VoiceModeIcon className="w-5 h-5 stroke-2" />
            </button>
          )}
        </div>
      </form>

      {dictation.errorKey && !dictating && (
        <div className="flex items-center justify-end gap-1 px-3 pt-1">
          <span
            role="alert"
            data-testid="dictation-error"
            className="inline-flex min-w-0 items-center gap-1 text-xs font-medium text-amber-700 dark:text-amber-400"
          >
            <MicrophoneIcon className="h-3.5 w-3.5 shrink-0 stroke-2" aria-hidden="true" />
            <span className="truncate" title={t(dictation.errorKey)}>
              {t(dictation.errorKey)}
            </span>
          </span>
          <button
            type="button"
            onClick={dictation.dismissError}
            aria-label={t('voice.dictation.dismiss')}
            className="flex h-5 w-5 shrink-0 items-center justify-center text-neutral-500 hover:text-brutal-black dark:hover:text-white"
          >
            <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      {!isAcpRuntime && voice.supported && wakeProblem && (
        <div className="flex items-center justify-end px-3 pt-1">
          <span
            data-testid="wake-problem"
            className="inline-flex min-w-0 items-center gap-1 text-xs font-medium text-amber-700 dark:text-amber-400"
          >
            <MicrophoneIcon className="h-3.5 w-3.5 shrink-0 stroke-2" aria-hidden="true" />
            <span className="truncate">
              {t('voice.wake.notListening', { reason: t(wakeProblem.key, wakeProblem.params) })}
            </span>
          </span>
        </div>
      )}

      <BrutalDialog
        open={pendingPermissionMode === 'full_access'}
        title={t('chatWindow.fullAccessModeDialogTitle')}
        message={t('chatWindow.fullAccessModeConfirmation')}
        onClose={() => setPendingPermissionMode(null)}
        actions={[
          {
            label: t('chatWindow.autoModeCancel'),
            tone: 'default',
          },
          {
            label: t('chatWindow.fullAccessModeEnable'),
            tone: 'primary',
            onClick: () => {
              if (pendingPermissionMode) {
                void applyPermissionMode(pendingPermissionMode);
              }
            },
          },
        ]}
      />
    </div>
  );
};
