import React from 'react';
import { ShieldCheckIcon } from '@heroicons/react/24/outline';
import { BrutalSelect } from '../BrutalSelect';
import { BrutalButton } from '../BrutalButton';
import { useI18n } from '../../i18n';
import type { AGUIPart, ApprovalRememberScope, PermissionAction } from '../../types/agui';
import { isImeComposing } from '../../lib/ime';
import { detectDesktopPlatform } from '../../lib/titleBarPlatform';
import { normalizeToolName } from './toolSummary';
import {
  loadSavedExplanation,
  usePermissionExplanation,
} from '../../hooks/chat/permissionExplanations';

interface PermissionApprovalDockProps {
  parts: AGUIPart[];
  verification?: { retry?: () => void };
  chatId?: string | null;
  onDecision: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string,
    actionId?: string,
    feedback?: string
  ) => void;
}

interface PendingApproval {
  approvalId: string;
  toolCallId: string;
  toolName: string;
  args: Record<string, unknown>;
  actions: PermissionAction[];
  reason?: string;
  risk?: string;
  source?: string;
  confidence?: 'low' | 'medium' | 'high' | number | null;
  reviewerModel?: string | null;
  riskCategories: string[];
}

function parseArgs(raw: string | undefined): Record<string, unknown> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : {};
  } catch {
    return { input: raw };
  }
}

export function getPendingApprovals(parts: AGUIPart[]): PendingApproval[] {
  return parts.flatMap((part) => {
    if (
      part.type !== 'tool' ||
      part.state !== 'approval-requested' ||
      !part.approvalId ||
      !part.toolCallId ||
      !part.permission
    ) {
      return [];
    }
    return [
      {
        approvalId: part.approvalId,
        toolCallId: part.toolCallId,
        toolName: part.toolName || 'unknown',
        args: parseArgs(part.args),
        actions: part.permission.actions || [],
        reason: part.permission.reason,
        risk: part.permission.risk,
        source: part.permissionDecision?.source || part.permission.source,
        confidence:
          part.permissionDecision?.confidence ??
          (typeof part.permission.metadata?.confidence === 'number' ||
          part.permission.metadata?.confidence === 'low' ||
          part.permission.metadata?.confidence === 'medium' ||
          part.permission.metadata?.confidence === 'high'
            ? part.permission.metadata.confidence
            : null),
        reviewerModel:
          part.permissionDecision?.reviewerModel ??
          (typeof part.permission.metadata?.reviewer_model === 'string'
            ? part.permission.metadata.reviewer_model
            : null),
        riskCategories:
          part.permissionDecision?.riskCategories ??
          (Array.isArray(part.permission.metadata?.risk_categories)
            ? part.permission.metadata.risk_categories.filter(
                (item): item is string => typeof item === 'string'
              )
            : []),
      },
    ];
  });
}

function getActionDisplayOrder(actions: PermissionAction[]): PermissionAction[] {
  const once = actions.filter((action) => action.behavior === 'allow' && action.scope === 'once');
  const persistent = actions.filter(
    (action) => action.behavior === 'allow' && action.scope !== 'once'
  );
  const deny = actions.filter((action) => action.behavior === 'deny');
  return [...once, ...persistent, ...deny];
}

/** A server enum value the locale table does not know yet reads as itself. */
function labelOr(t: (key: string) => string, key: string, fallback: string): string {
  const label = t(key);
  return label === key ? fallback : label;
}

interface RiskTone {
  panel: string;
  chip: string;
}

function riskToneFor(risk: string | undefined): RiskTone {
  switch (risk) {
    case 'high':
    case 'critical':
      return {
        panel: 'border-red-600 bg-red-50 dark:border-red-400 dark:bg-red-950/30',
        chip: 'text-red-700 dark:text-red-400',
      };
    case 'medium':
      return {
        panel: 'border-amber-500 bg-amber-50 dark:border-amber-400 dark:bg-amber-950/25',
        chip: 'text-neutral-500 dark:text-neutral-400',
      };
    default:
      return {
        panel: 'border-neutral-400 bg-neutral-50 dark:border-zinc-500 dark:bg-zinc-800/60',
        chip: 'border-neutral-500 bg-white text-neutral-700 dark:border-zinc-500 dark:bg-zinc-900 dark:text-neutral-200',
      };
  }
}

interface ActionCommand {
  command: string;
  isPrefix: boolean;
}

