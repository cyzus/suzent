import { useI18n } from '../../i18n';
import React, { useCallback, useEffect, useState } from 'react';
import { ArrowPathIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  addA2AAgent,
  cancelA2AOutboundTask,
  fetchA2AAgents,
  fetchA2AInboundTasks,
  fetchA2AOutboundTasks,
  fetchA2AStatus,
  fetchPeers,
  refreshA2AAgent,
  refreshA2AOutboundTask,
  removeA2AAgent,
  saveA2AStatus,
  sendToA2AAgent,
  setA2AAgentEnabled,
  type A2AAgent,
  type A2AInboundTask,
  type A2AOutboundTask,
  type A2AStatus,
  type A2ATaskState,
  type ControlledPeer,
} from '../../lib/api';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalOnOff } from '../BrutalOnOff';
import { SettingsHeader } from './SettingsHeader';
import {
  SectionCardHeader,
  SettingsCard,
  SettingsPage,
  SettingsListAction,
  SettingsListItem,
} from './SettingsCard';
import { relativeTime } from '../../lib/chatUtils';
import { NetworkAccessCard } from './NetworkAccessCard';
import { isImeComposing } from '../../lib/ime';

const POLL_MS = 4000;

/**
 * How each mesh member was reached. Suzent peers come from the pairing ritual
 * (mDNS / Tailscale discovery + an operator-approved grant); A2A agents come
 * from a URL and the open standard. Showing this is the point of a unified tab:
 * both are agents you can delegate to, but they are trusted by different means.
 */
type Reach = 'suzent' | 'a2a';

const STATE_TONE: Record<A2ATaskState, string> = {
  submitted: 'bg-neutral-400',
  working: 'bg-neutral-900 dark:bg-zinc-200',
  'input-required': 'bg-amber-500/80',
  'auth-required': 'bg-amber-500/80',
  completed: 'bg-emerald-500/80',
  canceled: 'bg-neutral-400',
  failed: 'bg-red-500/80',
  rejected: 'bg-red-500/80',
  unknown: 'bg-neutral-400',
};

/** States where the task is still ours to act on — never auto-hidden. */
function isLive(state: A2ATaskState): boolean {
  return ['submitted', 'working', 'input-required', 'auth-required'].includes(state);
}

function ReachBadge({ reach }: { reach: Reach }): React.ReactElement {
  const isSuzent = reach === 'suzent';
  return (
    <span
      className={`px-2 py-0.5 text-[11px] font-medium border ${
        isSuzent
          ? 'border-neutral-300 bg-neutral-100 text-neutral-800 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-200'
          : 'border-neutral-200 bg-neutral-50 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400'
      }`}
      title={
        isSuzent
          ? 'A paired Suzent device, found by LAN/Tailscale discovery and approved by you'
          : 'An external agent reached over the open A2A protocol'
      }
    >
      {isSuzent ? 'Suzent peer' : 'A2A'}
    </span>
  );
}

function StatePill({ state }: { state: A2ATaskState }): React.ReactElement {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-600 dark:text-zinc-300">
      <span className={`h-1.5 w-1.5 rounded-full ${STATE_TONE[state]}`} />
      {state}
    </span>
  );
}

/** A task paused on `input-required`: the remote agent asked us something. */
function AnswerPrompt({
  task,
  busy,
  onAnswer,
}: {
  task: A2AOutboundTask;
  busy: boolean;
  onAnswer: (text: string) => void;
}): React.ReactElement {
  const [draft, setDraft] = useState('');
  return (
    <div className="mt-2 border border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-950/30 p-3">
      <p className="text-sm mb-2">
        <span className="font-bold uppercase text-[11px] mr-2">Needs your answer</span>
        {task.message || '(the agent did not say what it needs)'}
      </p>
      <div className="flex gap-2">
        <input
          className="flex-1 px-2 py-1 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 text-sm focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
          placeholder="Answer the agent…"
          value={draft}
          disabled={busy}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (isImeComposing(e)) return;
            if (e.key === 'Enter' && draft.trim()) onAnswer(draft.trim());
          }}
        />
        <SettingsListAction
          tone="blue"
          disabled={busy || !draft.trim()}
          onClick={() => draft.trim() && onAnswer(draft.trim())}
        >
          Send
        </SettingsListAction>
      </div>
    </div>
  );
}

