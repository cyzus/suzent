import React, { useEffect, useState } from 'react';
import type { ApprovalRememberScope } from '../../hooks/useAGUI';
import type { A2UISurface } from '../../types/a2ui';
import { generateBlockKey, type ContentBlock } from '../../lib/chatUtils';
import { useTypewriter } from '../../hooks/useTypewriter';
import { useI18n } from '../../i18n';
import { isQuietReply } from '../../lib/quietReply';
import { InlineSurface } from '../a2ui/InlineSurface';
import { CodeBlockComponent } from './CodeBlockComponent';
import { LogBlock } from './LogBlock';
import { MarkdownRenderer } from './MarkdownRenderer';
import { parseSubAgentArgs, SubAgentCallBlock, type SubAgentStatus } from './SubAgentCallBlock';
import { parseSubAgentResult } from './subAgentResult';
import { ToolCallBlock } from './ToolCallBlock';
import { pickToolRunningSurface, runningSurfaceClass, ToolGroupIcon } from './toolGroupIcon';
import { RunningEffect } from './RunningEffect';
import type {
  PermissionPrompt,
  ToolPermissionDecision,
  ToolCallOutcome,
  ToolPermissionResolution,
} from '../../types/agui';
import { DisclosureChevron } from '../DisclosureChevron';

/** Extract sub-agent task_id from agent tool output text. */

export const ToolSequenceGroup: React.FC<{
  tools: Array<{
    toolCallId?: string;
    toolName: string;
    toolArgs?: string;
    output?: string;
    approvalState?: 'pending' | 'denied' | undefined;
    onApprove?: (remember: ApprovalRememberScope) => void;
    onDeny?: () => void;
    permission?: PermissionPrompt;
    permissionDecision?: ToolPermissionDecision;
    permissionResolution?: ToolPermissionResolution;
    outcome?: ToolCallOutcome;
  }>;
  isStreaming?: boolean;
  toolApprovalPolicy?: Record<string, string>;
  onRemoveApprovalPolicy?: (toolName: string) => void;
  onForceWebContext?: (contextId: string) => void;
}> = ({ tools, isStreaming, toolApprovalPolicy, onRemoveApprovalPolicy, onForceWebContext }) => {
  const hasPending = tools.some((t) => t.approvalState === 'pending');
  const activeTool = isStreaming ? [...tools].reverse().find((t) => !t.output) : undefined;
  const isAnyRunning = Boolean(activeTool);
  const runningSurfaceKind = activeTool ? pickToolRunningSurface(activeTool.toolName) : 'generic';
  const [expanded, setExpanded] = useState(hasPending);

  useEffect(() => {
    if (hasPending) {
      setExpanded(true);
    }
  }, [hasPending]);

  const shouldGroup = tools.length > 2;

  if (!shouldGroup) {
    return (
      <div className="flex flex-col space-y-1">
        {tools.map((t, i) => {
          const isAutoApproved = toolApprovalPolicy?.[t.toolName] === 'always_allow';
          return (
            <ToolCallBlock
              key={t.toolCallId || i}
              toolName={t.toolName}
              toolArgs={t.toolArgs}
              output={t.output}
              defaultCollapsed={t.approvalState !== 'pending'}
              approvalState={t.approvalState}
              isStreaming={isStreaming}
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
            />
          );
        })}
      </div>
    );
  }

  return (
    <div className="flex flex-col space-y-1">
      <button
        onClick={() => setExpanded(!expanded)}
        className={`tool-group-summary group/tools transition-all ${
          hasPending ? 'active-approval' : ''
        } ${
          isAnyRunning
            ? `${runningSurfaceClass(runningSurfaceKind)} flex w-full border border-neutral-300! dark:border-zinc-600! bg-neutral-50/80 dark:bg-zinc-800/70`
            : 'border border-transparent'
        }`}
      >
        <div
          className={`flex items-center gap-2 w-full min-w-0 ${isAnyRunning ? 'text-brutal-black dark:text-white' : 'text-neutral-500 dark:text-neutral-400 group-hover/tools:text-brutal-black dark:group-hover/tools:text-white transition-colors'}`}
        >
          {!expanded ? (
            <>
              <div className="tool-group-icons">
                {tools.map((t, i) => {
                  if (i > 3) return null;
                  return (
                    <ToolGroupIcon
                      key={i}
                      toolName={t.toolName}
                      approvalState={t.approvalState}
                      isStreaming={isStreaming && !t.output}
                      hasOutput={Boolean(t.output)}
                    />
                  );
                })}
                {tools.length > 4 && (
                  <span className="text-[10px] font-mono font-bold ml-1">+{tools.length - 4}</span>
                )}
              </div>
              <span className="text-[10px] font-mono font-bold uppercase tracking-tight shrink-0">
                {isAnyRunning ? 'Running' : tools.length} Steps
              </span>
            </>
          ) : (
            <span className="text-[10px] font-mono font-bold uppercase tracking-tight shrink-0">
              {isAnyRunning ? 'Running' : 'Hide'} {tools.length} Steps
            </span>
          )}
          {isAnyRunning && <RunningEffect kind={runningSurfaceKind} />}
          <DisclosureChevron
            expanded={expanded}
            className={`w-3 h-3 shrink-0 transition-transform duration-200 ${
              isAnyRunning && runningSurfaceKind !== 'generic' && runningSurfaceKind !== 'browser'
                ? ''
                : 'ml-auto'
            }`}
          />
        </div>
      </button>

      <div
        className={`
        grid transition-[grid-template-rows] duration-300 ease-in-out overflow-hidden w-full
        ${expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}
      `}
      >
        <div className="overflow-hidden min-h-0 min-w-0 w-full ml-1 pl-1.5 space-y-1">
          {tools.map((t, i) => {
            const isAutoApproved = toolApprovalPolicy?.[t.toolName] === 'always_allow';
            return (
              <ToolCallBlock
                key={t.toolCallId || i}
                toolName={t.toolName}
                toolArgs={t.toolArgs}
                output={t.output}
                defaultCollapsed={t.approvalState !== 'pending'}
                approvalState={t.approvalState}
                isStreaming={isStreaming && !t.output}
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
              />
            );
          })}
        </div>
      </div>
    </div>
  );
};