/** The page code a browser_action run_js call asks to run, with its site. */
function browserScript(
  toolName: string,
  args: Record<string, unknown>
): { site: string; code: string } | null {
  if (normalizeToolName(toolName) !== 'browser_action' || args.command !== 'run_js') return null;
  const code = Array.isArray(args.arguments) ? args.arguments[0] : undefined;
  return {
    site: typeof args.site === 'string' ? args.site : '',
    code: typeof code === 'string' ? code : '',
  };
}

function siteHost(site: string): string {
  try {
    return new URL(site).host;
  } catch {
    return site;
  }
}

function getActionSite(action: PermissionAction): string | null {
  for (const update of action.permissionUpdates ?? []) {
    const value = (update.payload.matcher as { value?: unknown } | undefined)?.value;
    const site = (value as { site?: unknown } | undefined)?.site;
    if (update.type === 'add_rule' && typeof site === 'string') return site;
  }
  return null;
}

function getActionCommand(action: PermissionAction): ActionCommand | null {
  for (const update of action.permissionUpdates ?? []) {
    if (update.type !== 'add_rule') continue;
    const matcher = update.payload.matcher;
    if (!matcher || typeof matcher !== 'object' || Array.isArray(matcher)) continue;

    const matcherRecord = matcher as Record<string, unknown>;
    if (matcherRecord.type === 'exact_input') {
      const value = matcherRecord.value;
      if (!value || typeof value !== 'object' || Array.isArray(value)) continue;
      if ('site' in value) continue;
      const command = (value as Record<string, unknown>).command;
      if (typeof command === 'string' && command.trim()) {
        return { command: command.trim(), isPrefix: false };
      }
    } else if (matcherRecord.type === 'command_prefix') {
      const value = matcherRecord.value;
      if (typeof value === 'string' && value.trim()) {
        return { command: value.trim(), isPrefix: true };
      }
    }
  }
  return null;
}