export function MeshTab(): React.ReactElement {
  const { t } = useI18n();
  const [status, setStatus] = useState<A2AStatus | null>(null);
  const [agents, setAgents] = useState<A2AAgent[]>([]);
  const [peers, setPeers] = useState<ControlledPeer[]>([]);
  const [outbound, setOutbound] = useState<A2AOutboundTask[]>([]);
  const [inbound, setInbound] = useState<A2AInboundTask[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [addUrl, setAddUrl] = useState('');
  const [addToken, setAddToken] = useState('');
  const [showCard, setShowCard] = useState(false);
  const [delegateTo, setDelegateTo] = useState<string | null>(null);
  const [delegateText, setDelegateText] = useState('');

  const refresh = useCallback(async () => {
    const [s, a, p, o, i] = await Promise.all([
      fetchA2AStatus(),
      fetchA2AAgents(),
      fetchPeers(),
      fetchA2AOutboundTasks(),
      fetchA2AInboundTasks(),
    ]);
    setStatus(s);
    setAgents(a);
    // The user's own computers live under Devices; Mesh is for other agents.
    setPeers(p.filter((peer) => !peer.device_key));
    setOutbound(o);
    setInbound(i);
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  const act = useCallback(
    async (key: string, fn: () => Promise<void>) => {
      setBusy(key);
      setError(null);
      try {
        await fn();
        await refresh();
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setBusy(null);
      }
    },
    [refresh]
  );

  const handleAdd = () =>
    act('add', async () => {
      await addA2AAgent(addUrl.trim(), addToken.trim());
      setAddUrl('');
      setAddToken('');
    });

  const handleDelegate = (agentId: string) =>
    act(`send:${agentId}`, async () => {
      await sendToA2AAgent(agentId, delegateText.trim());
      setDelegateText('');
      setDelegateTo(null);
    });

  const handleAnswer = (task: A2AOutboundTask, text: string) =>
    act(`answer:${task.task_id}`, async () => {
      await sendToA2AAgent(task.agent_id, text, { taskId: task.task_id });
    });

  const liveTasks = outbound.filter((t) => isLive(t.state));
  const settledTasks = outbound.filter((t) => !isLive(t.state)).slice(0, 8);

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.categories.mesh')} />

      {error && (
        <div className="border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200">
          {error}
        </div>
      )}

      {/* ─── Network access (canonical home) ────────────────────── */}
      <NetworkAccessCard />

      {/* ─── This device's identity ─────────────────────────────── */}
      <SettingsCard>
        <SectionCardHeader
          className={status?.enabled ? 'mb-3' : 'mb-0!'}
          iconTone="black"
          title="This device"
          description={
            status
              ? `${status.name} · ${status.environment} · ${t(status.enabled ? 'settings.concise.meshPublished' : 'settings.concise.meshHidden')}`
              : undefined
          }
          actions={
            <BrutalOnOff
              checked={!!status?.enabled}
              disabled={busy === 'publish'}
              onChange={(enabled) =>
                act('publish', async () => {
                  setStatus(await saveA2AStatus({ enabled }));
                })
              }
            />
          }
        />

        {status?.enabled && (
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <code className="text-xs break-all text-neutral-500 dark:text-neutral-400">
                {status.card_url}
              </code>
              <SettingsListAction onClick={() => setShowCard((v) => !v)}>
                {showCard ? 'Hide card' : 'View card'}
              </SettingsListAction>
            </div>
            {showCard && (
              <pre className="text-[11px] leading-relaxed overflow-x-auto bg-neutral-50 dark:bg-zinc-900 border border-neutral-200 dark:border-zinc-700 p-3">
                {JSON.stringify(status.card, null, 2)}
              </pre>
            )}
          </div>
        )}
      </SettingsCard>

      {/* ─── Live delegated tasks ───────────────────────────────── */}
      {(liveTasks.length > 0 || settledTasks.length > 0) && (
        <SettingsCard>
          <SectionCardHeader iconTone="blue" title="Delegated work" />
          <div className="space-y-3">
            {liveTasks.map((task) => (
              <SettingsListItem key={`${task.agent_id}:${task.task_id}`}>
                <div className="p-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <StatePill state={task.state} />
                        <span className="font-bold text-sm truncate">{task.agent_name}</span>
                      </div>
                      {task.prompt && (
                        <p className="text-xs text-neutral-500 dark:text-neutral-400 mt-1 truncate">
                          {task.prompt}
                        </p>
                      )}
                    </div>
                    <div className="flex gap-2">
                      <SettingsListAction
                        disabled={busy === `refresh:${task.task_id}`}
                        onClick={() =>
                          act(`refresh:${task.task_id}`, async () => {
                            await refreshA2AOutboundTask(task.agent_id, task.task_id);
                          })
                        }
                      >
                        Refresh
                      </SettingsListAction>
                      <SettingsListAction
                        tone="red"
                        disabled={busy === `cancel:${task.task_id}`}
                        onClick={() =>
                          act(`cancel:${task.task_id}`, async () => {
                            await cancelA2AOutboundTask(task.agent_id, task.task_id);
                          })
                        }
                      >
                        Cancel
                      </SettingsListAction>
                    </div>
                  </div>
                  {(task.state === 'input-required' || task.state === 'auth-required') && (
                    <AnswerPrompt
                      task={task}
                      busy={busy === `answer:${task.task_id}`}
                      onAnswer={(text) => handleAnswer(task, text)}
                    />
                  )}
                </div>
              </SettingsListItem>
            ))}

            {settledTasks.map((task) => (
              <div
                key={`${task.agent_id}:${task.task_id}`}
                className="flex items-center justify-between gap-3 px-3 py-2 border border-neutral-200 dark:border-zinc-700"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <StatePill state={task.state} />
                  <span className="text-sm truncate">{task.agent_name}</span>
                  <span className="text-xs text-neutral-500 dark:text-neutral-400 truncate">
                    {task.prompt}
                  </span>
                </div>
                <span className="text-[11px] text-neutral-500 dark:text-neutral-400 shrink-0">
                  {relativeTime(task.updated_at)}
                </span>
              </div>
            ))}
          </div>
        </SettingsCard>
      )}

      {/* ─── Mesh members ───────────────────────────────────────── */}
      <SettingsCard>
        <SectionCardHeader
          iconTone="blue"
          title={t('settings.concise.meshMembers')}
          description={t('settings.concise.meshDiscovery')}
        />

        {(peers.length > 0 || agents.length > 0) && (
          <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
            {peers.map((peer) => (
              <div
                key={peer.peer_id}
                className="flex items-center justify-between gap-3 px-3.5 py-2.5"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <ReachBadge reach="suzent" />
                  <span className="font-semibold text-sm truncate">
                    {peer.name || peer.base_url}
                  </span>
                  <code className="text-[11px] text-neutral-500 dark:text-neutral-400 truncate">
                    {peer.base_url}
                  </code>
                </div>
                <span className="text-xs text-neutral-500 dark:text-zinc-400 shrink-0">
                  {peer.mode === 'trigger' ? 'ready' : peer.mode}
                </span>
              </div>
            ))}

            {agents.map((agent) => (
              <div key={agent.agent_id} className="px-3.5 py-3">
                <div className="flex items-center justify-between gap-3 flex-wrap">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <ReachBadge reach="a2a" />
                      <span className="font-semibold text-sm truncate">{agent.name}</span>
                      {agent.has_token && (
                        <span className="text-[11px] text-neutral-500 dark:text-zinc-400">
                          keyed
                        </span>
                      )}
                    </div>
                    <code className="text-[11px] text-neutral-500 dark:text-neutral-400 break-all">
                      {agent.base_url}
                    </code>
                    {agent.card?.skills?.length ? (
                      <p className="text-xs text-neutral-500 dark:text-neutral-400 mt-0.5">
                        {agent.card.skills.map((s) => s.name).join(' · ')}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <BrutalOnOff
                      size="sm"
                      checked={agent.enabled}
                      disabled={busy === `toggle:${agent.agent_id}`}
                      onChange={(enabled) =>
                        act(`toggle:${agent.agent_id}`, async () => {
                          await setA2AAgentEnabled(agent.agent_id, enabled);
                        })
                      }
                    />
                    <SettingsListAction
                      tone="blue"
                      onClick={() =>
                        setDelegateTo(delegateTo === agent.agent_id ? null : agent.agent_id)
                      }
                    >
                      Delegate
                    </SettingsListAction>
                    <BrutalIconButton
                      variant="ghost"
                      disabled={busy === `refresh-agent:${agent.agent_id}`}
                      onClick={() =>
                        act(`refresh-agent:${agent.agent_id}`, async () => {
                          await refreshA2AAgent(agent.agent_id);
                        })
                      }
                      label="Refresh"
                    >
                      <ArrowPathIcon
                        className={`h-3.5 w-3.5 ${busy === `refresh-agent:${agent.agent_id}` ? 'animate-spin' : ''}`}
                        aria-hidden="true"
                      />
                    </BrutalIconButton>
                    <BrutalIconButton
                      variant="ghost"
                      disabled={busy === `remove:${agent.agent_id}`}
                      onClick={() =>
                        act(`remove:${agent.agent_id}`, async () => {
                          await removeA2AAgent(agent.agent_id);
                        })
                      }
                      label={t('common.remove')}
                      className="text-neutral-400 hover:bg-red-50! hover:text-red-600! dark:text-zinc-500 dark:hover:bg-red-950/30! dark:hover:text-red-400!"
                    >
                      <TrashIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </BrutalIconButton>
                  </div>
                </div>

                {delegateTo === agent.agent_id && (
                  <div className="mt-3 flex gap-2">
                    <input
                      className="flex-1 px-2 py-1 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 text-sm focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                      placeholder="What should this agent do?"
                      value={delegateText}
                      disabled={busy === `send:${agent.agent_id}`}
                      onChange={(e) => setDelegateText(e.target.value)}
                      onKeyDown={(e) => {
                        if (isImeComposing(e)) return;
                        if (e.key === 'Enter' && delegateText.trim()) {
                          handleDelegate(agent.agent_id);
                        }
                      }}
                    />
                    <SettingsListAction
                      tone="blue"
                      disabled={busy === `send:${agent.agent_id}` || !delegateText.trim()}
                      onClick={() => handleDelegate(agent.agent_id)}
                    >
                      Send
                    </SettingsListAction>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Add by URL — A2A's only universal discovery path. */}
        <div className="mt-4 pt-4 border-t border-neutral-200 dark:border-zinc-700">
          <p className="text-xs font-medium text-neutral-500 dark:text-zinc-400 mb-2">
            Add an external agent
          </p>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              className="flex-1 px-2.5 py-1.5 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 text-xs font-mono focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
              placeholder="https://agent.example.com"
              value={addUrl}
              disabled={busy === 'add'}
              onChange={(e) => setAddUrl(e.target.value)}
              onKeyDown={(e) => {
                if (isImeComposing(e)) return;
                if (e.key === 'Enter' && addUrl.trim()) handleAdd();
              }}
            />
            <input
              className="sm:w-48 px-2.5 py-1.5 border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 text-xs font-mono focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
              placeholder="Token (optional)"
              value={addToken}
              disabled={busy === 'add'}
              onChange={(e) => setAddToken(e.target.value)}
            />
            <BrutalButton
              size="sm"
              surface="flat"
              disabled={busy === 'add' || !addUrl.trim()}
              onClick={handleAdd}
            >
              {busy === 'add' ? 'Fetching…' : 'Add'}
            </BrutalButton>
          </div>
        </div>
      </SettingsCard>

      {/* ─── Inbound work ───────────────────────────────────────── */}
      {inbound.length > 0 && (
        <SettingsCard>
          <SectionCardHeader iconTone="green" title="Work given to you" />
          <div className="space-y-2">
            {inbound.slice(0, 10).map((task) => (
              <div
                key={task.id}
                className="flex items-center justify-between gap-3 px-3 py-2 border border-neutral-200 dark:border-zinc-700"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <StatePill state={task.state} />
                  <span className="text-xs text-neutral-500 dark:text-neutral-400 truncate">
                    {task.message}
                  </span>
                </div>
                <code className="text-[11px] text-neutral-500 dark:text-neutral-400 shrink-0">
                  {task.context_id}
                </code>
              </div>
            ))}
          </div>
        </SettingsCard>
      )}
    </SettingsPage>
  );
}