export const StepPills: React.FC<{
  blocks: ContentBlock[];
  messageIndex: number;
  isStreaming?: boolean;
  onToolApproval?: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string
  ) => void;
  toolApprovalPolicy?: Record<string, string>;
  onRemoveApprovalPolicy?: (toolName: string) => void;
  onForceWebContext?: (contextId: string) => void;
}> = ({
  blocks,
  isStreaming,
  onToolApproval,
  toolApprovalPolicy,
  onRemoveApprovalPolicy,
  onForceWebContext,
}) => {
  const tools = blocks
    .filter((b) => b.type === 'toolCall')
    .map((b, bi) => {
      const hasOutput = !!b.content;
      const isActionablyPending =
        b.approvalState === 'pending' && !hasOutput && !!b.approvalId && !!isStreaming;
      const effectiveApprovalState = isActionablyPending
        ? 'pending'
        : b.approvalState === 'denied' || (b.approvalState === 'pending' && !hasOutput)
          ? 'denied'
          : undefined;
      return {
        toolCallId: b.toolCallId || `historical-${bi}`,
        toolName: b.toolName || 'unknown',
        toolArgs: b.toolArgs,
        output: b.content || undefined,
        approvalState: effectiveApprovalState as 'pending' | 'denied' | undefined,
        onApprove:
          isActionablyPending && b.approvalId && onToolApproval
            ? (remember: ApprovalRememberScope) =>
                onToolApproval(b.approvalId!, b.toolCallId || '', true, remember, b.toolName)
            : undefined,
        onDeny:
          isActionablyPending && b.approvalId && onToolApproval
            ? () => onToolApproval(b.approvalId!, b.toolCallId || '', false, null, b.toolName)
            : undefined,
      };
    });

  if (tools.length === 0) return null;
  return (
    <ToolSequenceGroup
      tools={tools}
      isStreaming={isStreaming}
      toolApprovalPolicy={toolApprovalPolicy}
      onRemoveApprovalPolicy={onRemoveApprovalPolicy}
      onForceWebContext={onForceWebContext}
    />
  );
};

/** A background turn that reported nothing: kept in history, shown as a quiet line. */
const QuietReplyNote: React.FC = () => {
  const { t } = useI18n();
  return (
    <div className="text-[11px] font-mono text-neutral-500 dark:text-neutral-400">
      {t('chatMessage.quietReply')}
    </div>
  );
};

const StreamingMarkdownBlock: React.FC<{
  content: string;
  isLastBlock: boolean;
  showCursor: boolean;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
}> = ({ content, isLastBlock, showCursor, onFileClick }) => {
  const typedContent = useTypewriter(content, isLastBlock);
  const renderedContent = isLastBlock ? typedContent : content;

  return (
    <MarkdownRenderer
      content={renderedContent}
      onFileClick={onFileClick}
      isStreaming={isLastBlock}
      caret={isLastBlock && showCursor}
    />
  );
};

export const StreamingContent: React.FC<{
  blocks: ContentBlock[];
  messageIndex: number;
  showCursor?: boolean;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
}> = ({ blocks, messageIndex, showCursor = true, onFileClick }) => {
  return (
    <>
      {blocks.map((b, bi) => {
        const blockKey = generateBlockKey(b, bi, messageIndex);
        const isLastBlock = bi === blocks.length - 1;

        if (b.type === 'markdown') {
          return (
            <StreamingMarkdownBlock
              key={blockKey}
              content={b.content}
              isLastBlock={isLastBlock}
              showCursor={showCursor}
              onFileClick={onFileClick}
            />
          );
        } else if (b.type === 'log') {
          return <LogBlock key={blockKey} title={b.title} content={b.content} />;
        } else if (b.type === 'toolCall') {
          return null;
        } else if (b.type === 'code') {
          return (
            <CodeBlockComponent
              key={blockKey}
              lang={b.lang || 'text'}
              content={b.content}
              isStreaming={isLastBlock}
              showCursor={showCursor}
            />
          );
        } else {
          return (
            <CodeBlockComponent
              key={blockKey}
              lang={(b as any).lang}
              content={b.content}
              isStreaming={isLastBlock}
              showCursor={showCursor}
            />
          );
        }
      })}
    </>
  );
};