const ApprovalCard: React.FC<{
  approval: PendingApproval;
  verification?: PermissionApprovalDockProps['verification'];
  onDecision: PermissionApprovalDockProps['onDecision'];
}> = ({ approval, verification, onDecision }) => {
  const { t } = useI18n();
  const isMac = React.useMemo(
    () => detectDesktopPlatform(navigator.userAgent, navigator.platform) === 'macos',
    []
  );
  const explanation = usePermissionExplanation(approval.toolCallId);
  const [feedback, setFeedback] = React.useState('');
  const editingFeedback = feedback.trim().length > 0;
  const [selectedActionId, setSelectedActionId] = React.useState('');
  const feedbackInputRef = React.useRef<HTMLInputElement>(null);
  const displayName = normalizeToolName(approval.toolName).replace(/_/g, ' ');
  const description =
    typeof approval.args.description === 'string' ? approval.args.description.trim() : '';
  const script = browserScript(approval.toolName, approval.args);
  const promptAction = script
    ? t('permissionDock.runScript', { site: siteHost(script.site) })
    : description
      ? `${description.charAt(0).toLowerCase()}${description.slice(1)}`
      : t('permissionDock.useTool', { tool: displayName });
  const command =
    typeof approval.args.content === 'string'
      ? approval.args.content
      : typeof approval.args.command === 'string'
        ? approval.args.command
        : '';
  const filePath =
    typeof approval.args.file_path === 'string'
      ? approval.args.file_path
      : typeof approval.args.path === 'string'
        ? approval.args.path
        : '';
  const detail = script
    ? script.code
    : command || filePath || JSON.stringify(approval.args, null, 2);
  // A site's own code can do anything the user can there, which says more
  // than the engine's generic reason.
  const reason = script
    ? t('permissionDock.scriptReason', { site: siteHost(script.site) })
    : explanation?.text || approval.reason;
  const explaining = !script && !!explanation && !explanation.done;
  const riskTone = riskToneFor(approval.risk);
  const riskText = approval.risk
    ? t('permissionDock.riskLabel', {
        risk: labelOr(t, `permissionDock.riskLevels.${approval.risk}`, approval.risk),
      })
    : null;
  const orderedActions = React.useMemo(
    () =>
      getActionDisplayOrder(approval.actions).filter(
        (action) =>
          approval.source !== 'auto_classifier' ||
          action.scope === 'once' ||
          action.behavior === 'deny'
      ),
    [approval.actions, approval.source]
  );

  const allowActions = orderedActions.filter((action) => action.behavior === 'allow');
  const selectedAction =
    allowActions.find((action) => action.id === selectedActionId) ?? allowActions[0];
  const cancelFeedback = (): void => {
    setFeedback('');
    requestAnimationFrame(() => feedbackInputRef.current?.focus());
  };

  const submitAction = React.useCallback(
    (action: PermissionAction, actionFeedback?: string) => {
      if (verification) return;
      onDecision(
        approval.approvalId,
        approval.toolCallId,
        action.behavior === 'allow',
        action.scope === 'session' || action.scope === 'global' ? action.scope : null,
        approval.toolName,
        action.id,
        action.behavior === 'deny' ? actionFeedback?.trim() || undefined : undefined
      );
    },
    [approval, onDecision, verification]
  );

  const selectAction = React.useCallback(
    (action: PermissionAction) => {
      submitAction(action);
    },
    [submitAction]
  );

  const rejectAction = orderedActions.find((action) => action.behavior === 'deny');
  React.useEffect(() => {
    if (editingFeedback || verification) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      const target = event.target as HTMLElement | null;
      const isTyping =
        target?.tagName === 'INPUT' || target?.tagName === 'TEXTAREA' || target?.isContentEditable;
      if (isTyping) return;

      if ((event.ctrlKey || (isMac && event.metaKey)) && event.key === 'Enter') {
        const allowOnce = selectedAction;
        if (allowOnce) {
          event.preventDefault();
          selectAction(allowOnce);
        }
        return;
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [selectedAction, selectAction, editingFeedback, isMac, verification]);

  const actionLabel = (action: PermissionAction): string => {
    if (action.scope === 'once') return t('permissionDock.once');
    const site = getActionSite(action);
    if (site) {
      return t(
        action.scope === 'session' ? 'permissionDock.siteSession' : 'permissionDock.siteAlways',
        { site: siteHost(site) }
      );
    }
    const commandRule = getActionCommand(action);
    if (commandRule && !commandRule.isPrefix) {
      return t(
        action.scope === 'session'
          ? 'permissionDock.commandSession'
          : 'permissionDock.commandAlways'
      );
    }
    return action.label;
  };

  return (
    <section className="mx-auto w-full max-w-5xl animate-brutal-drop overflow-hidden border border-neutral-300 bg-white font-sans text-neutral-900 shadow-lg dark:border-zinc-700 dark:bg-zinc-900 dark:text-white">
      <div className="flex items-start gap-2 px-4 pt-3">
        <ShieldCheckIcon
          className="mt-1 h-4 w-4 shrink-0 text-neutral-600 dark:text-zinc-300"
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1 text-[13px] font-medium leading-6">
          {t('permissionDock.title', {
            action: promptAction,
          })}
        </div>
        {/* A described call reads as its description alone ("May I list the
            files?"), so name the tool itself: that is what the user approves. */}
        {description && (
          <span
            className="mt-0.5 max-w-[25%] truncate px-1.5 py-0.5 font-mono text-[10.5px] text-neutral-500 dark:text-neutral-400"
            title={approval.toolName}
          >
            {displayName}
          </span>
        )}
      </div>

      {/* Only the command scrolls: it is what runs long, and capping it keeps
          the reason and the decision buttons on screen. */}
      {detail && (
        <pre className="scrollbar-on-hover mx-4 mt-3 max-h-28 overflow-y-auto whitespace-pre-wrap wrap-break-word border border-neutral-200 bg-neutral-50 px-3 py-2.5 font-mono text-[12px] leading-5 text-neutral-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-200">
          {detail}
        </pre>
      )}

      {reason && (
        // The reason is why the user is being asked at all, so it reads at body
        // size and wraps in full instead of an ellipsised footnote; the risk
        // level tints it so a high-risk call does not look like a routine one.
        <div className="mx-4 mt-3 min-w-0">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            {riskText && (
              <span className={`shrink-0 text-[11px] font-medium ${riskTone.chip}`}>
                {riskText}
              </span>
            )}
          </div>
          <p
            aria-busy={explaining}
            className="mt-1.5 whitespace-pre-wrap wrap-break-word text-[12px] leading-5 text-neutral-800 dark:text-neutral-100"
          >
            {reason}
            {explaining && (
              <span
                aria-hidden="true"
                className="ml-0.5 inline-block h-3 w-1 animate-pulse bg-neutral-400 align-middle dark:bg-zinc-500"
              />
            )}
          </p>
        </div>
      )}

      <div className="permission-dock-controls mx-4 mb-3 mt-4 border-t border-neutral-200 pt-3 dark:border-zinc-700">
        {verification && (
          <div
            role="status"
            className="flex h-9 items-center gap-2 text-xs text-neutral-500 dark:text-neutral-400"
          >
            {verification.retry ? (
              <>
                {t('permissionDock.checkFailed')}
                <BrutalButton size="xs" onClick={verification.retry}>
                  {t('common.retry')}
                </BrutalButton>
              </>
            ) : (
              t('permissionDock.checking')
            )}
          </div>
        )}
        <div
          className={
            verification ? 'hidden' : 'permission-dock-persistent flex h-full items-center gap-3'
          }
        >
          {rejectAction && (
            <input
              ref={feedbackInputRef}
              type="text"
              value={feedback}
              aria-label={t('permissionDock.feedback')}
              onChange={(event) => setFeedback(event.target.value)}
              onKeyDown={(event) => {
                if (isImeComposing(event)) return;
                if (event.key === 'Escape') {
                  event.preventDefault();
                  cancelFeedback();
                }
                if (event.key === 'Enter' && feedback.trim()) {
                  event.preventDefault();
                  if (rejectAction) submitAction(rejectAction, feedback);
                }
              }}
              placeholder={t('permissionDock.feedbackPlaceholder')}
              className="h-9 min-w-0 flex-1 border border-neutral-300 bg-white px-2.5 text-xs outline-hidden focus:border-neutral-500 dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:focus:border-zinc-400"
            />
          )}
          <div className="permission-dock-action-slot ml-auto flex shrink-0 justify-end">
            {editingFeedback && rejectAction ? (
              <div
                key="feedback"
                className="permission-dock-transition flex h-full items-center gap-2"
              >
                <button
                  type="button"
                  disabled={!feedback.trim()}
                  onClick={() => submitAction(rejectAction, feedback)}
                  className="h-9 shrink-0 border border-zinc-900 bg-zinc-900 px-3 text-xs text-white transition-colors hover:bg-zinc-800 disabled:opacity-35 dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-200"
                >
                  {t('permissionDock.rejectSend')}
                </button>
                <button
                  type="button"
                  onClick={cancelFeedback}
                  aria-label={t('permissionDock.cancelFeedback')}
                  className="h-9 w-9 shrink-0 text-lg text-neutral-500 hover:bg-neutral-100 dark:hover:bg-zinc-800"
                >
                  ×
                </button>
              </div>
            ) : (
              <div
                key="actions"
                className="permission-dock-transition flex h-full flex-wrap items-center justify-end gap-2"
              >
                {rejectAction && (
                  <>
                    <button
                      type="button"
                      onClick={() => selectAction(rejectAction)}
                      className="min-h-9 border border-neutral-300 px-3 py-1.5 text-xs text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:text-zinc-200 dark:hover:bg-zinc-800"
                    >
                      {t('permissionDock.decline')}
                    </button>
                  </>
                )}{' '}
                {selectedAction && (
                  <div className="flex min-w-0 items-stretch border border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900">
                    <button
                      type="button"
                      onClick={() => selectAction(selectedAction)}
                      className="flex min-h-8 min-w-0 items-center gap-2 px-3 py-1.5 text-xs transition-colors hover:bg-zinc-800 dark:hover:bg-zinc-200"
                    >
                      {selectedAction.scope === 'once'
                        ? t('permissionDock.allow')
                        : actionLabel(selectedAction)}
                      <span className="font-mono text-[10px] opacity-65">
                        {t(isMac ? 'permissionDock.cmdEnter' : 'permissionDock.ctrlEnter')}
                      </span>
                    </button>
                    {allowActions.length > 1 && (
                      <BrutalSelect
                        value={selectedAction.id}
                        onChange={setSelectedActionId}
                        ariaLabel={t('permissionDock.allowOptions')}
                        menuAlign="end"
                        options={allowActions.map((action) => ({
                          value: action.id,
                          label: actionLabel(action),
                        }))}
                        variant="ghost"
                        dropUp
                        className="w-9 shrink-0 border-l border-white/25 dark:border-zinc-900/25"
                        buttonClassName="h-full! px-2! py-1.5! text-white! dark:text-zinc-900! [&>span]:sr-only hover:bg-white/10! dark:hover:bg-black/10!"
                        dropdownClassName="permission-scope-menu min-w-64!"
                      />
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
};

export const PermissionApprovalDock: React.FC<PermissionApprovalDockProps> = ({
  parts,
  chatId,
  verification,
  onDecision,
}) => {
  const [approval] = React.useMemo(() => getPendingApprovals(parts), [parts]);
  const toolCallId = approval?.toolCallId;
  React.useEffect(() => {
    if (chatId && toolCallId) void loadSavedExplanation(chatId, toolCallId);
  }, [chatId, toolCallId]);
  if (!approval) return null;

  return (
    <div className="pb-1 pr-1">
      <ApprovalCard
        key={approval.approvalId}
        approval={approval}
        verification={verification}
        onDecision={onDecision}
      />
    </div>
  );
};
