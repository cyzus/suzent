import React, { useState } from 'react';
import { useI18n } from '../../i18n';
import { MarkdownRenderer } from './MarkdownRenderer';
import { useDisclosureBody } from '../../hooks/useDisclosureBody';
import { WebSearchRenderer } from './WebSearchRenderer';
import { ToolArgsRenderer } from './ToolArgsRenderer';
import {
  commandTypingStyle,
  pickToolRunningSurface,
  runningSurfaceClass,
  ToolGroupIcon,
} from './toolGroupIcon';
import { RunningEffect } from './RunningEffect';
import { MiddleTruncateText } from './MiddleTruncateText';
import { getToolSummary, normalizeToolName, toolCallFailed } from './toolSummary';
import type { ToolTense } from './toolSummary';
import { FileDiffViewer } from './FileDiffViewer';
import { countChangedLines, fileToolPath, metadataLineCounts } from '../../lib/fileToolPreview';
import { useOpenFile } from './openFileContext';
import { useOpenChat } from './openChatContext';
import { linkedChatFor } from './chatToolLink';
import { ReadFileRenderer } from './ReadFileRenderer';
import { BashCommandRenderer, BashOutputRenderer } from './BashRenderer';
import type { ApprovalRememberScope } from '../../hooks/useAGUI';
import type {
  PermissionAction,
  PermissionPrompt,
  ToolPermissionDecision,
  ToolCallOutcome,
  ToolPermissionResolution,
} from '../../types/agui';
import { DisclosureChevron } from '../DisclosureChevron';
import { RailImageThumbnails } from './RailImageThumbnails';
import { isImeComposing } from '../../lib/ime';
import { getMediaToolPaths, MediaToolRenderer } from './MediaToolRenderer';
import { CodeSnippetRenderer } from './CodeSnippetRenderer';
import { usePermissionExplanation } from '../../hooks/chat/permissionExplanations';

export interface ToolRendererProps {
  toolName: string;
  parsedArgs: Record<string, unknown> | null;
  metadata?: Record<string, unknown> | null;
  output?: string;
  toolCallId?: string;
}

// Renders in the args section; stays visible after execution.
const ARGS_RENDERERS: Record<string, React.FC<ToolRendererProps> | undefined> = {
  run_command: BashCommandRenderer,
  start_command: BashCommandRenderer,
  edit_file: FileDiffViewer,
  write_file: FileDiffViewer,
  run_code: CodeSnippetRenderer,
};

// Renders in the output section when output arrives.
// For bash: args section stays, output section shows stdout separately.
const OUTPUT_RENDERERS: Record<string, React.FC<ToolRendererProps> | undefined> = {
  run_command: BashOutputRenderer,
  start_command: BashOutputRenderer,
  read_file: ReadFileRenderer,
  analyze_image: MediaToolRenderer,
  analyze_visual: MediaToolRenderer,
};

const FILE_PREVIEW_TOOLS = new Set(['read_file', 'edit_file', 'write_file']);

export type ApprovalState = 'pending' | 'approved' | 'denied' | undefined;

export function shouldShowPolicyAllowedBadge(decision: ToolPermissionDecision): boolean {
  return (
    decision.source === 'policy' &&
    decision.behavior === 'allow' &&
    decision.reasonCode !== 'readonly_operation'
  );
}

interface ToolResultEnvelope {
  success?: boolean;
  message?: string;
  metadata?: unknown;
  error_code?: string;
}

function stripJsonFence(value: string): string {
  const trimmed = value.trim();
  const match = trimmed.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i);
  return match ? match[1].trim() : trimmed;
}

