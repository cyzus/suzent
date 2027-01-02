import { isQuietReply } from '../../lib/quietReply';
import { readRegentDelivery, regentDisplayParts } from '../../lib/regentConversation';
import presentation from '../../../../packages/presentation/tokens.json';
import React, { useState, useEffect, useMemo } from 'react';
import type { Message } from '../../types/api';
import type { AGUIPart, ApprovalRememberScope } from '../../hooks/useAGUI';
import {
  splitAssistantContent,
  ContentBlock,
  formatMessageTime,
  hasStreamedOutput,
} from '../../lib/chatUtils';
import { ThinkingAnimation } from './ThinkingAnimation';
import { TurnMemoriesButton } from './TurnMemories';
import { MarkdownRenderer } from './MarkdownRenderer';
import {
  ImageResultGallery,
  SentFiles,
  hasVisualMediaResults,
  getRailImagePaths,
} from './ImageResultGallery';
import { ImageWithFallback } from './ImageWithFallback';
import { ToolCallBlock } from './ToolCallBlock';
import { toolCallFailed } from './toolSummary';
import { parseSubAgentArgs, SubAgentCallBlock, SubAgentRailItem } from './SubAgentCallBlock';
import { parseSubAgentResult } from './subAgentResult';
import { AcpPermissionPrompt } from './AcpPermissionPrompt';
import { AcpAgentIcon } from '../AcpAgentIcon';
import { RegentStage } from '../regent/RegentStage';
import { SuzentBotMark } from './SuzentBotMark';
import { DispatchReference } from './StatusMessages';
import { SubAgentReference } from './SubAgentReference';
import { linkedChatsFromTools } from './chatToolLink';
import { AcpSessionResetNotice } from './AcpSessionResetNotice';
import { ModelRecoveryNotice } from './ModelRecoveryNotice';
import { IncomingMessage } from './IncomingMessage';
import type { RestartHistory } from '../../lib/messageRenderPlan';
import { parseTrigger } from '../../lib/triggerRows';
import { splitLeadingTriggers } from '../../lib/streamingDrafts';
import type { SubAgentStatus } from './SubAgentCallBlock';
import { CopyButton } from './CopyButton';
import { MessageActionMenu } from './MessageActionMenu';
import { copyMessageText, openOwnedMenu, type MessageMenuAction } from './messageMenuActions';
import { InlineSurface } from '../a2ui/InlineSurface';
import type { A2UISurface } from '../../types/a2ui';
import { StaticContent, StepPills, StreamingContent, ToolSequenceGroup } from './AssistantContent';
import {
  CitationProvider,
  SourcesPanel,
  formatTextWithCitationReferences,
  type CitationSourcesMap,
} from './Citations';
import type { CitationSource } from '../../lib/streamEvents';
import {
  ActivityRail,
  ApprovalPauseNote,
  TurnActivity,
  getApprovalPause,
  getFinalContentStart,
  ActivityRailItem,
  ReasoningRailItem,
  buildAguiActivityChunks,
  countActivityItems,
  getAguiActivityLabel,
  getLegacyActivityLabel,
  getReasoningHeader,
  groupActivityChunks,
  hasAguiPendingApproval,
  hasAguiUserResolution,
  hasLegacyPendingApproval,
} from './ActivityRail';
import { useTypewriter } from '../../hooks/useTypewriter';
import { useI18n } from '../../i18n';
import {
  getProviderInitials,
  getProviderVisualForModel,
  normalizeProviderLogoUrl,
} from '../../lib/providerVisuals';

/**
 * One prose block of an assistant turn.
 *
 * While the block is the live one its text is revealed at a steady rate rather
 * than in the uneven bursts the stream delivers.
 */
const AssistantTextChunk: React.FC<{
  text: string;
  isStreaming: boolean;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
}> = ({ text, isStreaming, onFileClick }) => {
  const revealedText = useTypewriter(text, isStreaming);

  return (
    <div className="relative px-1 py-1 text-brutal-black dark:text-neutral-100">
      <div className="space-y-4">
        <MarkdownRenderer
          content={revealedText}
          onFileClick={onFileClick}
          isStreaming={isStreaming}
          caret={isStreaming}
        />
      </div>
    </div>
  );
};

/** Index of the turn's last activity group — the only one that can be live. */
function findLastActivityGroupIndex(groups: Array<{ type: string }>): number {
  for (let i = groups.length - 1; i >= 0; i -= 1) {
    if (groups[i].type === 'activity') return i;
  }
  return -1;
}

interface AssistantMessageProps {
  conversational?: boolean;
  /** Regent's own turns: borderless prose; only the latest turn displays the animated Regent mark. */
  regent?: boolean;
  /** Whether to show Regent's animated mark on this turn (defaults to latest / streaming turn). */
  showRegentIdentity?: boolean;
  /** When false, streaming Regent turns won't swallow uppercase 'H'/'HE' prefixes that could start HEARTBEAT_OK. */
  suppressQuietPrefix?: boolean;
  message: Message;
  restartHistory?: RestartHistory;
  /** Wall-clock seconds the agent worked on this message's whole turn. */
  workedDurationSeconds?: number;
  messageIndex: number;
  isStreaming: boolean;
  isLastMessage: boolean;
  refreshing?: boolean;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  /** Streaming usage data */
  usage?: unknown;
  /** When provided, renders from AG-UI streaming parts instead of legacy HTML parsing */
  aguiParts?: AGUIPart[];
  /** Wall-clock start time (ms) of the active stream, so the activity timer resumes across reconnects */
  streamStartedAtMs?: number;
  /** HITL approval handler: (approvalId, toolCallId, approved, remember?, toolName?) */
  onToolApproval?: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string,
    actionId?: string,
    feedback?: string
  ) => void;
  /** Tool approval policy for showing auto-approval badges */
  toolApprovalPolicy?: Record<string, string>;
  /** Callback to remove a tool from auto-approval */
  onRemoveApprovalPolicy?: (toolName: string) => void;
  /** Handler for inline A2UI button actions */
  onInlineAction?: (surfaceId: string, action: string, context: Record<string, unknown>) => void;
  /** The user has written since this message, so its question forms are answered. */
  repliedTo?: boolean;
  resumedAfterRestart?: boolean;
  /** Sub-agent task state map: taskId -> status (driven by SSE events) */
  subAgentTasks?: Record<
    string,
    { status: SubAgentStatus; resultSummary?: string; error?: string }
  >;
  /** Open the given sub-agent's chat beside this one */
  onOpenSubAgentSidebar?: (taskId: string) => void;
  /** Stop a running sub-agent */
  onStopSubAgent?: (taskId: string) => void;
  /** Force web context to open right sidebar with specific context */
  onForceWebContext?: (contextId: string) => void;
  /** Retry handler — re-runs the last user message from this point */
  onRetry?: () => void;
  /** Fork the conversation immediately after this assistant message. */
  onFork?: () => void;
  /** True while this specific message is currently being forked. */
  isForking?: boolean;
  /** Chat-wide citation sources (all turns), so inline badges resolve cross-turn ids. */
  chatCitationSources?: CitationSourcesMap;
  /** Chat config model fallback for older messages without per-message metadata. */
  fallbackModel?: string;
  /** What this reply answers, shown above the badge. */
  replyContext?: React.ReactNode;
}

// Names that should be filtered out from tool call display
const IGNORED_TOOL_NAMES = presentation.ignoredToolNames;

function isIgnoredToolCall(block: ContentBlock): boolean {
  if (block.type !== 'toolCall') return false;
  const name = (block.toolName || '').toLowerCase();
  return IGNORED_TOOL_NAMES.includes(name);
}

/** Regex to detect raw final_answer(...) calls that leaked into content */
const FINAL_ANSWER_CALL_RE = /^\s*final_answer\s*\([\s\S]*\)\s*$/;