export const StaticContent: React.FC<{
  blocks: ContentBlock[];
  messageIndex: number;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  onToolApproval?: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string
  ) => void;
  toolApprovalPolicy?: Record<string, string>;
  onRemoveApprovalPolicy?: (toolName: string) => void;
  onInlineAction?: (surfaceId: string, action: string, context: Record<string, unknown>) => void;
  /** The user has written since this message, so its question forms are answered. */
  repliedTo?: boolean;
  subAgentTasks?: Record<
    string,
    { status: SubAgentStatus; resultSummary?: string; error?: string }
  >;
  onOpenSubAgentSidebar?: (taskId: string) => void;
  onStopSubAgent?: (taskId: string) => void;
  onForceWebContext?: (contextId: string) => void;
  inActivityRail?: boolean;
}> = ({
  blocks,
  messageIndex,
  onFileClick,
  onToolApproval,
  toolApprovalPolicy,
  onRemoveApprovalPolicy,
  onInlineAction,
  repliedTo = false,
  subAgentTasks,
  onOpenSubAgentSidebar,
  onStopSubAgent,
  onForceWebContext,
  inActivityRail,
}) => {
  return (
    <>
      {blocks.map((b, bi) => {
        const blockKey = generateBlockKey(b, bi, messageIndex);
        if (b.type === 'markdown') {
          if (isQuietReply(b.content)) return <QuietReplyNote key={blockKey} />;
          return <MarkdownRenderer key={blockKey} content={b.content} onFileClick={onFileClick} />;
        } else if (b.type === 'log') {
          return <LogBlock key={blockKey} title={b.title} content={b.content} />;
        } else if (b.type === 'a2ui' && b.a2uiSurface) {
          const surface = b.a2uiSurface as A2UISurface;
          return (
            <InlineSurface
              key={blockKey}
              surface={surface}
              answered={repliedTo}
              onAction={(action, context) => onInlineAction?.(surface.id, action, context ?? {})}
            />
          );
        } else if (b.type === 'toolCall') {
          const isPending = b.approvalState === 'pending' && !b.content;
          const effectiveApprovalState = (
            isPending ? 'pending' : b.approvalState === 'denied' ? 'denied' : undefined
          ) as 'pending' | 'denied' | undefined;
          const isAutoApproved = toolApprovalPolicy?.[b.toolName || ''] === 'always_allow';

          if (b.toolName === 'agent') {
            const persisted = parseSubAgentResult(b.content || undefined);
            const taskId = persisted.taskId;
            const taskState = taskId ? subAgentTasks?.[taskId] : undefined;
            const args = parseSubAgentArgs(b.toolArgs);
            // The tool returning is not the sub-agent finishing: a background
            // spawn returns 'queued' while the run continues. Prefer the status
            // the result actually recorded, so a still-running task stays
            // non-terminal and keeps being polled instead of being frozen as
            // 'completed' by the mere presence of output.
            const defaultStatus = persisted.status ?? (b.content ? 'completed' : 'running');
            return (
              <SubAgentCallBlock
                key={blockKey}
                taskId={taskId}
                description={args.description}
                toolsAllowed={args.toolsAllowed}
                runInBackground={args.runInBackground}
                toolCallId={b.toolCallId}
                status={taskState?.status ?? defaultStatus}
                model={persisted.model}
                subagentType={persisted.subagentType}
                resultSummary={taskState?.resultSummary ?? persisted.resultSummary}
                error={taskState?.error ?? persisted.error}
                onOpenSidebar={onOpenSubAgentSidebar}
                onStop={onStopSubAgent}
              />
            );
          }

          return (
            <ToolCallBlock
              key={blockKey}
              toolName={b.toolName || 'unknown'}
              toolArgs={b.toolArgs}
              output={b.content || undefined}
              approvalState={effectiveApprovalState}
              permission={b.permission}
              permissionDecision={b.permissionDecision}
              permissionResolution={b.permissionResolution}
              onApprove={
                isPending && b.approvalId && onToolApproval
                  ? (remember) =>
                      onToolApproval(b.approvalId!, b.toolCallId || '', true, remember, b.toolName)
                  : undefined
              }
              onDeny={
                isPending && b.approvalId && onToolApproval
                  ? () => onToolApproval(b.approvalId!, b.toolCallId || '', false, null, b.toolName)
                  : undefined
              }
              defaultCollapsed={!isPending}
              isAutoApproved={isAutoApproved}
              onRemovePolicy={onRemoveApprovalPolicy}
              onForceWebContext={onForceWebContext}
              toolCallId={b.toolCallId}
              inActivityRail={inActivityRail}
            />
          );
        } else {
          return <CodeBlockComponent key={blockKey} lang={(b as any).lang} content={b.content} />;
        }
      })}
    </>
  );
};