export function parseToolResultEnvelope(output: string | undefined): ToolResultEnvelope | null {
  if (!output) return null;

  let current: unknown = output;
  for (let i = 0; i < 3; i += 1) {
    if (typeof current === 'string') {
      try {
        current = JSON.parse(stripJsonFence(current));
        continue;
      } catch {
        // Python repr fallback: {'success': True, 'message': '...', 'metadata': {...}}
        if (typeof current !== 'string') return null;
        const repr = current;
        const msgMatch =
          repr.match(/'message':\s*'((?:[^'\\]|\\.)*)'/s) ??
          repr.match(/"message":\s*"((?:[^"\\]|\\.)*)"/s);
        if (!msgMatch) return null;
        const message = msgMatch[1].replace(/\\n/g, '\n').replace(/\\'/g, "'").replace(/\\"/g, '"');
        const rcMatch = repr.match(/'returncode':\s*(-?\d+)/);
        const cwdMatch = repr.match(/'cwd':\s*'((?:[^'\\]|\\.)*)'/);
        return {
          message,
          metadata: {
            returncode: rcMatch ? parseInt(rcMatch[1], 10) : undefined,
            cwd: cwdMatch ? cwdMatch[1] : undefined,
          },
        };
      }
    }

    if (current && typeof current === 'object' && !Array.isArray(current)) {
      const candidate = current as ToolResultEnvelope & {
        result?: unknown;
        content?: unknown;
        output?: unknown;
      };
      if (typeof candidate.message === 'string' || typeof candidate.success === 'boolean')
        return candidate;
      const nested = candidate.result ?? candidate.content ?? candidate.output;
      if (typeof nested === 'string') {
        current = nested;
        continue;
      }
      if (nested && typeof nested === 'object' && !Array.isArray(nested)) {
        current = nested;
        continue;
      }
      return null;
    }

    return null;
  }

  const messageMatch = stripJsonFence(output).match(/"message"\s*:\s*"((?:\\.|[^"\\])*)"/);
  if (messageMatch) {
    try {
      return { message: JSON.parse(`"${messageMatch[1]}"`) };
    } catch {
      return { message: messageMatch[1].replace(/\\n/g, '\n').replace(/\\"/g, '"') };
    }
  }

  return null;
}

function formatToolArgsForDisplay(args: string | undefined): string {
  if (!args) return '';
  try {
    return JSON.stringify(JSON.parse(args), null, 2);
  } catch {
    return args;
  }
}

interface ToolCallBlockProps {
  toolName: string;
  toolArgs?: string;
  output?: string;
  defaultCollapsed?: boolean;
  approvalState?: ApprovalState;
  isStreaming?: boolean;
  onApprove?: (remember: ApprovalRememberScope, actionId?: string, feedback?: string) => void;
  onDeny?: (actionId?: string, feedback?: string) => void;
  permission?: PermissionPrompt;
  permissionDecision?: ToolPermissionDecision;
  permissionResolution?: ToolPermissionResolution;
  /** Set when the backend reports the finished call failed (rejected or raised). */
  outcome?: ToolCallOutcome;
  isAutoApproved?: boolean;
  /**
   * Takes the tool name rather than closing over it, so callers can hand it
   * their own stable handler. A per-row arrow function here would give this
   * memoized block a new prop on every parent render, and the parent renders
   * on every streamed token — every auto-approved tool call in the turn would
   * re-render for each character of the answer.
   */
  onRemovePolicy?: (toolName: string) => void;
  toolCallId?: string;
  onForceWebContext?: (contextId: string) => void;
  inActivityRail?: boolean;
}

const ToolCallBlockComponent: React.FC<ToolCallBlockProps> = ({
  toolName,
  toolArgs,
  output,
  defaultCollapsed = true,
  approvalState,
  isStreaming = false,
  onApprove,
  onDeny,
  permission,
  permissionDecision,
  permissionResolution,
  outcome,
  isAutoApproved = false,
  onRemovePolicy,
  toolCallId,
  inActivityRail = false,
}) => {
  const [expanded, setExpanded] = useState(!defaultCollapsed);
  const [rejectFeedback, setRejectFeedback] = useState('');
  const { t } = useI18n();

  // Track whether the current expansion was forced open by a pending approval
  // (vs. opened by the user clicking), so we can auto-collapse it once resolved
  // without overriding a deliberate user expand.
  const autoExpandedByPendingRef = React.useRef(false);
  const userToggledRef = React.useRef(false);

  // Auto-expand when approval is requested; auto-collapse once the approval is
  // resolved and the result has arrived — unless the user manually toggled it.
  React.useEffect(() => {
    if (approvalState === 'pending') {
      autoExpandedByPendingRef.current = true;
      setExpanded(true);
    } else if (autoExpandedByPendingRef.current && output && !userToggledRef.current) {
      // Approval was granted/denied and output landed → collapse back to default.
      autoExpandedByPendingRef.current = false;
      setExpanded(false);
    }
  }, [approvalState, output]);

  React.useEffect(() => {
    if (toolName === 'run_command' && isStreaming && output && !userToggledRef.current) {
      setExpanded(true);
    }
  }, [toolName, isStreaming, output]);

  // Format tool name for display: snake_case → readable
  const displayName = toolName.replace(/_/g, ' ');

  const explanation = usePermissionExplanation(toolCallId);
  const decisionWithoutExplanation = React.useMemo<ToolPermissionDecision | undefined>(() => {
    if (permissionDecision) return permissionDecision;
    if (!permission) return undefined;
    const confidence = permission.metadata?.confidence;
    const categories = permission.metadata?.risk_categories;
    const reviewerModel = permission.metadata?.reviewer_model;
    return {
      toolCallId: toolCallId || '',
      toolName,
      behavior: permission.behavior,
      source: permission.source || 'policy',
      reason: permission.reason,
      reasonCode: permission.reasonCode,
      risk: permission.risk,
      confidence:
        typeof confidence === 'number' ||
        confidence === 'low' ||
        confidence === 'medium' ||
        confidence === 'high'
          ? confidence
          : null,
      riskCategories: Array.isArray(categories)
        ? categories.filter((item): item is string => typeof item === 'string')
        : [],
      reviewerModel: typeof reviewerModel === 'string' ? reviewerModel : null,
    };
  }, [permissionDecision, permission, toolCallId, toolName]);
  const visibleDecision = React.useMemo<ToolPermissionDecision | undefined>(
    () =>
      decisionWithoutExplanation && explanation?.text
        ? { ...decisionWithoutExplanation, reason: explanation.text }
        : decisionWithoutExplanation,
    [decisionWithoutExplanation, explanation?.text]
  );

  const hasDetails = !!(toolArgs || output || visibleDecision || permissionResolution);
  const hasOutput = !!output;
  const isPending = approvalState === 'pending';

  // The approval dock takes the lower half of the chat, and the rail caps its
  // own height, so a pending call after a few earlier steps sat below the
  // rail's fold: the user was asked to approve a call they could not see.
  // Bring it into view once its body has finished expanding.
  const rootRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!isPending || !inActivityRail) return;
    const timer = window.setTimeout(() => {
      rootRef.current?.scrollIntoView?.({ block: 'nearest' });
    }, 250);
    return () => window.clearTimeout(timer);
  }, [isPending, inActivityRail]);
  // A denial the user made arrives as a resolution on an otherwise completed
  // call (its output is the denial notice), so the approval state alone left a
  // green tick beside the "user denied" badge once the turn was reloaded.
  const isDenied = approvalState === 'denied' || permissionResolution?.behavior === 'deny';
  // The body can mount a Monaco editor -- read_file, write_file and edit_file
  // all render FileDiffViewer -- and grid-rows-[0fr] hides it without
  // unmounting it, so expanding a rail built a full code editor for every file
  // operation in it, each one collapsed and unseen. Pinned open while an
  // approval is pending: the rejection reason lives in this block's own state.
  const bodyMounted = useDisclosureBody(expanded, { keepMounted: isPending });
  const canonicalToolName = normalizeToolName(toolName);
  const isShellCommand = toolName === 'run_command' || toolName === 'start_command';
  const ArgsRenderer = ARGS_RENDERERS[toolName];
  const OutputRenderer = OUTPUT_RENDERERS[toolName];
  // Spelled out in the permission panel below, but deliberately not in the
  // header badge: an auto-allowed call is the common case, and appending it
  // turned "自动允许 / Auto allowed" into a sentence the rail ellipsised anyway.
  const confidenceValueLabel =
    visibleDecision?.confidence == null
      ? null
      : typeof visibleDecision.confidence === 'number'
        ? `${Math.round(visibleDecision.confidence * 100)}%`
        : t(`toolCallBlock.permissionConfidenceLevels.${visibleDecision.confidence}`);
  const decisionBadge = (() => {
    if (!visibleDecision) return null;
    if (visibleDecision.source === 'full_access') {
      return {
        label: t('toolCallBlock.permissionFullAccess'),
        className:
          'border-violet-300/70 bg-violet-50/80 text-violet-700 dark:border-violet-500/35 dark:bg-violet-500/12 dark:text-violet-300',
      };
    }
    if (permissionResolution) {
      return permissionResolution.behavior === 'allow'
        ? {
            label: t('toolCallBlock.permissionUserAllowed'),
            className:
              'border-emerald-300/70 bg-emerald-50/80 text-emerald-700 dark:border-emerald-500/35 dark:bg-emerald-500/12 dark:text-emerald-300',
          }
        : {
            label: t('toolCallBlock.permissionUserDenied'),
            className:
              'border-red-300/70 bg-red-50/80 text-red-700 dark:border-red-500/35 dark:bg-red-500/12 dark:text-red-300',
          };
    }
    if (visibleDecision.behavior === 'ask') {
      // While the call waits on the user, the rail header already carries the
      // pending badge and the approval dock shows the risk; a third "review
      // required" chip on the row only repeated them.
      if (isPending) return null;
      return {
        label: `${t('toolCallBlock.permissionReviewRequired')} · ${visibleDecision.risk}`,
        className:
          'border-amber-300/70 bg-amber-50/80 text-amber-800 dark:border-amber-500/35 dark:bg-amber-500/12 dark:text-amber-300',
      };
    }
    if (visibleDecision.behavior === 'deny') {
      return {
        label: `${t('toolCallBlock.permissionDenied')} · ${visibleDecision.risk}`,
        className:
          'border-red-300/70 bg-red-50/80 text-red-700 dark:border-red-500/35 dark:bg-red-500/12 dark:text-red-300',
      };
    }
    if (visibleDecision.source === 'auto_classifier') {
      return {
        label: t('toolCallBlock.permissionAutoAllowed'),
        className:
          'border-sky-300/70 bg-sky-50/80 text-sky-700 dark:border-sky-500/35 dark:bg-sky-500/12 dark:text-sky-300',
      };
    }
    if (visibleDecision.source === 'rule') {
      return {
        label: t('toolCallBlock.permissionRuleAllowed'),
        className:
          'border-emerald-300/70 bg-emerald-50/80 text-emerald-700 dark:border-emerald-500/35 dark:bg-emerald-500/12 dark:text-emerald-300',
      };
    }
    if (shouldShowPolicyAllowedBadge(visibleDecision)) {
      return {
        label: t('toolCallBlock.permissionPolicyAllowed'),
        className:
          'border-neutral-300 bg-neutral-100/80 text-neutral-600 dark:border-zinc-600 dark:bg-zinc-800 dark:text-neutral-300',
      };
    }
    return null;
  })();

  const permissionMetadataLabel = (key: string, fallback: string): string => {
    const label = t(key);
    return label === key ? fallback.replace(/_/g, ' ') : label;
  };

  const permissionSummary = visibleDecision
    ? [
        ...(!decisionBadge ||
        permissionResolution ||
        ['ask', 'deny'].includes(visibleDecision.behavior)
          ? [
              permissionMetadataLabel(
                `toolCallBlock.permissionSources.${visibleDecision.source}`,
                visibleDecision.source
              ),
            ]
          : []),
        ...(!permissionResolution &&
        ['ask', 'deny'].includes(visibleDecision.behavior) &&
        decisionBadge
          ? []
          : [
              `${t('toolCallBlock.permissionRisk')}: ${permissionMetadataLabel(`permissionDock.riskLevels.${visibleDecision.risk}`, visibleDecision.risk)}`,
            ]),
        ...(permissionResolution?.behavior === 'allow'
          ? [
              permissionMetadataLabel(
                `toolCallBlock.permissionScopes.${permissionResolution.scope}`,
                permissionResolution.scope
              ),
            ]
          : []),
        ...(visibleDecision.source !== 'full_access' && confidenceValueLabel
          ? [t('toolCallBlock.permissionConfidenceSummary', { value: confidenceValueLabel })]
          : []),
        ...(visibleDecision.reviewerModel ? [visibleDecision.reviewerModel] : []),
        ...visibleDecision.riskCategories,
      ]
    : [];

  const parsedOutput = React.useMemo<ToolResultEnvelope | null>(() => {
    return parseToolResultEnvelope(output);
  }, [output]);
  // A failed outcome stands on its own: an interrupted call can end with no output.
  const isFailed = toolCallFailed(outcome, output);

  const rendererMetadata = React.useMemo<Record<string, unknown> | undefined>(() => {
    const m = parsedOutput?.metadata;
    return m && typeof m === 'object' && !Array.isArray(m)
      ? (m as Record<string, unknown>)
      : undefined;
  }, [parsedOutput]);

  const parsedToolArgs = React.useMemo<Record<string, unknown> | null>(() => {
    if (!toolArgs) return null;
    try {
      const parsed = JSON.parse(toolArgs);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return null;
      }
      return parsed as Record<string, unknown>;
    } catch {
      return null;
    }
  }, [toolArgs]);

  // A pill is read at three moments and wants a different verb form at each: a
  // proposal awaiting approval ("RUN npm test"), a call in flight ("RUNNING npm
  // test"), a finished one ("RAN npm test"). A call with neither output nor a
  // live stream never ran, so it stays a proposal.
  const tense: ToolTense =
    isPending || isDenied
      ? 'imperative'
      : isFailed
        ? 'failed'
        : isStreaming
          ? 'active'
          : hasOutput
            ? 'past'
            : 'imperative';

  // Headline for the collapsed pill: an action verb plus the tool's own
  // arguments ("READ ToolCallBlock.tsx") instead of just the tool name.
  const toolResultMessage = typeof parsedOutput?.message === 'string' ? parsedOutput.message : null;
  const summary = React.useMemo(
    () => getToolSummary(toolName, parsedToolArgs, t, tense, toolResultMessage ?? output),
    [toolName, parsedToolArgs, t, tense, toolResultMessage, output]
  );

  // The file name in the header opens the file preview for file tools, so
  // checking a file the agent touched no longer means expanding the block.
  const openFile = useOpenFile();
  const openableFilePath =
    openFile && FILE_PREVIEW_TOOLS.has(canonicalToolName) && !isDenied
      ? fileToolPath(parsedToolArgs, rendererMetadata) || null
      : null;

  // Regent's dispatch and re-route name the session they reached, so the
  // header links to it like a file tool links its file.
  const openChat = useOpenChat();
  const linkedChat = React.useMemo(
    () => (openChat && !isFailed ? linkedChatFor(toolName, rendererMetadata) : null),
    [openChat, isFailed, toolName, rendererMetadata]
  );
  const headerDetail = linkedChat?.title
    ? canonicalToolName === 'mailbox' && summary.detail
      ? `${summary.detail} → ${linkedChat.title}`
      : linkedChat.title
    : summary.detail;

  const { addedLines, removedLines } = React.useMemo(() => {
    const none = { addedLines: 0, removedLines: 0 };
    if (toolName !== 'edit_file' && toolName !== 'write_file') return none;
    const fromBackend = metadataLineCounts(rendererMetadata);
    if (fromBackend) return fromBackend;

    const original =
      typeof rendererMetadata?.old_content === 'string'
        ? rendererMetadata.old_content
        : typeof parsedToolArgs?.old_string === 'string'
          ? parsedToolArgs.old_string
          : '';
    const modified =
      typeof rendererMetadata?.new_content === 'string'
        ? rendererMetadata.new_content
        : typeof parsedToolArgs?.new_string === 'string'
          ? parsedToolArgs.new_string
          : typeof parsedToolArgs?.content === 'string'
            ? parsedToolArgs.content
            : '';
    if (!original && !modified) return none;
    return countChangedLines(original, modified) ?? none;
  }, [toolName, parsedToolArgs, rendererMetadata]);

  const displayToolArgs = React.useMemo(() => formatToolArgsForDisplay(toolArgs), [toolArgs]);

  const descriptionText = (() => {
    const raw = parsedToolArgs?.description;
    if (typeof raw !== 'string') return '';
    return raw.trim().replace(/\s+/g, ' ');
  })();

  const permissionActions = React.useMemo<PermissionAction[]>(() => {
    return permission?.actions ?? [];
  }, [permission]);

  const selectPermissionAction = (action: PermissionAction) => {
    if (action.behavior === 'deny') {
      onDeny?.(action.id, rejectFeedback.trim() || undefined);
      return;
    }
    onApprove?.(
      action.scope === 'session' || action.scope === 'global' ? action.scope : null,
      action.id
    );
  };

  const permissionActionLabel = (action: PermissionAction): string => {
    const knownLabels: Record<string, string> = {
      allow_once: t('toolCallBlock.permissionActions.allowOnce'),
      allow_session: isShellCommand
        ? t('toolCallBlock.permissionActions.allowCommandSession')
        : t('toolCallBlock.permissionActions.allowSession'),
      allow_global: isShellCommand
        ? t('toolCallBlock.permissionActions.allowCommandGlobal')
        : t('toolCallBlock.permissionActions.allowGlobal'),
      reject: t('toolCallBlock.permissionActions.reject'),
    };
    return knownLabels[action.id] || action.label;
  };

  const persistentActionExplanations = permissionActions.flatMap((action) => {
    const update = action.permissionUpdates?.find((item) => item.type === 'add_rule');
    if (!update) return [];
    const matcher = update.payload.matcher;
    const matcherObject =
      matcher && typeof matcher === 'object' && !Array.isArray(matcher)
        ? (matcher as Record<string, unknown>)
        : {};
    const destination =
      update.destination === 'global'
        ? t('toolCallBlock.ruleScopeGlobal')
        : t('toolCallBlock.ruleScopeSession');
    if (matcherObject.type === 'exact_input') {
      const value = matcherObject.value;
      const valueObject =
        value && typeof value === 'object' && !Array.isArray(value)
          ? (value as Record<string, unknown>)
          : {};
      if (typeof valueObject.site === 'string') {
        return [
          t('toolCallBlock.ruleExplanationSite', {
            action: permissionActionLabel(action),
            scope: destination,
            site: valueObject.site,
          }),
        ];
      }
      const rawCommand = String(valueObject.command || '');
      const compact = rawCommand.trim().replace(/\s+/g, ' ');
      const command = compact.length > 120 ? `${compact.slice(0, 117)}...` : compact;
      return [
        t('toolCallBlock.ruleExplanationCommand', {
          action: permissionActionLabel(action),
          scope: destination,
          command,
        }),
      ];
    }
    if (matcherObject.type === 'all') {
      return [
        t('toolCallBlock.ruleExplanationTool', {
          action: permissionActionLabel(action),
          scope: destination,
          tool: displayName,
        }),
      ];
    }
    return [
      t('toolCallBlock.ruleExplanationGeneric', {
        action: permissionActionLabel(action),
        scope: destination,
      }),
    ];
  });

  const railImagePaths =
    inActivityRail &&
    output &&
    parsedOutput?.success !== false &&
    (toolName === 'analyze_visual' ||
      toolName === 'analyze_image' ||
      ((toolName === 'generate_image' || toolName === 'edit_image') &&
        parsedOutput?.success === true))
      ? getMediaToolPaths({
          toolName,
          parsedArgs: parsedToolArgs,
          metadata: rendererMetadata,
        }).filter((path) => !/\.(mp4|mov|webm|avi|mkv)$/i.test(path))
      : [];

  const isRunningSurface = isStreaming && !hasOutput && !(isPending && inActivityRail);
  const runningKind = pickToolRunningSurface(toolName);
  const typesCommand = isRunningSurface && runningKind === 'command';

  const headerClassName = [
    'group/tool-header hover-tint-text items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-bold uppercase tracking-wide rounded-xs transition-colors select-none max-w-full min-w-0',
    inActivityRail || isRunningSurface ? 'flex w-full' : 'inline-flex',
    hasDetails ? 'cursor-pointer hover:bg-neutral-100 dark:hover:bg-zinc-700' : 'cursor-default',
    expanded
      ? 'bg-neutral-100 dark:bg-zinc-700 text-brutal-black dark:text-white'
      : 'bg-transparent text-neutral-500 dark:text-neutral-400 hover:text-brutal-black dark:hover:text-white',
    isPending && inActivityRail
      ? 'tool-call-header-pending'
      : isRunningSurface
        ? `${runningSurfaceClass(runningKind)} text-neutral-900! dark:text-neutral-100! border border-neutral-300! dark:border-zinc-600! bg-neutral-50/80 dark:bg-zinc-800/70 shadow-none! dark:shadow-none!`
        : 'border border-transparent',
  ].join(' ');

  const approveButtonClass = inActivityRail
    ? 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-neutral-900 text-white dark:bg-zinc-100 dark:text-zinc-900 border border-neutral-900 dark:border-zinc-200 rounded-xs hover:bg-neutral-800 dark:hover:bg-white transition-colors'
    : 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-emerald-50 text-emerald-800 border border-emerald-400/70 rounded-xs hover:bg-emerald-100 transition-colors';
  const rememberSessionButtonClass = inActivityRail
    ? 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-white dark:bg-zinc-900 text-neutral-800 dark:text-neutral-200 border border-neutral-300 dark:border-zinc-600 rounded-xs hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 transition-colors'
    : 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-sky-50 text-sky-800 border border-sky-300/80 rounded-xs hover:bg-sky-100 transition-colors';
  const rememberGlobalButtonClass = inActivityRail
    ? 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-white dark:bg-zinc-900 text-neutral-800 dark:text-neutral-200 border border-neutral-300 dark:border-zinc-600 rounded-xs hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 transition-colors'
    : 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-violet-50 text-violet-800 border border-violet-300/80 rounded-xs hover:bg-violet-100 transition-colors';
  const denyButtonClass = inActivityRail
    ? 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-white dark:bg-zinc-900 text-red-700 dark:text-red-300 border border-red-300/80 dark:border-red-500/45 rounded-xs hover:bg-red-50 dark:hover:bg-red-950/30 transition-colors'
    : 'inline-flex items-center gap-1 px-3 py-1.5 text-[11px] font-sans font-semibold bg-red-50 text-red-700 border border-red-300/80 rounded-xs hover:bg-red-100 transition-colors';

  return (
    <div
      ref={rootRef}
      className={`${inActivityRail ? 'my-0' : 'my-1.5'} min-w-0 w-full overflow-x-hidden`}
    >
      <div
        className={inActivityRail ? 'flex min-w-0 items-center justify-between gap-3' : undefined}
      >
        {/* Compact pill header */}
        {/* Header is a div (not button) so the inline auto-approve badge button
          below is valid HTML — a <button> cannot nest inside a <button>. */}
        <div
          role="button"
          tabIndex={hasDetails ? 0 : -1}
          aria-expanded={hasDetails ? expanded : undefined}
          onClick={() => {
            if (!hasDetails) return;
            userToggledRef.current = true;
            setExpanded(!expanded);
          }}
          onKeyDown={(e) => {
            if (isImeComposing(e)) return;
            if (!hasDetails) return;
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              userToggledRef.current = true;
              setExpanded(!expanded);
            }
          }}
          className={headerClassName}
          style={
            typesCommand
              ? commandTypingStyle(`${summary.verb} ${headerDetail ?? ''}`.trim())
              : undefined
          }
          title={summary.title ?? undefined}
        >
          {/* Icon */}
          <ToolGroupIcon
            toolName={toolName}
            approvalState={approvalState}
            isStreaming={isStreaming}
            hasOutput={hasOutput}
          />

          {/* Action verb + argument detail (e.g. READ ToolCallBlock.tsx) */}
          {/* The verb can be a whole sentence for a described command, so it has
            to be able to give ground — it used to be shrink-0 and by itself
            overflowed the rail. The detail yields first (shrink-[3]) so the
            action stays readable longest. */}
          <span className={`flex min-w-0 items-center gap-1.5${typesCommand ? ' rs-type' : ''}`}>
            <span className="truncate min-w-0">{summary.verb}</span>
            {headerDetail &&
              (linkedChat ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    void openChat?.(linkedChat.id);
                  }}
                  onKeyDown={(e) => e.stopPropagation()}
                  title={`${t('toolCallBlock.openChat')} · ${linkedChat.title ?? linkedChat.id}`}
                  className="truncate min-w-0 shrink-3 max-w-[320px] cursor-pointer text-left font-normal normal-case tracking-normal opacity-80 decoration-1 underline-offset-2 hover:underline hover:opacity-100"
                >
                  {headerDetail}
                </button>
              ) : openableFilePath ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    openFile?.(
                      openableFilePath,
                      openableFilePath.split(/[/\\]/).filter(Boolean).pop() ?? openableFilePath,
                      e.shiftKey
                    );
                  }}
                  onKeyDown={(e) => e.stopPropagation()}
                  title={`${t('toolCallBlock.openInPreview')} · ${openableFilePath}`}
                  className="inline-flex min-w-0 shrink-3 max-w-[320px] cursor-pointer text-left font-normal normal-case tracking-normal opacity-80 decoration-1 underline-offset-2 hover:underline hover:opacity-100 overflow-hidden"
                >
                  <MiddleTruncateText text={headerDetail} />
                </button>
              ) : (
                <MiddleTruncateText
                  text={headerDetail}
                  disabled={typesCommand}
                  className="shrink-3 max-w-[320px] font-normal normal-case tracking-normal opacity-80"
                />
              ))}

            {/* Diff lines if available */}
            {(addedLines > 0 || removedLines > 0) && (
              <span className="flex items-center gap-1.5 opacity-90 text-[10px] ml-1 shrink-0 font-bold">
                {addedLines > 0 && (
                  <span className="text-green-600 dark:text-green-400">+{addedLines}</span>
                )}
                {removedLines > 0 && (
                  <span className="text-red-600 dark:text-red-400">-{removedLines}</span>
                )}
              </span>
            )}
          </span>
          {isRunningSurface && <RunningEffect kind={runningKind} />}

          <span className="contents">
            {/* Status badges */}
            {isPending && (
              <span className="flex items-center gap-0.5 shrink-0">
                <span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" />
              </span>
            )}
            {!isPending && !isDenied && isFailed && (
              <span
                className="flex items-center gap-0.5 shrink-0"
                aria-label={t('toolCallBlock.failed')}
              >
                <svg
                  className="w-2.5 h-2.5 text-red-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 6l12 12M18 6L6 18" />
                </svg>
              </span>
            )}
            {hasOutput && !isStreaming && !isPending && !isDenied && !isFailed && (
              <span className="flex items-center gap-0.5 shrink-0">
                <svg
                  className="w-2.5 h-2.5 text-green-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                </svg>
              </span>
            )}
            {isDenied && !decisionBadge && (
              <span className="text-[10px] text-red-500 font-bold shrink-0">DENIED</span>
            )}
          </span>
          <span className="contents">
            {/* Stays in the header in both states. It used to be collapsed-only and
            re-rendered inside the permission panel below, so expanding read as
            the badge teleporting diagonally down the block while the body was
            still animating open. One home, no motion. */}
            {decisionBadge && (
              <span
                // Not shrink-0 like the icon badges: the needs-review and denied
                // badges carry a sentence ("Review required · high"), so on a narrow
                // row one went on pushing past the rail's hidden overflow and was
                // cut off mid-word with no way to read it. Let it give ground and
                // ellipsise instead.
                title={decisionBadge.label}
                className={`rounded-xs border px-1.5 py-0.5 font-sans text-[10px] font-medium normal-case tracking-normal min-w-0 max-w-[40%] shrink-2 truncate ${decisionBadge.className}`}
              >
                {decisionBadge.label}
              </span>
            )}

            {/* Auto-approval badge */}
            {isAutoApproved && !isPending && !isDenied && (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onRemovePolicy?.(toolName);
                }}
                className="flex items-center gap-1 px-1.5 py-0.5 bg-blue-50 border border-blue-600 rounded-xs hover:bg-blue-100 transition-colors shrink-0"
                title="This tool is auto-approved. Click to remove."
              >
                <svg
                  className="w-2.5 h-2.5 text-blue-700"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
                  />
                </svg>
                <span className="text-[9px] font-bold text-blue-700 uppercase">Auto</span>
                <svg
                  className="w-2 h-2 text-blue-600"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={3}
                >
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            )}
          </span>
          <span className="contents">
            {/* Expand/collapse chevron */}
            {hasDetails && !inActivityRail && (
              <DisclosureChevron
                expanded={expanded}
                className="w-3 h-3 text-neutral-400 transition-transform duration-200"
              />
            )}
            {hasDetails && inActivityRail && (
              <DisclosureChevron
                expanded={expanded}
                className="w-3 h-3 text-neutral-400 opacity-0 transition-all duration-150 group-hover/tool-header:opacity-100"
              />
            )}
          </span>
        </div>

        {!expanded && railImagePaths.length > 0 && <RailImageThumbnails paths={railImagePaths} />}
      </div>

      {/* Expandable content */}
      <div
        className={`
        grid transition-[grid-template-rows] duration-200 ease-out overflow-hidden w-full
        ${expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}
      `}
      >
        <div className="overflow-hidden min-h-0 min-w-0 w-full">
          {bodyMounted && (
            <div
              className={`${inActivityRail ? 'ml-0 pl-0 pr-0 border-l-0' : 'ml-2 pl-3 pr-2 border-l-2 border-neutral-200 dark:border-zinc-700'} mt-1 mb-2 space-y-3 min-w-0 overflow-x-hidden`}
            >
              {visibleDecision && (
                <div
                  role="note"
                  aria-label={t('toolCallBlock.permissionDecisionTitle')}
                  className="min-w-0 space-y-2 text-[11px] leading-relaxed"
                >
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    {permissionSummary.map((item, index) => (
                      <span
                        key={`${index}-${item}`}
                        className={`inline-flex max-w-full items-center gap-1.5 rounded-xs border px-1.5 py-0.5 text-[10px] font-medium leading-4 ${
                          item.startsWith(`${t('toolCallBlock.permissionRisk')}:`)
                            ? visibleDecision.risk === 'high' || visibleDecision.risk === 'critical'
                              ? 'border-red-200 bg-red-50 text-red-700 dark:border-red-400/20 dark:bg-red-400/10 dark:text-red-300'
                              : visibleDecision.risk === 'medium'
                                ? 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-200'
                                : 'border-neutral-200 bg-neutral-100 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-300'
                            : 'border-neutral-200 bg-neutral-100 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-300'
                        }`}
                      >
                        <span className="min-w-0 wrap-break-word wrap-anywhere">{item}</span>
                      </span>
                    ))}
                  </div>
                  {visibleDecision.reason && (
                    <p className="m-0 wrap-break-word text-neutral-600 dark:text-neutral-400 wrap-anywhere">
                      {visibleDecision.reason}
                    </p>
                  )}
                </div>
              )}
              {/* Arguments or Running status */}
              {(toolArgs || (isStreaming && !output)) &&
                !(OutputRenderer && hasOutput && !ArgsRenderer) && (
                  <div className="min-w-0 w-full overflow-hidden">
                    <div className="text-[10px] font-mono font-bold text-neutral-400 dark:text-neutral-500 uppercase mb-1.5 flex items-center gap-2 tracking-wide">
                      {isStreaming && !output ? (
                        <>
                          <span className="text-brutal-black dark:text-neutral-300 animate-pulse">
                            {isPending ? 'Approval needed' : `Running ${displayName}...`}
                          </span>
                          {!isPending && (
                            <div className="h-[2px] flex-1 bg-neutral-100 dark:bg-zinc-700 overflow-hidden rounded-full">
                              <div className="h-full bg-brutal-black dark:bg-neutral-400 w-1/3 animate-neo-scan" />
                            </div>
                          )}
                        </>
                      ) : (
                        t('toolCallBlock.arguments')
                      )}
                    </div>
                    {toolArgs &&
                      (ArgsRenderer ? (
                        <ArgsRenderer
                          toolName={toolName}
                          parsedArgs={parsedToolArgs}
                          metadata={rendererMetadata}
                          toolCallId={toolCallId}
                        />
                      ) : OutputRenderer ? (
                        <OutputRenderer
                          toolName={toolName}
                          parsedArgs={parsedToolArgs}
                          metadata={rendererMetadata}
                        />
                      ) : (
                        <div
                          className="max-h-[260px] overflow-y-auto scrollbar-thin w-full"
                          style={{ overflowX: 'hidden' }}
                        >
                          <ToolArgsRenderer
                            toolName={toolName}
                            parsedArgs={parsedToolArgs}
                            raw={displayToolArgs}
                          />
                        </div>
                      ))}
                  </div>
                )}

              {isPending && descriptionText && (
                <div
                  className={`${inActivityRail ? 'border-neutral-200 dark:border-zinc-700 bg-neutral-50/80 dark:bg-zinc-800/50 text-neutral-800 dark:text-neutral-200' : 'border-amber-300 bg-amber-50/70 text-amber-900 dark:border-amber-500/35 dark:bg-amber-500/10 dark:text-amber-200'} w-full min-w-0 rounded-xs border border-solid px-2.5 py-2 overflow-hidden`}
                >
                  <div
                    className={`${inActivityRail ? 'text-neutral-500 dark:text-neutral-400' : 'text-amber-700 dark:text-amber-300'} text-[10px] font-mono font-semibold uppercase tracking-wide`}
                  >
                    Requested Action
                  </div>
                  <div className="mt-1 text-[12px] leading-relaxed wrap-break-word whitespace-pre-wrap">
                    {descriptionText}
                  </div>
                </div>
              )}

              {/* Approval buttons — shown when tool is waiting for user decision */}
              {isPending && onApprove && onDeny && (
                <>
                  {permissionActions.some((action) => action.feedbackKind === 'reject') && (
                    <textarea
                      value={rejectFeedback}
                      onChange={(event) => setRejectFeedback(event.target.value)}
                      rows={2}
                      placeholder={t('toolCallBlock.permissionRejectPlaceholder')}
                      className="w-full resize-y rounded-xs border border-neutral-300 bg-white px-2 py-1.5 text-[11px] text-neutral-800 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-neutral-200"
                    />
                  )}
                  {permissionActions.length === 0 && (
                    <div className="text-[11px] text-red-600 dark:text-red-300">
                      {t('toolCallBlock.permissionContractUnavailable')}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-2 py-2">
                    {permissionActions.map((action) => (
                      <button
                        key={action.id}
                        onClick={() => selectPermissionAction(action)}
                        className={
                          action.behavior === 'deny'
                            ? denyButtonClass
                            : action.scope === 'session'
                              ? rememberSessionButtonClass
                              : action.scope === 'global'
                                ? rememberGlobalButtonClass
                                : approveButtonClass
                        }
                      >
                        {permissionActionLabel(action)}
                      </button>
                    ))}
                  </div>
                  {persistentActionExplanations.length > 0 && (
                    <div className="space-y-1 text-[10px] text-neutral-500 leading-tight min-w-0 w-full overflow-hidden">
                      {persistentActionExplanations.map((explanation) => (
                        <div key={explanation} className="wrap-break-word">
                          {explanation}
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}

              {/* Output section */}
              {output && (
                <div className="min-w-0 w-full overflow-hidden mt-2">
                  <div className="text-[10px] flex items-center justify-between font-mono font-bold text-neutral-400 dark:text-neutral-500 uppercase mb-1.5 tracking-wide">
                    <span>{t('toolCallBlock.output')}</span>
                  </div>
                  {OutputRenderer ? (
                    <OutputRenderer
                      toolName={toolName}
                      parsedArgs={parsedToolArgs}
                      metadata={rendererMetadata}
                      output={toolResultMessage ?? output}
                    />
                  ) : (
                    <div
                      className="max-h-[320px] overflow-y-auto scrollbar-thin w-full rounded-xs bg-neutral-50/70 dark:bg-zinc-800/40 px-2.5 py-2"
                      style={{ overflowX: 'hidden' }}
                    >
                      {canonicalToolName === 'web_search' ? (
                        <WebSearchRenderer output={output} />
                      ) : canonicalToolName === 'webpage_fetch' || toolResultMessage ? (
                        <div className="tool-result-markdown text-[13px] leading-6 text-neutral-700 dark:text-neutral-300 wrap-break-word">
                          <MarkdownRenderer content={toolResultMessage ?? output} />
                        </div>
                      ) : toolName.includes('search') || toolName.includes('web') ? (
                        <WebSearchRenderer output={output} />
                      ) : (
                        <pre className="tool-call-pre font-mono text-[12px] leading-5 text-neutral-600 dark:text-neutral-300 w-full m-0">
                          {output}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

/**
 * A streaming turn re-renders on every token, and its activity rail can hold
 * dozens of settled tool blocks whose props never change again. Each one runs a
 * JSON parse and an LCS diff on render, so skipping them is what keeps the page
 * responsive while the agent works.
 */
export const ToolCallBlock = React.memo(ToolCallBlockComponent);