function filterBlocks(blocks: ContentBlock[]): ContentBlock[] {
  return blocks
    .filter((b) => !isIgnoredToolCall(b))
    .filter((b) => {
      // Strip markdown blocks that are just raw final_answer(...) calls
      if (b.type === 'markdown' && FINAL_ANSWER_CALL_RE.test(b.content.trim())) return false;
      // Strip code blocks that only call final_answer
      if (b.type === 'code' && /^\s*final_answer\s*\(/i.test(b.content.trim())) return false;
      return true;
    });
}

/** Check if a message consists only of toolCall/codeStep blocks (no real prose/code content) */
const AGUIPartsContent: React.FC<{
  parts: AGUIPart[];
  restartHistory?: RestartHistory;
  inlineHistory?: boolean;
  conversational?: boolean;
  regent?: boolean;
  showSuzentBot?: boolean;
  identity?: React.ReactNode;
  messageIndex: number;
  workedDurationSeconds?: number;
  streamStartedAtMs?: number;
  isStreaming?: boolean;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  onToolApproval?: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string,
    actionId?: string,
    feedback?: string
  ) => void;
  toolApprovalPolicy?: Record<string, string>;
  onRemoveApprovalPolicy?: (toolName: string) => void;
  onInlineAction?: (surfaceId: string, action: string, context: Record<string, unknown>) => void;
  /** The user has written since this message, so its question forms are answered. */
  repliedTo?: boolean;
  resumedAfterRestart?: boolean;
  subAgentTasks?: Record<
    string,
    { status: SubAgentStatus; resultSummary?: string; error?: string }
  >;
  onOpenSubAgentSidebar?: (taskId: string) => void;
  onStopSubAgent?: (taskId: string) => void;
  onForceWebContext?: (contextId: string) => void;
}> = ({
  parts,
  restartHistory,
  inlineHistory,
  conversational = false,
  regent = false,
  showSuzentBot = false,
  identity,
  workedDurationSeconds,
  streamStartedAtMs,
  isStreaming,
  onFileClick,
  onToolApproval,
  toolApprovalPolicy,
  onRemoveApprovalPolicy,
  onInlineAction,
  repliedTo = false,
  resumedAfterRestart = false,
  subAgentTasks,
  onOpenSubAgentSidebar,
  onStopSubAgent,
  onForceWebContext,
}) => {
  // Merged, cleaned up and grouped for display. Parts that render nothing --
  // the empty text shell the stream opens per assistant step above all -- are
  // dropped there, so an invisible part cannot split the activity rail.
  const chunks = useMemo(
    () =>
      buildAguiActivityChunks(parts).flatMap((chunk) =>
        chunk.type === 'tool' ? chunk.items.map((item) => ({ ...chunk, items: [item] })) : [chunk]
      ),
    [parts]
  );

  const renderGroups = groupActivityChunks(
    chunks,
    (chunk) => chunk.type === 'tool' || chunk.type === 'reasoning',
    (chunk) => chunk.type === 'tool' && hasVisualMediaResults(chunk.items)
  );
  // Only the turn's final rail is live. Earlier ones are finished work: they
  // must not animate, and must not each start their own worked-for clock.
  const seenRailImages = new Set<string>();
  const currentActivityGroupIndex = findLastActivityGroupIndex(renderGroups);
  // Once the user has written since, an approval left open here is stale.
  const showsPending = Boolean(isStreaming) || (!repliedTo && !resumedAfterRestart);
  const finalStart = getFinalContentStart(renderGroups);
  const pendingIndices = isStreaming
    ? []
    : renderGroups.flatMap((group, index) =>
        showsPending &&
        index < finalStart &&
        group.type === 'activity' &&
        hasAguiPendingApproval(group.chunks)
          ? [index]
          : []
      );

  return (
    <TurnActivity
      inlineHistory={inlineHistory}
      previousSeconds={restartHistory?.seconds}
      previousWork={
        restartHistory && (
          <AGUIPartsContent
            parts={restartHistory.parts}
            messageIndex={restartHistory.messageIndex}
            inlineHistory
            resumedAfterRestart
            onFileClick={onFileClick}
            subAgentTasks={subAgentTasks}
            onOpenSubAgentSidebar={onOpenSubAgentSidebar}
          />
        )
      }
      identity={identity}
      regent={regent}
      finalStart={finalStart}
      persistentIndices={renderGroups
        .flatMap((group, index) =>
          group.type === 'single' &&
          (group.chunk.type === 'a2ui' || (conversational && group.chunk.type === 'text'))
            ? [index]
            : []
        )
        .concat(pendingIndices)}
      approvalPending={pendingIndices.length > 0}
      isStreaming={Boolean(isStreaming)}
      durationSeconds={workedDurationSeconds}
      startedAtMs={streamStartedAtMs}
    >
      {renderGroups.map((group, gi) => {
        if (group.type === 'activity') {
          const isCurrentGroup = Boolean(isStreaming) && gi === currentActivityGroupIndex;
          return (
            <React.Fragment key={`activity-${gi}`}>
              <ActivityRail
                imagePaths={getRailImagePaths(
                  group.chunks.flatMap(({ chunk }) => (chunk.type === 'tool' ? chunk.items : [])),
                  seenRailImages
                )}
                itemCount={countActivityItems(group.chunks)}
                summaryTools={group.chunks.flatMap(({ chunk }) =>
                  chunk.type === 'tool'
                    ? chunk.items.map((part) => ({
                        toolName: part.toolName,
                        toolCallId: part.toolCallId,
                        output: part.output,
                        args: part.args,
                        running: Boolean(isStreaming && !part.output && part.state !== 'completed'),
                        failed: part.state === 'error' || toolCallFailed(part.outcome, part.output),
                      }))
                    : []
                )}
                defaultExpanded={
                  (showsPending && hasAguiPendingApproval(group.chunks)) ||
                  (isCurrentGroup && hasAguiUserResolution(group.chunks))
                }
                isActive={Boolean(isStreaming)}
                isCurrent={isCurrentGroup}
                isThinking={
                  group.chunks.at(-1)?.chunk.type === 'reasoning' &&
                  group.chunks.at(-1)?.index === chunks.length - 1
                }
                hasPending={showsPending && hasAguiPendingApproval(group.chunks)}
                currentLabel={getAguiActivityLabel(group.chunks, isCurrentGroup)}
                showSuzentBot={showSuzentBot}
              >
                {group.chunks.map(({ chunk, index: ci }) => {
                  if (chunk.type === 'reasoning') {
                    const reasoningText = chunk.items.map((p) => p.text || '').join('');
                    if (!reasoningText.trim()) return null;
                    const isChunkStreaming = isStreaming && ci === chunks.length - 1;
                    return (
                      <ReasoningRailItem
                        key={`reasoning-${ci}`}
                        text={reasoningText}
                        isStreaming={isChunkStreaming}
                        onFileClick={onFileClick}
                      />
                    );
                  }

                  const tools = chunk.items.map((tp, ti) => {
                    // A historical approval snapshot without an actionable ID is
                    // unresolved/stale, not proof that the user denied the call.
                    const isActionablyPending =
                      tp.state === 'approval-requested' &&
                      !tp.output &&
                      !!tp.approvalId &&
                      !!isStreaming;
                    const approvalState = isActionablyPending
                      ? ('pending' as const)
                      : tp.state === 'error'
                        ? ('denied' as const)
                        : undefined;

                    return {
                      toolCallId: tp.toolCallId || `tool-${ci}-${ti}`,
                      toolName: tp.toolName || 'unknown',
                      toolArgs: tp.args || undefined,
                      output: tp.output || undefined,
                      state: tp.state,
                      approvalState,
                      permission: tp.permission,
                      permissionDecision: tp.permissionDecision,
                      permissionResolution: tp.permissionResolution,
                      outcome: tp.outcome,
                      parentToolCallId: tp.parentToolCallId,
                      onApprove:
                        isActionablyPending && tp.approvalId && onToolApproval
                          ? (
                              remember: ApprovalRememberScope,
                              actionId?: string,
                              feedback?: string
                            ) =>
                              onToolApproval(
                                tp.approvalId!,
                                tp.toolCallId || '',
                                true,
                                remember,
                                tp.toolName,
                                actionId,
                                feedback
                              )
                          : undefined,
                      onDeny:
                        isActionablyPending && tp.approvalId && onToolApproval
                          ? (actionId?: string, feedback?: string) =>
                              onToolApproval(
                                tp.approvalId!,
                                tp.toolCallId || '',
                                false,
                                null,
                                tp.toolName,
                                actionId,
                                feedback
                              )
                          : undefined,
                    };
                  });

                  return tools.map((t, i) => {
                    const itemState =
                      t.approvalState === 'pending'
                        ? ('pending' as const)
                        : t.approvalState === 'denied' || toolCallFailed(t.outcome, t.output)
                          ? ('error' as const)
                          : isStreaming && t.state === 'running'
                            ? ('active' as const)
                            : t.output
                              ? ('done' as const)
                              : ('neutral' as const);

                    if (t.toolName === 'agent') {
                      const persisted = parseSubAgentResult(t.output);
                      const taskId = persisted.taskId;
                      const taskState = taskId ? subAgentTasks?.[taskId] : undefined;
                      const args = parseSubAgentArgs(t.toolArgs);
                      // The tool returning is not the sub-agent finishing: a
                      // background spawn returns 'queued' while the run continues.
                      // Prefer the status the result recorded, so a live task stays
                      // non-terminal and keeps being polled.
                      const defaultStatus =
                        t.approvalState === 'pending'
                          ? 'queued'
                          : (persisted.status ?? (t.output ? 'completed' : 'running'));
                      return (
                        <SubAgentRailItem
                          key={t.toolCallId || `sa-${ci}-${i}`}
                          taskId={taskId}
                          toolCallId={t.toolCallId}
                          status={taskState?.status ?? defaultStatus}
                          callState={itemState}
                        >
                          <SubAgentCallBlock
                            taskId={taskId}
                            description={args.description}
                            toolsAllowed={args.toolsAllowed}
                            runInBackground={args.runInBackground}
                            toolCallId={t.toolCallId}
                            status={taskState?.status ?? defaultStatus}
                            model={persisted.model}
                            subagentType={persisted.subagentType}
                            resultSummary={taskState?.resultSummary ?? persisted.resultSummary}
                            error={taskState?.error ?? persisted.error}
                            onOpenSidebar={onOpenSubAgentSidebar}
                            onStop={onStopSubAgent}
                          />
                        </SubAgentRailItem>
                      );
                    }

                    const isAutoApproved = toolApprovalPolicy?.[t.toolName] === 'always_allow';
                    return (
                      <ActivityRailItem
                        key={t.toolCallId || `tool-${ci}-${i}`}
                        state={itemState}
                        toolName={t.toolName}
                      >
                        {/* A call a code mode snippet made sits under its run_code. */}
                        <div className={t.parentToolCallId ? 'pl-4' : undefined}>
                          <ToolCallBlock
                            toolName={t.toolName}
                            toolArgs={t.toolArgs}
                            output={t.output}
                            defaultCollapsed={t.approvalState !== 'pending'}
                            approvalState={t.approvalState}
                            isStreaming={isStreaming && t.state === 'running'}
                            onApprove={t.onApprove}
                            onDeny={t.onDeny}
                            permission={t.permission}
                            permissionDecision={t.permissionDecision}
                            permissionResolution={t.permissionResolution}
                            outcome={t.outcome}
                            isAutoApproved={isAutoApproved}
                            onRemovePolicy={onRemoveApprovalPolicy}
                            onForceWebContext={onForceWebContext}
                            toolCallId={t.toolCallId}
                            inActivityRail
                          />
                        </div>
                      </ActivityRailItem>
                    );
                  });
                })}
              </ActivityRail>
              <ImageResultGallery
                showImages={false}
                calls={group.chunks.flatMap(({ chunk }) =>
                  chunk.type === 'tool' ? chunk.items : []
                )}
              />
            </React.Fragment>
          );
        }

        const { chunk, index: ci } = group;
        if (chunk.type === 'tool') {
          const tools = chunk.items.map((tp, ti) => {
            // A historical approval snapshot without an actionable ID is
            // unresolved/stale, not proof that the user denied the call.
            const isActionablyPending =
              tp.state === 'approval-requested' && !tp.output && !!tp.approvalId && !!isStreaming;
            const approvalState = isActionablyPending
              ? ('pending' as const)
              : tp.state === 'error'
                ? ('denied' as const)
                : undefined;

            return {
              toolCallId: tp.toolCallId || `tool-${ci}-${ti}`,
              toolName: tp.toolName || 'unknown',
              toolArgs: tp.args || undefined,
              output: tp.output || undefined,
              approvalState,
              permission: tp.permission,
              permissionDecision: tp.permissionDecision,
              permissionResolution: tp.permissionResolution,
              outcome: tp.outcome,
              onApprove:
                isActionablyPending && tp.approvalId && onToolApproval
                  ? (remember: ApprovalRememberScope, actionId?: string, feedback?: string) =>
                      onToolApproval(
                        tp.approvalId!,
                        tp.toolCallId || '',
                        true,
                        remember,
                        tp.toolName,
                        actionId,
                        feedback
                      )
                  : undefined,
              onDeny:
                isActionablyPending && tp.approvalId && onToolApproval
                  ? (actionId?: string, feedback?: string) =>
                      onToolApproval(
                        tp.approvalId!,
                        tp.toolCallId || '',
                        false,
                        null,
                        tp.toolName,
                        actionId,
                        feedback
                      )
                  : undefined,
            };
          });

          // Separate agent calls from regular tool calls
          const subAgentTools = tools.filter((t) => t.toolName === 'agent');
          const regularTools = tools.filter((t) => t.toolName !== 'agent');

          return (
            <div key={ci} className="pl-1 min-w-0 overflow-x-hidden">
              {subAgentTools.map((t, i) => {
                const persisted = parseSubAgentResult(t.output);
                const taskId = persisted.taskId;
                const taskState = taskId ? subAgentTasks?.[taskId] : undefined;
                const args = parseSubAgentArgs(t.toolArgs);
                // The status the result recorded beats guessing from the mere
                // presence of output: a background spawn returns 'queued' while
                // the run continues, and calling that 'completed' froze it as
                // terminal so nothing ever corrected it. Falling back to the old
                // guess still covers linear sub-agents that run inline.
                const defaultStatus =
                  t.approvalState === 'pending'
                    ? 'queued'
                    : (persisted.status ?? (t.output ? 'completed' : 'running'));
                return (
                  <SubAgentCallBlock
                    key={t.toolCallId || `sa-${i}`}
                    taskId={taskId}
                    description={args.description}
                    toolsAllowed={args.toolsAllowed}
                    runInBackground={args.runInBackground}
                    toolCallId={t.toolCallId}
                    status={taskState?.status ?? defaultStatus}
                    model={persisted.model}
                    subagentType={persisted.subagentType}
                    resultSummary={taskState?.resultSummary ?? persisted.resultSummary}
                    error={taskState?.error ?? persisted.error}
                    onOpenSidebar={onOpenSubAgentSidebar}
                    onStop={onStopSubAgent}
                  />
                );
              })}
              {regularTools.length > 0 && (
                <ToolSequenceGroup
                  tools={regularTools}
                  isStreaming={isStreaming}
                  toolApprovalPolicy={toolApprovalPolicy}
                  onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                  onForceWebContext={onForceWebContext}
                />
              )}
            </div>
          );
        }

        if (chunk.type === 'reasoning') {
          const reasoningText = chunk.items.map((p) => p.text || '').join('');
          if (!reasoningText.trim()) return null;
          const isChunkStreaming = isStreaming && ci === chunks.length - 1;
          const header = getReasoningHeader(reasoningText, !!isChunkStreaming);

          return (
            <div key={ci} className="my-1.5 min-w-0 w-full pl-1">
              <details className="group">
                <summary
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-bold tracking-wide uppercase border-2 rounded-xs transition-all select-none cursor-pointer max-w-full ${
                    isChunkStreaming
                      ? 'running-surface running-surface--generic text-neutral-900! dark:text-neutral-100! border-neutral-300 dark:border-zinc-600 shadow-none!'
                      : 'bg-transparent text-neutral-600 dark:text-neutral-400 border-neutral-400 dark:border-zinc-600 hover:border-neutral-500 dark:hover:border-white hover:text-brutal-black dark:hover:text-white'
                  }`}
                >
                  <span className="truncate flex items-center gap-1.5 flex-1 min-w-0 font-mono">
                    {header}
                  </span>
                </summary>
                <div className="mt-1.5 p-4 bg-neutral-50 dark:bg-zinc-900 border rounded-xs border-neutral-200 dark:border-zinc-700 w-full overflow-x-hidden">
                  <div className="text-[13px] md:text-sm text-brutal-black/90 dark:text-neutral-300 leading-relaxed md:leading-5 wrap-break-word opacity-90">
                    <MarkdownRenderer
                      content={reasoningText}
                      onFileClick={onFileClick}
                      isStreaming={isChunkStreaming}
                    />
                  </div>
                </div>
              </details>
            </div>
          );
        }

        if (chunk.type === 'acp-permission') {
          return (
            <React.Fragment key={ci}>
              {chunk.items.map((p, pi) =>
                p.acpPermission ? (
                  <AcpPermissionPrompt
                    key={p.acpPermission.requestId || pi}
                    request={p.acpPermission}
                    stale={!isStreaming}
                  />
                ) : null
              )}
            </React.Fragment>
          );
        }

        if (chunk.type === 'incoming-message') {
          return (
            <React.Fragment key={ci}>
              {chunk.items.map((p, pi) => (
                <IncomingMessage
                  key={pi}
                  text={p.text || ''}
                  className={conversational ? undefined : ''}
                />
              ))}
            </React.Fragment>
          );
        }

        if (chunk.type === 'model-notice') {
          return (
            <React.Fragment key={ci}>
              {chunk.items.map((p, pi) =>
                p.modelNotice ? <ModelRecoveryNotice key={pi} notice={p.modelNotice} /> : null
              )}
            </React.Fragment>
          );
        }

        if (chunk.type === 'acp-notice') {
          return (
            <React.Fragment key={ci}>
              {chunk.items.map((p, pi) =>
                p.acpNotice ? <AcpSessionResetNotice key={pi} notice={p.acpNotice} /> : null
              )}
            </React.Fragment>
          );
        }

        if (chunk.type === 'a2ui') {
          return (
            <React.Fragment key={ci}>
              {chunk.items.map((p, pi) => {
                const surface = p.surface as A2UISurface | undefined;
                if (!surface) return null;
                return (
                  <InlineSurface
                    key={pi}
                    surface={surface}
                    answered={repliedTo}
                    onAction={(action, context) =>
                      onInlineAction?.(surface.id, action, context ?? {})
                    }
                  />
                );
              })}
            </React.Fragment>
          );
        }

        // Text chunk
        const fullText = chunk.items.map((p) => p.text || '').join('');
        const isLastChunk = ci === chunks.length - 1;
        // An empty chunk gets no bubble, not even the last one. The stream
        // opens its text part before the first token -- seconds early under
        // ACP, while the agent boots -- and rendering that shell put an empty
        // bordered box with a blinking cursor under the assembly animation.
        if (!fullText.trim()) return null;
        const content = (
          <AssistantTextChunk
            key={ci}
            text={fullText}
            isStreaming={Boolean(
              isStreaming &&
              isLastChunk &&
              (!chunk.items[0]?.regentBubble || chunk.items[0]?.regentStreaming)
            )}
            onFileClick={onFileClick}
          />
        );
        return conversational ? (
          <div key={ci} className="regent-message-bubble">
            {content}
          </div>
        ) : (
          content
        );
      })}
    </TurnActivity>
  );
};

const RetryButton: React.FC<{ onClick: () => void; className?: string }> = ({
  onClick,
  className,
}) => {
  const { t } = useI18n();
  const [retrying, setRetrying] = useState(false);

  const handleClick = async () => {
    if (retrying) return;
    setRetrying(true);
    try {
      await onClick();
    } finally {
      setRetrying(false);
    }
  };

  return (
    <button
      onClick={handleClick}
      disabled={retrying}
      type="button"
      title={t('common.retry')}
      aria-label={t('common.retry')}
      className={`group/retry w-6 h-6 flex items-center justify-center bg-transparent text-neutral-400 hover:text-brutal-black dark:hover:text-white transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${className ?? ''}`}
    >
      <svg
        className={`w-3.5 h-3.5 transition-transform duration-300 ${retrying ? 'animate-spin' : 'group-hover/retry:-rotate-180'}`}
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth={2.5}
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M4 4v5h5M20 20v-5h-5M4 9a9 9 0 0115-3M20 15a9 9 0 01-15 3"
        />
      </svg>
    </button>
  );
};

const ForkButton: React.FC<{ onClick: () => void; loading?: boolean }> = ({
  onClick,
  loading = false,
}) => {
  const { t } = useI18n();
  const label = loading ? t('conversationFork.creating') : t('conversationFork.button');
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={loading}
      aria-busy={loading || undefined}
      title={label}
      aria-label={label}
      className="w-6 h-6 flex items-center justify-center bg-transparent text-neutral-400 hover:text-brutal-black dark:hover:text-white transition-colors disabled:opacity-60 disabled:cursor-wait"
    >
      {loading ? (
        <svg
          className="h-3.5 w-3.5 animate-spin"
          fill="none"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <circle
            className="opacity-25"
            cx="12"
            cy="12"
            r="10"
            stroke="currentColor"
            strokeWidth="3"
          />
          <path
            className="opacity-75"
            fill="currentColor"
            d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
          />
        </svg>
      ) : (
        <svg
          className="h-3.5 w-3.5"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2.5}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M6 3v6a3 3 0 003 3h9M15 8l4 4-4 4M6 21v-4"
          />
        </svg>
      )}
    </button>
  );
};

const ProviderFavicon: React.FC<{ model: string }> = ({ model }) => {
  const visual = getProviderVisualForModel(model);
  if (!visual) return null;

  const logoUrl = normalizeProviderLogoUrl(visual.logoUrl);
  const initials = getProviderInitials(visual.label);
  const isBundledRaster =
    !!logoUrl && (visual.id === 'litellm_proxy' || /\.png(?:$|\?)|^data:image\/png/i.test(logoUrl));

  return (
    <span
      className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center overflow-hidden border border-neutral-200 bg-neutral-100/80 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
      aria-hidden="true"
    >
      {logoUrl ? (
        <ImageWithFallback
          src={logoUrl}
          imgClassName={`h-2.5 w-2.5 object-contain ${
            isBundledRaster
              ? 'grayscale opacity-80 dark:opacity-90'
              : 'brightness-0 opacity-75 dark:brightness-100 dark:opacity-85'
          }`}
          fallbackClassName="text-[5px] font-bold leading-none text-neutral-600 dark:text-zinc-300"
          fallback={initials}
          loading="eager"
        />
      ) : (
        <span className="text-[5px] font-bold leading-none text-neutral-600 dark:text-zinc-300">
          {initials}
        </span>
      )}
    </span>
  );
};

const ACP_AGENT_LABELS: Record<string, string> = {
  'claude-code': 'Claude Code',
  'claude-code-api': 'Claude Code',
  'claude-acp': 'Claude Code',
  codex: 'Codex',
  'codex-acp': 'Codex',
  gemini: 'Gemini CLI',
  antigravity: 'Antigravity',
  'antigravity-acp': 'Antigravity',
  agy: 'Antigravity',
  'github-copilot-cli': 'GitHub Copilot',
  'qwen-code': 'Qwen Code',
  'kimi-code': 'Kimi Code',
  grok: 'Grok',
  'grok-build': 'Grok',
  opencode: 'OpenCode',
  cursor: 'Cursor',
  cline: 'Cline',
  goose: 'Goose',
  auggie: 'Auggie',
  kilo: 'Kilo Code',
  hermes: 'Hermes',
  openclaw: 'OpenClaw',
};

export function formatAcpAgentName(agentId: string): string {
  return (
    ACP_AGENT_LABELS[agentId] ||
    agentId
      .split(/[-_]+/)
      .filter(Boolean)
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(' ')
  );
}

const ModelSignature: React.FC<{ model?: string }> = ({ model }) => {
  const { t } = useI18n();
  const modelId = model?.trim();
  if (!modelId) return null;
  const acpId = modelId.startsWith('acp/') ? modelId.slice(4) : undefined;

  return (
    <div
      className="inline-flex min-w-0 flex-1 basis-24 items-center gap-1.5 text-neutral-500 dark:text-neutral-400 select-none"
      title={t('chatMessage.modelSignature', { model: modelId })}
    >
      {acpId ? (
        <span
          className="inline-flex h-4 w-4 shrink-0 items-center justify-center text-brutal-black dark:text-neutral-200"
          aria-hidden="true"
        >
          <AcpAgentIcon id={acpId} className="w-3.5 h-3.5 shrink-0" />
        </span>
      ) : (
        <ProviderFavicon model={modelId} />
      )}
      <span className="truncate font-mono text-[10px] font-medium normal-case tracking-normal text-neutral-500 dark:text-neutral-400">
        {modelId.includes('/') ? modelId.slice(modelId.indexOf('/') + 1) : modelId}
      </span>
    </div>
  );
};

const AssistantMessageComponent: React.FC<AssistantMessageProps> = ({
  conversational = false,
  regent = false,
  showRegentIdentity,
  suppressQuietPrefix,
  message,
  restartHistory,
  workedDurationSeconds,
  messageIndex,
  isStreaming,
  isLastMessage,
  refreshing,
  resumedAfterRestart = false,
  onFileClick,
  aguiParts,
  streamStartedAtMs,
  onToolApproval,
  toolApprovalPolicy,
  onRemoveApprovalPolicy,
  onInlineAction,
  repliedTo = false,
  subAgentTasks,
  onOpenSubAgentSidebar,
  onStopSubAgent,
  onForceWebContext,
  onRetry,
  onFork,
  isForking,
  chatCitationSources,
  fallbackModel,
  replyContext,
}) => {
  const { t } = useI18n();
  const [menuAnchor, setMenuAnchor] = useState<{ x: number; y: number } | null>(null);
  const isStreamingThis = isStreaming && isLastMessage;
  const rawParts = aguiParts ?? message.parts;
  const effectiveSuppressQuietPrefix = suppressQuietPrefix ?? isStreamingThis;
  const effectiveParts = useMemo(
    () =>
      regent && rawParts
        ? regentDisplayParts(rawParts, isStreamingThis, effectiveSuppressQuietPrefix)
        : rawParts,
    [regent, rawParts, isStreamingThis, effectiveSuppressQuietPrefix]
  );
  const hasParts = effectiveParts && effectiveParts.length > 0;
  const dispatchedChats = useMemo(
    () =>
      regent && rawParts && !isStreamingThis
        ? linkedChatsFromTools(
            rawParts
              .filter((part) => part.type === 'tool')
              .map((part) => ({
                toolName: part.toolName,
                output: part.output,
                failed: part.state === 'error' || toolCallFailed(part.outcome, part.output),
              }))
          )
        : [],
    [regent, rawParts, isStreamingThis]
  );
  // The ACP runtime stamps `acp/<agent-id>` on the response it produced; the
  // chat-level fallback carries the same shape for turns saved before that.
  const signature = message.model || fallbackModel;
  const acpAgent = signature?.startsWith('acp/') ? signature.slice(4) : undefined;
  const isAcp = !!acpAgent;

  const isThinking = isStreamingThis && !message.content && !hasStreamedOutput(effectiveParts);
  const legacyBlocks = useMemo(
    () =>
      effectiveParts === undefined
        ? filterBlocks(splitAssistantContent(message.content || ''))
        : [],
    [effectiveParts, message.content]
  );

  // Citation sources for this message: collected from the 'citation-sources'
  // part (live stream or persisted parts). Feeds both inline badges (via
  // context) and the bottom SourcesPanel.
  const citationSourcesList = useMemo<CitationSource[]>(() => {
    const parts = effectiveParts ?? message.parts ?? [];
    const out: CitationSource[] = [];
    const seen = new Set<string>();
    for (const p of parts) {
      if (p.type === 'citation-sources' && p.citationSources) {
        for (const s of p.citationSources) {
          if (!seen.has(s.id)) {
            seen.add(s.id);
            out.push(s);
          }
        }
      }
    }
    return out;
  }, [effectiveParts, message.parts]);

  // Map used to resolve inline badges. Prefer the chat-wide map (so a badge can
  // reference a source registered in an earlier turn — ids are globally unique),
  // falling back to this message's own sources. The per-message
  // citationSourcesList still drives the bottom SourcesPanel.
  const citationSourcesMap = useMemo<CitationSourcesMap>(() => {
    if (chatCitationSources && chatCitationSources.size > 0) return chatCitationSources;
    return new Map(citationSourcesList.map((s) => [s.id, s]));
  }, [chatCitationSources, citationSourcesList]);

  // Suppress the streaming cursor during the assembly→reveal animation.
  // Delay showing the cursor so it doesn't flash while the box is still opening.
  const [cursorReady, setCursorReady] = useState(!isStreamingThis);

  useEffect(() => {
    if (isStreamingThis && !cursorReady) {
      // Wait for assembly + reveal animation to complete before showing cursor
      const timer = setTimeout(() => setCursorReady(true), 900);
      return () => clearTimeout(timer);
    }
    if (!isStreamingThis) {
      setCursorReady(true);
    }
  }, [isStreamingThis, cursorReady]);

  // ── Compute full message text for copying ──
  // Convert inline citation protocol markers into portable Markdown references.
  const fullMessageText = useMemo(() => {
    if (effectiveParts) {
      return formatTextWithCitationReferences(
        effectiveParts
          .filter((p) => p.type === 'text')
          .map((p) => p.text || '')
          .join(''),
        citationSourcesMap
      ).trim();
    } else {
      const text = legacyBlocks
        .filter(
          (b) =>
            b.type !== 'log' && b.type !== 'reasoning' && b.type !== 'toolCall' && b.type !== 'a2ui'
        )
        .map((b) =>
          b.type === 'code' ? '```' + (b.lang || '') + '\n' + b.content + '\n```' : b.content
        )
        .join('\n\n');
      return formatTextWithCitationReferences(text, citationSourcesMap).trim();
    }
  }, [effectiveParts, legacyBlocks, citationSourcesMap]);

  const assistantMenuActions: MessageMenuAction[] = [];
  if (fullMessageText && !isThinking) {
    assistantMenuActions.push({
      key: 'copy',
      label: t('chatMessage.copy'),
      onSelect: () => copyMessageText(fullMessageText),
    });
  }
  if (!conversational && onRetry && !isStreamingThis && !isThinking) {
    assistantMenuActions.push({
      key: 'retry',
      label: t('common.retry'),
      onSelect: onRetry,
    });
  }
  if (!conversational && onFork && !isForking && !isStreamingThis && !isThinking) {
    assistantMenuActions.push({
      key: 'fork',
      label: t('conversationFork.button'),
      onSelect: onFork,
    });
  }
  const messageMenuProps =
    assistantMenuActions.length > 0
      ? {
          onContextMenu: (event: React.MouseEvent<HTMLDivElement>) =>
            openOwnedMenu(event, setMenuAnchor),
          onKeyDown: (event: React.KeyboardEvent<HTMLDivElement>) =>
            openOwnedMenu(event, setMenuAnchor),
        }
      : {};
  const messageMenu =
    menuAnchor && assistantMenuActions.length > 0 ? (
      <MessageActionMenu
        anchor={menuAnchor}
        actions={assistantMenuActions}
        onClose={() => setMenuAnchor(null)}
      />
    ) : null;

  const modelSignature = signature;

  // 1. 抓取当前正在跑的 Tool 和 错误状态
  let currentToolName: string | undefined = undefined;
  let errorCount: number = 0;
  let isPendingApproval: boolean = false;

  if (effectiveParts && effectiveParts.length > 0) {
    // `state: 'error'` is a user denial, not a failure, so it must not startle the robot.
    errorCount = effectiveParts.filter(
      (p) => p.type === 'tool' && toolCallFailed(p.outcome, p.output)
    ).length;
    isPendingApproval = effectiveParts.some(
      (p) => p.type === 'tool' && p.state === 'approval-requested' && !p.output && !!p.approvalId
    );

    // 优先找正在 running 的 tool
    const runningTool = effectiveParts.find((p) => p.type === 'tool' && !p.output);
    if (runningTool) {
      currentToolName = runningTool.toolName;
    } else {
      // 没有正在运行的，看最后一个 block 是不是 tool (做完了但没新东西)
      const lastPart = effectiveParts[effectiveParts.length - 1];
      if (lastPart && lastPart.type === 'tool') {
        currentToolName = lastPart.toolName;
      }
    }
  } else {
    // For legacy blocks, check if there's a pending tool call
    isPendingApproval = legacyBlocks.some(
      (b) => b.type === 'toolCall' && b.approvalState === 'pending' && !b.content && !!b.approvalId
    );
  }

  if (resumedAfterRestart) isPendingApproval = false;

  // 2. 核心动画容器 (丝滑形变 UI)
  // Two distinct badges depending on whether this turn is live:
  //  • Active (streaming / thinking / awaiting approval): the animated robot
  //    card. It's `sticky` so it pins to the top of the chat viewport while a
  //    long reply scrolls past — you always see what the agent is doing. It's
  //    wide (320×108) only while thinking, so the assembly-line / conveyor
  //    animation has room; otherwise the compact 90×40 single-robot card.
  //  • History (finished, previous turns): no top identity/runtime block — old
  //    turns render directly into their activity rail and content so the thread
  //    stays clean and we never show two animated/sticky badges at once.
  const isHistory = !isLastMessage && !isPendingApproval;

  const hasActivityRail = Boolean(
    effectiveParts?.some((p) => p.type === 'tool' || (p.type === 'reasoning' && p.text?.trim())) ||
    legacyBlocks.some((b) => b.type === 'toolCall' || b.type === 'reasoning')
  );

  const isTrailingProse = useMemo(() => {
    if (effectiveParts && effectiveParts.length > 0) {
      for (let i = effectiveParts.length - 1; i >= 0; i -= 1) {
        const p = effectiveParts[i];
        if (p.type === 'citation-sources' || p.type === 'incoming-message') continue;
        if (p.type === 'text') {
          if (p.text?.trim()) return true;
          continue;
        }
        return false;
      }
      return false;
    }
    if (legacyBlocks.length > 0) {
      const last = legacyBlocks[legacyBlocks.length - 1];
      return last.type === 'markdown' || last.type === 'code' || last.type === 'log';
    }
    return Boolean(message.content?.trim());
  }, [effectiveParts, legacyBlocks, message.content]);

  // Show SuzentBotMark at the bottom of the message once the final prose is
  // streaming or when the turn finishes on the latest message. While the agent
  // is actively working inside an ActivityRail (and hasn't started streaming
  // trailing prose yet), the bot lives inside the collapsed ActivityRail header!
  const showBottomSuzentBot =
    !regent &&
    !isAcp &&
    !isHistory &&
    !isThinking &&
    (!isStreamingThis || isTrailingProse || !hasActivityRail);

  const showRailSuzentBot = !regent && !isAcp && isStreamingThis && !showBottomSuzentBot;

  // Only the latest (or actively streaming) Regent turn carries the live animated mark.
  const showRegentHeader = regent && (showRegentIdentity ?? (isLastMessage || isStreamingThis));

  // Keep overflow clipping on the chat scroller and message contents, not the
  // sticky badge ancestor: WebKit can jitter sticky layers inside overflow: clip.
  const badgeContainer = regent ? (
    showRegentHeader ? (
      <div className="regent-identity flex items-center gap-1.5 text-neutral-700 dark:text-neutral-200">
        <RegentStage size={22} state={isStreamingThis ? 'working' : 'idle'} />
        <span className="text-xs font-semibold tracking-tight">{t('chatList.focal.name')}</span>
        {isStreamingThis && (
          <span
            role="status"
            aria-label={t('chatMessage.regentThinking')}
            className="regent-typing text-neutral-400 dark:text-neutral-500"
          >
            <span />
            <span />
            <span />
          </span>
        )}
      </div>
    ) : null
  ) : isHistory ? null : isAcp && (isThinking || isStreamingThis || isPendingApproval) ? (
    <div
      className="sticky top-2 z-20 isolate transform-gpu ml-0 mr-auto mb-2.5 inline-flex items-center gap-2.5 px-3 py-1.5 bg-white/95 dark:bg-zinc-900/95 border border-neutral-200 dark:border-zinc-700 shadow-sm backdrop-blur-xs max-w-full"
      title={t('chatMessage.runtime.external', { agent: formatAcpAgentName(acpAgent!) })}
    >
      <span className="relative flex h-6 w-6 shrink-0 items-center justify-center bg-zinc-900 text-white dark:bg-emerald-400/15 dark:text-emerald-300 border border-zinc-900 dark:border-emerald-400/30">
        <AcpAgentIcon id={acpAgent} className="w-3.5 h-3.5 shrink-0" />
      </span>
      <span className="font-bold text-xs uppercase tracking-wide text-neutral-900 dark:text-white truncate">
        {formatAcpAgentName(acpAgent!)}
      </span>
      <span className="inline-flex items-center gap-1.5 pl-1 border-l border-neutral-200 dark:border-white/15">
        {isPendingApproval ? (
          <span className="px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900">
            {t('activityRail.pending')}
          </span>
        ) : (
          <span
            role="status"
            aria-label={t('chatMessage.regentThinking')}
            className="regent-typing"
          >
            <span />
            <span />
            <span />
          </span>
        )}
      </span>
    </div>
  ) : isThinking ? (
    <div className="sticky top-2 z-20 isolate transform-gpu ml-0 mr-auto mb-3 w-[320px] max-w-full h-[108px] overflow-hidden border border-neutral-200 bg-white/95 shadow-sm backdrop-blur-xs dark:border-zinc-700 dark:bg-zinc-900/95">
      <ThinkingAnimation isThinking={isThinking} />
    </div>
  ) : null;

  const bottomSuzentBot = showBottomSuzentBot ? (
    <SuzentBotMark
      isThinking={false}
      isStreaming={isStreamingThis || isPendingApproval}
      isActive={isLastMessage || isStreamingThis || isPendingApproval}
      hasPending={isPendingApproval}
      errorCount={errorCount}
      toolName={isStreamingThis ? (isTrailingProse ? 'write_file' : currentToolName) : undefined}
      size={36}
      className="mr-1"
    />
  ) : null;

  const priorActivityOnly =
    resumedAfterRestart && hasActivityRail && !fullMessageText && !citationSourcesList.length;
  const hideFooter = refreshing || priorActivityOnly;
  const messageFooter = hideFooter ? null : conversational ? (
    !isThinking && (bottomSuzentBot || citationSourcesList.length > 0 || isLastMessage) ? (
      <div className="conversation-message-actions flex min-w-0 flex-wrap items-center gap-2 empty:hidden">
        {bottomSuzentBot}
        {citationSourcesList.length > 0 && <SourcesPanel sources={citationSourcesList} />}
        {isLastMessage && <TurnMemoriesButton />}
      </div>
    ) : null
  ) : (
    <div className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1 px-1 pt-0.5 pb-1 text-[10px] leading-5 overflow-visible">
      {bottomSuzentBot}
      <div className="flex shrink-0 items-center gap-0.5 [&>button]:h-6 [&>button]:w-6 [&>button]:text-neutral-500 [&>button:hover]:bg-neutral-200/60 [&>button:focus-visible]:outline-solid [&>button:focus-visible]:outline-2 [&>button:focus-visible]:outline-neutral-500 dark:[&>button]:text-neutral-400 dark:[&>button:hover]:bg-white/10">
        {fullMessageText && !isThinking && (
          <CopyButton text={fullMessageText} className="relative" />
        )}
        {!conversational && onRetry && !isStreamingThis && !isThinking && (
          <RetryButton onClick={onRetry} />
        )}
        {!conversational && onFork && !isStreamingThis && !isThinking && (
          <ForkButton onClick={onFork} loading={isForking} />
        )}
      </div>
      {!isThinking && <SourcesPanel sources={citationSourcesList} />}
      {isLastMessage && !isThinking && <TurnMemoriesButton />}
      {!conversational && !isThinking && <ModelSignature model={modelSignature} />}
      {!conversational && message.timestamp && !isStreamingThis && (
        <time
          dateTime={message.timestamp}
          title={message.timestamp}
          className="ml-auto shrink-0 whitespace-nowrap font-sans tabular-nums text-neutral-400 select-none"
        >
          {formatMessageTime(message.timestamp)}
        </time>
      )}
    </div>
  );

  if (
    regent &&
    !isStreamingThis &&
    (isQuietReply(message.content) ||
      rawParts?.some(
        (part) => (part.type === 'text' && isQuietReply(part.text)) || readRegentDelivery(part)
      )) &&
    !effectiveParts?.some(
      (part) =>
        part.type !== 'reasoning' &&
        part.type !== 'citation-sources' &&
        (part.type !== 'text' || part.text?.trim())
    )
  )
    return null;

  // ── AG-UI parts-based rendering path (for streaming messages) ──
  if (effectiveParts !== undefined) {
    const { triggers, response } = splitLeadingTriggers(effectiveParts);
    const approvalPause =
      hasParts && !isStreamingThis && !resumedAfterRestart
        ? getApprovalPause(response, repliedTo)
        : undefined;
    return (
      <CitationProvider sources={citationSourcesMap}>
        <div
          className={`group w-full max-w-4xl wrap-break-word text-sm leading-relaxed relative animate-brutal-pop ${conversational ? 'conversation-message' : 'pr-4 md:pr-12'}`}
          {...messageMenuProps}
        >
          {messageMenu}
          {triggers
            .filter((part) => !restartHistory || parseTrigger(part.text).kind !== 'restart')
            .map((part, index) => (
              <div key={`trigger-${index}`} className="mb-6">
                <IncomingMessage
                  text={part.text || ''}
                  className={conversational ? undefined : ''}
                />
              </div>
            ))}
          {replyContext}
          {(!regent || !hasParts || isThinking) && badgeContainer}

          <div
            className={
              isStreamingThis
                ? `grid transition-[grid-template-rows] duration-500 ease-out ${isThinking && !restartHistory ? 'grid-rows-[0fr]' : 'grid-rows-[1fr]'}`
                : 'flow-root'
            }
          >
            <div
              className={`${isStreamingThis ? 'overflow-hidden' : ''} min-h-0 min-w-0 flex flex-col space-y-3 pr-2 pb-2`}
            >
              {hasParts || restartHistory ? (
                <AGUIPartsContent
                  restartHistory={restartHistory}
                  parts={response}
                  conversational={conversational}
                  regent={regent}
                  showSuzentBot={showRailSuzentBot}
                  identity={showRegentHeader && !isThinking ? badgeContainer : undefined}
                  messageIndex={messageIndex}
                  workedDurationSeconds={workedDurationSeconds}
                  streamStartedAtMs={streamStartedAtMs}
                  isStreaming={isStreamingThis}
                  onFileClick={onFileClick}
                  onToolApproval={onToolApproval}
                  toolApprovalPolicy={toolApprovalPolicy}
                  onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                  onInlineAction={onInlineAction}
                  repliedTo={repliedTo}
                  resumedAfterRestart={resumedAfterRestart}
                  subAgentTasks={subAgentTasks}
                  onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                  onStopSubAgent={onStopSubAgent}
                  onForceWebContext={onForceWebContext}
                />
              ) : null}
              {approvalPause && <ApprovalPauseNote pause={approvalPause} />}
              {hasParts && (
                <SentFiles
                  calls={[...(restartHistory?.parts ?? []), ...response].filter(
                    (part) => part.type === 'tool'
                  )}
                  onFileClick={onFileClick}
                />
              )}
              {dispatchedChats.length > 0 && <DispatchReference chats={dispatchedChats} />}
              {!regent && <SubAgentReference parts={rawParts} onOpen={onOpenSubAgentSidebar} />}
              {messageFooter}
            </div>
          </div>
        </div>
      </CitationProvider>
    );
  }

  // ── Legacy HTML rendering path (for historical store messages) ──

  // Don't render empty messages unless we're actively streaming
  if (!isStreamingThis && !message.content?.trim()) {
    return null;
  }

  const blocks = legacyBlocks;

  // If after filtering there are no blocks (e.g. only final_answer tool call), don't render
  if (!isStreamingThis && blocks.length === 0) {
    return null;
  }

  // Chunk blocks into alternating contiguous groups of "content" and "step"
  const chunks: { type: string; blocks: ContentBlock[] }[] = [];
  let currentGroup: ContentBlock[] = [];
  let currentType = '';

  for (const b of blocks) {
    // Use the type directly for chunking to preserve interleaved order
    const type =
      b.type === 'markdown' || b.type === 'code' || b.type === 'log'
        ? 'content'
        : b.type === 'a2ui'
          ? 'a2ui'
          : b.type;

    if (currentGroup.length === 0) {
      currentType = type;
      currentGroup.push(b);
    } else if (currentType === type) {
      currentGroup.push(b);
    } else {
      chunks.push({ type: currentType, blocks: currentGroup });
      currentType = type;
      currentGroup = [b];
    }
  }
  if (currentGroup.length > 0) {
    chunks.push({ type: currentType, blocks: currentGroup });
  }

  // Filter out empty content chunks, unless it's the active streaming head
  const validChunks = chunks.filter((chunk, idx) => {
    if (chunk.type !== 'content') return true;
    const hasText = chunk.blocks.some((b) => b.content.trim().length > 0);
    const isLastAndStreaming = isStreamingThis && idx === chunks.length - 1;
    return hasText || isLastAndStreaming;
  });

  if (validChunks.length === 0 && !isStreamingThis) {
    return null;
  }

  const seenRailImages = new Set<string>();
  const legacyRenderGroups = groupActivityChunks(
    validChunks.flatMap((chunk) =>
      chunk.type === 'toolCall'
        ? chunk.blocks.map((block) => ({ ...chunk, blocks: [block] }))
        : [chunk]
    ),
    (chunk) => chunk.type === 'reasoning' || chunk.type === 'toolCall',
    (chunk) =>
      chunk.type === 'toolCall' &&
      hasVisualMediaResults(
        chunk.blocks.map((block) => ({ toolName: block.toolName, output: block.content }))
      )
  );
  const currentLegacyActivityGroupIndex = findLastActivityGroupIndex(legacyRenderGroups);
  const legacyShowsPending = isStreamingThis || (!repliedTo && !resumedAfterRestart);
  const legacyFinalStart = getFinalContentStart(legacyRenderGroups);
  const legacyPendingIndices = isStreamingThis
    ? []
    : legacyRenderGroups.flatMap((group, index) =>
        legacyShowsPending &&
        index < legacyFinalStart &&
        group.type === 'activity' &&
        hasLegacyPendingApproval(group.chunks)
          ? [index]
          : []
      );

  return (
    <CitationProvider sources={citationSourcesMap}>
      <div
        className={`group w-full max-w-4xl wrap-break-word text-sm leading-relaxed relative animate-brutal-pop ${conversational ? 'conversation-message' : 'pr-4 md:pr-12'}`}
        {...messageMenuProps}
      >
        {messageMenu}
        {/* Badge/Assembly Container is rendered at the top of the entire message timeline */}
        {replyContext}
        {badgeContainer}

        <div
          className={
            isStreamingThis
              ? `grid transition-[grid-template-rows] duration-500 ease-out ${isThinking ? 'grid-rows-[0fr]' : 'grid-rows-[1fr]'}`
              : 'flow-root'
          }
        >
          <div
            className={`${isStreamingThis ? 'overflow-hidden' : ''} min-h-0 min-w-0 flex flex-col space-y-3 pr-2 pb-2`}
          >
            <TurnActivity
              finalStart={legacyFinalStart}
              persistentIndices={legacyRenderGroups
                .flatMap((group, index) =>
                  group.type === 'single' && group.chunk.type === 'a2ui' ? [index] : []
                )
                .concat(legacyPendingIndices)}
              approvalPending={legacyPendingIndices.length > 0}
              isStreaming={isStreamingThis}
              durationSeconds={workedDurationSeconds}
              startedAtMs={streamStartedAtMs}
            >
              {legacyRenderGroups.map((group, groupIndex) => {
                if (group.type === 'activity') {
                  const isCurrentGroup =
                    isStreamingThis && groupIndex === currentLegacyActivityGroupIndex;
                  return (
                    <React.Fragment key={`legacy-activity-${groupIndex}`}>
                      <ActivityRail
                        imagePaths={getRailImagePaths(
                          group.chunks.flatMap(({ chunk }) =>
                            chunk.type === 'toolCall'
                              ? chunk.blocks.map((block) => ({
                                  toolName: block.toolName,
                                  output: block.content,
                                  args: block.toolArgs,
                                }))
                              : []
                          ),
                          seenRailImages
                        )}
                        itemCount={countActivityItems(group.chunks)}
                        summaryTools={group.chunks.flatMap(({ chunk }) =>
                          chunk.type === 'toolCall'
                            ? chunk.blocks.map((block) => ({
                                toolName: block.toolName,
                                toolCallId: block.toolCallId,
                                output: block.content,
                                args: block.toolArgs,
                                running: Boolean(isStreamingThis && !block.content),
                                failed:
                                  block.approvalState === 'denied' ||
                                  toolCallFailed(undefined, block.content),
                              }))
                            : []
                        )}
                        defaultExpanded={
                          legacyShowsPending && hasLegacyPendingApproval(group.chunks)
                        }
                        isActive={isStreamingThis}
                        isCurrent={isCurrentGroup}
                        isThinking={
                          group.chunks.at(-1)?.chunk.type === 'reasoning' &&
                          group.chunks.at(-1)?.index === validChunks.length - 1
                        }
                        hasPending={legacyShowsPending && hasLegacyPendingApproval(group.chunks)}
                        currentLabel={getLegacyActivityLabel(group.chunks, isCurrentGroup)}
                        showSuzentBot={showRailSuzentBot}
                      >
                        {group.chunks.map(({ chunk, index: idx }) => {
                          if (chunk.type === 'reasoning') {
                            const isChunkStreaming =
                              isStreamingThis && idx === validChunks.length - 1;
                            return chunk.blocks.map((rb, ri) => (
                              <ReasoningRailItem
                                key={`legacy-reasoning-${idx}-${ri}`}
                                text={rb.content}
                                isStreaming={isChunkStreaming && ri === chunk.blocks.length - 1}
                                onFileClick={onFileClick}
                              />
                            ));
                          }

                          return chunk.blocks.map((b, bi) => {
                            const isPending = b.approvalState === 'pending' && !b.content;
                            const isActive = isStreamingThis && !b.content;
                            const isDenied = b.approvalState === 'denied';
                            const isDone = Boolean(b.content);
                            return (
                              <ActivityRailItem
                                toolName={b.toolName}
                                key={`legacy-tool-${idx}-${bi}`}
                                state={
                                  isPending
                                    ? 'pending'
                                    : isDenied
                                      ? 'error'
                                      : isActive
                                        ? 'active'
                                        : isDone
                                          ? 'done'
                                          : 'neutral'
                                }
                              >
                                <StaticContent
                                  blocks={[b]}
                                  messageIndex={messageIndex}
                                  onFileClick={onFileClick}
                                  onToolApproval={onToolApproval}
                                  toolApprovalPolicy={toolApprovalPolicy}
                                  onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                                  onInlineAction={onInlineAction}
                                  repliedTo={repliedTo}
                                  subAgentTasks={subAgentTasks}
                                  onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                                  onStopSubAgent={onStopSubAgent}
                                  onForceWebContext={onForceWebContext}
                                  inActivityRail
                                />
                              </ActivityRailItem>
                            );
                          });
                        })}
                      </ActivityRail>
                      <ImageResultGallery
                        showImages={false}
                        calls={group.chunks.flatMap(({ chunk }) =>
                          chunk.type === 'toolCall'
                            ? chunk.blocks.map((block) => ({
                                toolName: block.toolName,
                                output: block.content,
                              }))
                            : []
                        )}
                      />
                    </React.Fragment>
                  );
                }

                const { chunk, index: idx } = group;
                if (chunk.type === 'reasoning') {
                  const isChunkStreaming = isStreamingThis && idx === validChunks.length - 1;
                  return (
                    <div key={idx} className="flex flex-col space-y-2">
                      {chunk.blocks.map((rb, ri) => (
                        <div key={`rb-${idx}-${ri}`} className="my-1.5 min-w-0 w-full pl-1">
                          <details className="group">
                            <summary
                              className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-bold tracking-wide uppercase border-2 rounded-xs transition-all select-none cursor-pointer max-w-full ${
                                isChunkStreaming
                                  ? 'running-surface running-surface--generic text-neutral-900! dark:text-neutral-100! border-neutral-300 dark:border-zinc-600 shadow-none!'
                                  : 'bg-transparent text-neutral-600 dark:text-neutral-400 border-neutral-400 dark:border-zinc-600 hover:border-neutral-500 dark:hover:border-white hover:text-brutal-black dark:hover:text-white'
                              }`}
                            >
                              <span className="truncate flex items-center gap-1.5 flex-1 min-w-0 font-mono">
                                {getReasoningHeader(rb.content, !!isChunkStreaming)}
                              </span>
                            </summary>
                            <div className="mt-1.5 p-4 bg-neutral-50 dark:bg-zinc-900 border rounded-xs border-neutral-200 dark:border-zinc-700 w-full overflow-x-hidden">
                              <div className="text-[13px] md:text-sm text-brutal-black/90 dark:text-neutral-300 leading-relaxed md:leading-5 wrap-break-word opacity-90">
                                <MarkdownRenderer
                                  content={rb.content}
                                  onFileClick={onFileClick}
                                  isStreaming={isChunkStreaming && ri === chunk.blocks.length - 1}
                                />
                              </div>
                            </div>
                          </details>
                        </div>
                      ))}
                    </div>
                  );
                }

                if (chunk.type === 'toolCall') {
                  const subAgentBlocks = chunk.blocks.filter((b) => b.toolName === 'agent');
                  const regularBlocks = chunk.blocks.filter((b) => b.toolName !== 'agent');
                  return (
                    <div key={idx} className="flex flex-col space-y-2">
                      {subAgentBlocks.length > 0 && (
                        <div className="pl-1">
                          <StaticContent
                            blocks={subAgentBlocks}
                            messageIndex={messageIndex}
                            onFileClick={onFileClick}
                            onToolApproval={onToolApproval}
                            toolApprovalPolicy={toolApprovalPolicy}
                            onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                            onInlineAction={onInlineAction}
                            repliedTo={repliedTo}
                            subAgentTasks={subAgentTasks}
                            onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                            onStopSubAgent={onStopSubAgent}
                          />
                        </div>
                      )}
                      {regularBlocks.length > 0 && (
                        <div className="pl-1">
                          <StepPills
                            blocks={regularBlocks}
                            messageIndex={messageIndex}
                            isStreaming={isStreamingThis}
                            onToolApproval={onToolApproval}
                            toolApprovalPolicy={toolApprovalPolicy}
                            onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                          />
                        </div>
                      )}
                    </div>
                  );
                }

                if (chunk.type === 'a2ui') {
                  return (
                    <div key={idx} className="flex flex-col space-y-2">
                      {chunk.blocks.map((b, bi) => {
                        const surface = b.a2uiSurface as A2UISurface | undefined;
                        if (!surface) return null;
                        return (
                          <InlineSurface
                            key={bi}
                            surface={surface}
                            answered={repliedTo}
                            onAction={(action, context) =>
                              onInlineAction?.(surface.id, action, context ?? {})
                            }
                          />
                        );
                      })}
                    </div>
                  );
                }

                const isLastChunk = idx === validChunks.length - 1;
                const isStreamingChunk = isStreamingThis && isLastChunk;

                // For non-step chunks, filter out reasoning (should only appear in step chunks)
                const contentBlocks =
                  chunk.type === 'reasoning' || chunk.type === 'toolCall'
                    ? chunk.blocks
                    : chunk.blocks.filter((b) => b.type !== 'reasoning');

                return (
                  <div
                    key={idx}
                    className="relative px-1 py-1 text-brutal-black dark:text-neutral-100"
                  >
                    <div className="space-y-4">
                      {isStreamingChunk ? (
                        <StreamingContent
                          blocks={contentBlocks}
                          messageIndex={messageIndex}
                          showCursor={cursorReady}
                          onFileClick={onFileClick}
                        />
                      ) : (
                        <StaticContent
                          blocks={contentBlocks}
                          messageIndex={messageIndex}
                          onFileClick={onFileClick}
                          onToolApproval={onToolApproval}
                          toolApprovalPolicy={toolApprovalPolicy}
                          onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                          onInlineAction={onInlineAction}
                          repliedTo={repliedTo}
                          subAgentTasks={subAgentTasks}
                          onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                          onStopSubAgent={onStopSubAgent}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
            </TurnActivity>
            <SentFiles
              calls={validChunks.flatMap((chunk) =>
                chunk.type === 'toolCall'
                  ? chunk.blocks.map((block) => ({
                      toolName: block.toolName,
                      output: block.content,
                    }))
                  : []
              )}
              onFileClick={onFileClick}
            />
            {messageFooter}
          </div>
        </div>
      </div>
    </CitationProvider>
  );
};

// Memoised so that loading a page of older messages renders only the new rows.
// Without this, every prepend re-rendered the entire visible history -- the
// whole markdown pipeline, per row -- and the stall grew with each page loaded.
export const AssistantMessage = React.memo(AssistantMessageComponent);
