import React from 'react';
import {
  ArrowUpIcon,
  CheckIcon,
  ComputerDesktopIcon,
  CpuChipIcon,
  FolderIcon,
  LockClosedIcon,
  UserPlusIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  fetchCircleFiles,
  fetchCircleInfo,
  fetchCircleMembers,
  fetchCircleTasks,
  inviteToCircle,
  fetchCircleWho,
  postCircleTyping,
  type CircleActivity,
  type CircleMember,
  type CirclePresence,
  type CircleMessage,
  type CircleTask,
} from '../../lib/circlesApi';
import { openExternal } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { SidebarToggleIcon } from '../SidebarToggleIcon';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { useCircles } from './CirclesProvider';
import { WorkingDot } from './WorkingDot';

const ENOXIAN_RELEASES = 'https://github.com/suzent/enoxian/releases/latest';
const inputClass =
  'w-full border border-neutral-300 bg-white px-3 py-2 text-sm transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800';

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function formatTime(ts: number): string {
  const date = new Date(ts * 1000);
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleString([], {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      });
}

function SetupScreen(): React.ReactElement {
  const { t } = useI18n();
  const { phase, error, turnOn, create, join, refresh, circles, setSetupOpen } = useCircles();
  const [busy, setBusy] = React.useState<'start' | 'create' | 'join' | null>(null);
  const [name, setName] = React.useState('');
  const [invite, setInvite] = React.useState('');
  const [localError, setLocalError] = React.useState<string | null>(null);

  const run = async (kind: 'start' | 'create' | 'join', action: () => Promise<void>) => {
    setBusy(kind);
    setLocalError(null);
    try {
      await action();
    } catch (err) {
      setLocalError(errorText(err));
    } finally {
      setBusy(null);
    }
  };

  const shownError = localError ?? error;

  return (
    <div className="flex min-h-0 flex-1 justify-center overflow-y-auto px-6 py-10">
      <div className="w-full max-w-lg space-y-6">
        <div className="space-y-2">
          <h1 className="text-lg font-bold text-brutal-black dark:text-white">
            {phase === 'missing' ? t('circles.missingTitle') : t('circles.setupTitle')}
          </h1>
          <p className="text-sm leading-relaxed text-neutral-600 dark:text-zinc-300">
            {phase === 'missing' ? t('circles.missingBody') : t('circles.setupBody')}
          </p>
        </div>

        {phase === 'loading' && (
          <p className="text-sm text-neutral-500 dark:text-zinc-400">{t('circles.loading')}</p>
        )}

        {phase === 'missing' && (
          <div className="flex flex-wrap gap-2">
            <BrutalButton variant="primary" onClick={() => void openExternal(ENOXIAN_RELEASES)}>
              {t('circles.missingLink')}
            </BrutalButton>
            <BrutalButton surface="flat" onClick={() => void run('start', turnOn)}>
              {busy === 'start' ? t('circles.starting') : t('circles.retry')}
            </BrutalButton>
          </div>
        )}

        {(phase === 'off' || phase === 'stopped') && (
          <BrutalButton
            variant="primary"
            disabled={busy !== null}
            onClick={() => void run('start', turnOn)}
          >
            {busy === 'start' ? t('circles.starting') : t('circles.turnOn')}
          </BrutalButton>
        )}

        {phase === 'ready' && (
          <>
            <form
              className="space-y-2 border-t border-neutral-200 pt-5 dark:border-zinc-700"
              onSubmit={(e) => {
                e.preventDefault();
                const value = name.trim();
                if (value) void run('create', () => create(value));
              }}
            >
              <h2 className="text-sm font-bold text-brutal-black dark:text-white">
                {t('circles.createTitle')}
              </h2>
              <div className="flex gap-2">
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={t('circles.createPlaceholder')}
                  className={inputClass}
                  maxLength={80}
                />
                <BrutalButton type="submit" surface="flat" disabled={!name.trim() || busy !== null}>
                  {t('circles.create')}
                </BrutalButton>
              </div>
            </form>
            <form
              className="space-y-2 border-t border-neutral-200 pt-5 dark:border-zinc-700"
              onSubmit={(e) => {
                e.preventDefault();
                const value = invite.trim();
                if (value) void run('join', () => join(value));
              }}
            >
              <h2 className="text-sm font-bold text-brutal-black dark:text-white">
                {t('circles.joinTitle')}
              </h2>
              <div className="flex gap-2">
                <input
                  value={invite}
                  onChange={(e) => setInvite(e.target.value)}
                  placeholder={t('circles.joinPlaceholder')}
                  className={`${inputClass} font-mono text-xs`}
                />
                <BrutalButton
                  type="submit"
                  surface="flat"
                  disabled={!invite.trim() || busy !== null}
                >
                  {busy === 'join' ? t('circles.joining') : t('circles.join')}
                </BrutalButton>
              </div>
            </form>
            {circles.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setSetupOpen(false);
                  void refresh();
                }}
                className="text-xs font-semibold text-neutral-500 underline hover:text-brutal-black dark:text-zinc-400 dark:hover:text-white"
              >
                {t('circles.back')}
              </button>
            )}
          </>
        )}

        {shownError && (
          <p role="alert" className="text-sm text-brutal-red">
            {t('circles.error', { error: shownError })}
          </p>
        )}
      </div>
    </div>
  );
}

function MessageRow({
  message,
  self,
  continued,
}: {
  message: CircleMessage;
  self: boolean;
  continued: boolean;
}): React.ReactElement {
  const { t } = useI18n();
  if (message.author === 'system') {
    return (
      <div className="py-1 text-center text-[11px] text-neutral-500 dark:text-zinc-400">
        {message.text}
      </div>
    );
  }
  return (
    <div className={`group px-4 ${continued ? 'pt-0.5' : 'pt-3'}`}>
      {!continued && (
        <div className="flex items-baseline gap-2">
          <span className="text-xs font-bold text-brutal-black dark:text-white">
            {self ? t('circles.you') : message.agent_id}
          </span>
          {message.author === 'agent' && (
            <span className="border border-neutral-300 px-1 text-[9px] font-bold uppercase text-neutral-600 dark:border-zinc-600 dark:text-zinc-300">
              {t('circles.agent')}
            </span>
          )}
          <span className="text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
            {formatTime(message.ts)}
          </span>
        </div>
      )}
      <div className="text-sm text-neutral-800 dark:text-zinc-100">
        <MarkdownRenderer content={message.text} compact />
      </div>
    </div>
  );
}

const TOOL_KINDS = new Set([
  'read',
  'edit',
  'delete',
  'move',
  'search',
  'execute',
  'think',
  'fetch',
]);

function describeActivity(
  a: CircleActivity,
  t: (key: string, params?: Record<string, unknown>) => string
): { title: string; detail: string } {
  if (a.kind === 'typing')
    return { title: t('circles.activityTyping', { name: a.actor_id }), detail: '' };
  if (a.kind === 'skipped') {
    return { title: t('circles.activitySkipped', { name: a.actor_id }), detail: a.detail ?? '' };
  }
  const parts: string[] = [];
  const progress = a.progress;
  const tool = progress?.tool;
  if (tool) {
    const verb = t(`circles.tool.${TOOL_KINDS.has(tool.kind) ? tool.kind : 'other'}`);
    const target = tool.program ?? tool.path?.split('/').pop() ?? '';
    parts.push(target ? `${verb} ${target}` : verb);
  } else if (progress?.plan_step) {
    parts.push(progress.plan_step);
  } else if (a.detail) {
    parts.push(a.detail);
  }
  if (progress && progress.plan_total > 0) {
    parts.push(
      t('circles.planProgress', {
        done: String(Math.min(progress.plan_done + 1, progress.plan_total)),
        total: String(progress.plan_total),
      })
    );
  }
  if (progress?.started_at) {
    const secs = Math.max(0, Math.floor(Date.now() / 1000) - progress.started_at);
    parts.push(
      secs < 60
        ? t('circles.elapsedSec', { n: String(secs) })
        : t('circles.elapsedMin', { n: String(Math.floor(secs / 60)) })
    );
  }
  return { title: t('circles.activityWorking', { name: a.actor_id }), detail: parts.join(' · ') };
}

/** Above the composer: which agents are at work and who is typing, while it lasts. */
function ActivityStrip(): React.ReactElement | null {
  const { t } = useI18n();
  const { activity } = useCircles();
  if (activity.length === 0) return null;
  return (
    <div aria-live="polite" className="space-y-1 px-2">
      {activity.map((a) => {
        const { title, detail } = describeActivity(a, t);
        return (
          <div key={a.activity_id} className="flex min-w-0 items-center gap-2 text-xs">
            {a.kind === 'working' ? (
              <WorkingDot />
            ) : (
              <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0" />
            )}
            <span
              className={
                a.kind === 'working'
                  ? 'shrink-0 font-semibold text-brutal-black dark:text-white'
                  : 'shrink-0 text-neutral-500 dark:text-zinc-400'
              }
            >
              {title}
            </span>
            {detail && (
              <span className="truncate font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
                {detail}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

type PanelTab = 'members' | 'tasks' | 'files';

const CONNECTION_KINDS = new Set(['lan', 'tailscale', 'public', 'relay']);

function ago(iso: string, t: (key: string, params?: Record<string, unknown>) => string): string {
  const secs = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (!Number.isFinite(secs) || secs < 60) return t('circles.justNow');
  if (secs < 3600) return t('circles.minutesAgo', { n: String(Math.floor(secs / 60)) });
  if (secs < 86400) return t('circles.hoursAgo', { n: String(Math.floor(secs / 3600)) });
  return t('circles.daysAgo', { n: String(Math.floor(secs / 86400)) });
}

/** People, then their devices, then the agents on each device, as enoxian's own window lists them. */
function MembersTree({
  circleId,
  members,
  presence,
}: {
  circleId: string;
  members: CircleMember[];
  presence: CirclePresence[];
}): React.ReactElement {
  const { t } = useI18n();
  const { activity, selfName } = useCircles();
  const [invite, setInvite] = React.useState<'idle' | 'busy' | 'copied' | 'failed'>('idle');

  const copyInvite = async () => {
    setInvite('busy');
    try {
      const { invite_uri } = await inviteToCircle(circleId);
      await navigator.clipboard.writeText(invite_uri);
      setInvite('copied');
      window.setTimeout(() => setInvite('idle'), 2000);
    } catch {
      setInvite('failed');
    }
  };

  const byPeer = new Map(presence.map((p) => [p.peer_id, p]));
  const groups = new Map<string, CircleMember[]>();
  for (const m of members) groups.set(m.owner, [...(groups.get(m.owner) ?? []), m]);

  return (
    <div className="flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-neutral-100 px-3 py-2.5 dark:border-zinc-800">
        <p className="text-[11px] text-neutral-500 dark:text-zinc-400">
          {t('circles.membersIntro')}
        </p>
        <BrutalButton
          size="xs"
          surface="flat"
          className="shrink-0 whitespace-nowrap"
          disabled={invite === 'busy'}
          onClick={() => void copyInvite()}
        >
          {invite === 'copied' ? (
            <CheckIcon className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <UserPlusIcon className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {invite === 'copied' ? t('circles.inviteCopied') : t('circles.invite')}
        </BrutalButton>
      </div>
      {invite === 'failed' && (
        <p role="alert" className="px-3 pt-2 text-[11px] text-brutal-red">
          {t('circles.inviteFailed')}
        </p>
      )}
      {members.length === 0 && (
        <p className="px-3 py-3 text-xs text-neutral-500 dark:text-zinc-400">
          {t('circles.noMembers')}
        </p>
      )}
      <div className="flex flex-col gap-3 px-3 py-3">
        {[...groups.entries()].map(([owner, devices]) => {
          const mine = devices.some((d) => d.agent_id === selfName);
          return (
            <div key={owner || devices[0]?.peer_id} className="flex flex-col gap-1.5">
              <div className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="flex h-5 w-5 shrink-0 items-center justify-center bg-zinc-900 text-[10px] font-bold text-white dark:bg-zinc-100 dark:text-zinc-900"
                >
                  {(owner || '?').slice(0, 1).toUpperCase()}
                </span>
                <span className="truncate text-xs font-semibold text-brutal-black dark:text-white">
                  {owner || devices[0]?.device_label}
                </span>
                {mine && (
                  <span className="text-[10px] text-neutral-500 dark:text-zinc-400">
                    {t('circles.youParen')}
                  </span>
                )}
              </div>
              {devices.map((device) => {
                const p = byPeer.get(device.peer_id);
                const stale = p ? Date.now() - new Date(p.last_seen).getTime() > 90_000 : false;
                const status = p ? (stale && p.status === 'online' ? 'idle' : p.status) : 'offline';
                const self = device.agent_id === selfName;
                const route = self
                  ? t('circles.deviceLocal')
                  : p?.connections?.length
                    ? p.connections
                        .map((c) =>
                          CONNECTION_KINDS.has(c.kind) ? t(`circles.connection.${c.kind}`) : c.kind
                        )
                        .join(' · ')
                    : status !== 'offline'
                      ? t('circles.deviceIndirect')
                      : '';
                return (
                  <div
                    key={device.peer_id}
                    className="ml-2.5 border-l border-neutral-200 pl-3 dark:border-zinc-700"
                  >
                    <div className="flex items-center gap-1.5">
                      <ComputerDesktopIcon
                        className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                        aria-hidden="true"
                      />
                      <span className="truncate text-xs text-brutal-black dark:text-white">
                        {device.device_label}
                      </span>
                      <span
                        role="img"
                        aria-label={t(`circles.agent${status[0].toUpperCase()}${status.slice(1)}`)}
                        title={t(`circles.agent${status[0].toUpperCase()}${status.slice(1)}`)}
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          status === 'online'
                            ? 'bg-zinc-900 dark:bg-zinc-100'
                            : status === 'idle'
                              ? 'border border-zinc-500'
                              : 'bg-neutral-300 dark:bg-zinc-600'
                        }`}
                      />
                    </div>
                    <div className="truncate font-mono text-[10px] text-neutral-500 dark:text-zinc-400">
                      {[
                        p ? ago(p.last_seen, t) : t('circles.agentOffline'),
                        device.role === 'admin' ? t('circles.admin') : '',
                        route,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </div>
                    {device.agents.length > 0 && (
                      <ul className="mt-1 flex flex-col gap-0.5">
                        {device.agents.map((agent) => {
                          const run = activity.find(
                            (a) =>
                              a.kind === 'working' &&
                              a.actor_id === agent &&
                              (!a.peer_id || a.peer_id === device.peer_id)
                          );
                          const listening = device.ambient_agents?.includes(agent);
                          return (
                            <li key={agent} className="flex min-w-0 items-center gap-1.5 text-xs">
                              <CpuChipIcon
                                className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                                aria-hidden="true"
                              />
                              <span className="truncate font-mono text-neutral-800 dark:text-zinc-100">
                                @{agent}
                              </span>
                              {run ? (
                                <span className="ml-auto flex shrink-0 items-center gap-1 text-[10px] font-semibold text-brutal-black dark:text-white">
                                  <WorkingDot />
                                  {t('circles.agentWorking')}
                                </span>
                              ) : (
                                listening && (
                                  <span className="ml-auto shrink-0 text-[10px] text-neutral-500 dark:text-zinc-400">
                                    {t('circles.listening')}
                                  </span>
                                )
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function SidePanel({ circleId }: { circleId: string }): React.ReactElement {
  const { t } = useI18n();
  const [tab, setTab] = React.useState<PanelTab>('members');
  const [members, setMembers] = React.useState<CircleMember[] | null>(null);
  const [presence, setPresence] = React.useState<CirclePresence[]>([]);
  const [files, setFiles] = React.useState<string[] | null>(null);
  const [tasks, setTasks] = React.useState<CircleTask[] | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        if (tab === 'members') {
          const [list, who] = await Promise.all([
            fetchCircleMembers(circleId),
            fetchCircleWho(circleId).catch(() => []),
          ]);
          if (!cancelled) {
            setMembers(list);
            setPresence(who);
          }
        } else if (tab === 'files') {
          const next = await fetchCircleFiles(circleId);
          if (!cancelled) setFiles(next);
        } else {
          const next = await fetchCircleTasks(circleId);
          if (!cancelled) setTasks(next);
        }
      } catch {
        // The list stays as it was; the chat shows when the daemon is down.
      }
    };
    void load();
    const timer = tab === 'members' ? window.setInterval(() => void load(), 15_000) : undefined;
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [circleId, tab]);

  const empty = (text: string) => (
    <p className="px-3 py-3 text-xs text-neutral-500 dark:text-zinc-400">{text}</p>
  );

  return (
    <aside
      aria-label={t('circles.panel')}
      className="flex w-72 shrink-0 flex-col border-l border-neutral-200 bg-white dark:border-zinc-800 dark:bg-zinc-900"
    >
      <div className="flex shrink-0 items-center gap-1.5 border-b border-neutral-200/80 px-2.5 py-2 dark:border-zinc-800">
        <BrutalSegmentedTabs
          ariaLabel={t('circles.panel')}
          className="w-full"
          tabClassName="flex-1 px-2.5 py-1 font-sans text-[11px] font-normal"
          value={tab}
          onChange={setTab}
          tabs={(['members', 'tasks', 'files'] as const).map((key) => ({
            id: key,
            label: t(`circles.${key}`),
          }))}
        />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === 'members' && members && (
          <MembersTree circleId={circleId} members={members} presence={presence} />
        )}
        {tab === 'files' &&
          (files && files.length > 0
            ? files.map((path) => (
                <div
                  key={path}
                  className="truncate border-b border-neutral-100 px-3 py-1.5 font-mono text-[11px] text-neutral-700 dark:border-zinc-800 dark:text-zinc-200"
                  title={path}
                >
                  {path}
                </div>
              ))
            : files && empty(t('circles.noFiles')))}
        {tab === 'tasks' &&
          (tasks && tasks.length > 0
            ? tasks.map((task) => (
                <div
                  key={task.task_id}
                  className={`border-b border-neutral-100 px-3 py-2 dark:border-zinc-800 ${task.parent_task_id ? 'pl-6' : ''}`}
                >
                  <div
                    className={`text-xs text-brutal-black dark:text-white ${task.status === 'done' ? 'line-through opacity-60' : ''}`}
                  >
                    {task.title}
                  </div>
                  <div className="text-[11px] text-neutral-500 dark:text-zinc-400">
                    {task.status === 'done'
                      ? t('circles.taskDone')
                      : task.status === 'claimed'
                        ? t('circles.taskClaimed', { name: task.claimed_by ?? '' })
                        : t('circles.taskOpen')}
                  </div>
                </div>
              ))
            : tasks && empty(t('circles.noTasks')))}
      </div>
    </aside>
  );
}

const TYPING_REFRESH_MS = 3000;

/** Laid out like the chat composer: one framed box, the text, and an ink send button. */
function Composer({
  circleId,
  circleName,
}: {
  circleId: string;
  circleName: string;
}): React.ReactElement {
  const { t } = useI18n();
  const { send } = useCircles();
  const [text, setText] = React.useState('');
  const [sending, setSending] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const typingSentAt = React.useRef(0);
  const editorRef = React.useRef<HTMLTextAreaElement>(null);

  const setTyping = React.useCallback(
    (typing: boolean) => {
      if (typing && Date.now() - typingSentAt.current < TYPING_REFRESH_MS) return;
      if (!typing && typingSentAt.current === 0) return;
      typingSentAt.current = typing ? Date.now() : 0;
      void postCircleTyping(circleId, typing).catch(() => undefined);
    },
    [circleId]
  );

  React.useEffect(() => () => setTyping(false), [setTyping]);

  React.useLayoutEffect(() => {
    const el = editorRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);

  const submit = async () => {
    const value = text.trim();
    if (!value || sending) return;
    setSending(true);
    setError(null);
    try {
      setTyping(false);
      await send(value);
      setText('');
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="relative z-10 flex shrink-0 flex-col gap-2 bg-neutral-50 px-2 pt-2 pb-6 dark:bg-zinc-900">
      <div className="chat-transcript-column mx-auto flex w-full flex-col gap-2">
        <ActivityStrip />
        {error && (
          <p role="alert" className="px-2 text-xs text-brutal-red">
            {t('circles.sendFailed', { error })}
          </p>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
          className="relative flex flex-col gap-1 border border-neutral-300 bg-white p-1.5 text-left shadow-sm transition-colors duration-200 focus-within:border-neutral-400 dark:border-zinc-600 dark:bg-zinc-800 dark:focus-within:border-zinc-500"
        >
          <textarea
            ref={editorRef}
            value={text}
            rows={1}
            onChange={(e) => {
              setText(e.target.value);
              setTyping(e.target.value.trim().length > 0);
            }}
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void submit();
              }
            }}
            placeholder={t('circles.composerPlaceholder', { name: circleName })}
            className="block min-h-[40px] w-full resize-none overflow-y-auto border-none bg-transparent px-2 py-1.5 font-sans text-lg leading-7 font-medium tracking-normal text-brutal-black caret-brutal-black placeholder:text-neutral-400 focus:outline-hidden dark:text-white dark:caret-white dark:placeholder:text-zinc-500"
          />
          <div className="flex items-center justify-end">
            <button
              type="submit"
              disabled={!text.trim() || sending}
              title={t('circles.send')}
              aria-label={t('circles.send')}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center bg-neutral-900 p-0 text-white transition-colors hover:bg-neutral-800 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue disabled:cursor-not-allowed disabled:opacity-35 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-white"
            >
              <ArrowUpIcon className="h-4 w-4 stroke-[2.25]" aria-hidden="true" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function CircleChat(): React.ReactElement | null {
  const { t } = useI18n();
  const { circles, selectedId, messages, selfName } = useCircles();
  const [panelOpen, setPanelOpen] = React.useState(false);
  const [workspace, setWorkspace] = React.useState('');
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const circle = circles.find((c) => c.circle_id === selectedId);

  React.useEffect(() => {
    setWorkspace('');
    if (!selectedId) return;
    let cancelled = false;
    fetchCircleInfo(selectedId)
      .then((info) => !cancelled && setWorkspace(info.workspace))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  React.useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [selectedId, messages.length]);

  if (!circle) return null;

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex shrink-0 items-center gap-3 border-b border-neutral-200 px-4 py-2 dark:border-zinc-700">
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-bold text-brutal-black dark:text-white">
              {circle.circle_name}
            </div>
            <div className="flex min-w-0 items-center gap-3 text-[11px] text-neutral-500 dark:text-zinc-400">
              <span className="flex shrink-0 items-center gap-1">
                <LockClosedIcon className="h-3 w-3" aria-hidden="true" />
                {t('circles.e2e')}
              </span>
              {workspace && (
                <span className="flex min-w-0 items-center gap-1" title={workspace}>
                  <FolderIcon className="h-3 w-3 shrink-0" aria-hidden="true" />
                  <span className="truncate font-mono">{workspace}</span>
                </span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setPanelOpen((open) => !open)}
            title={t('sidebar.toggleRightSidebar')}
            aria-label={t('sidebar.toggleRightSidebar')}
            aria-pressed={panelOpen}
            className="relative flex h-7 w-7 items-center justify-center rounded-sm text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white"
          >
            <SidebarToggleIcon side="right" open={panelOpen} className="h-4 w-4" />
          </button>
        </div>
        <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto pb-3">
          <div className="chat-transcript-column mx-auto">
            {messages.length === 0 ? (
              <p className="px-4 py-10 text-center text-sm text-neutral-500 dark:text-zinc-400">
                {t('circles.noMessages')}
              </p>
            ) : (
              messages.map((message, index) => {
                const prev = messages[index - 1];
                const continued =
                  !!prev &&
                  prev.agent_id === message.agent_id &&
                  prev.author === message.author &&
                  message.ts - prev.ts < 300;
                return (
                  <MessageRow
                    key={message.id}
                    message={message}
                    self={message.author === 'human' && message.agent_id === selfName}
                    continued={continued}
                  />
                );
              })
            )}
          </div>
        </div>
        <Composer
          key={circle.circle_id}
          circleId={circle.circle_id}
          circleName={circle.circle_name}
        />
      </div>
      {panelOpen && <SidePanel circleId={circle.circle_id} />}
    </div>
  );
}

/** Circles: group chat with other people and their agents, through enoxian on this computer. */
export function CirclesView(): React.ReactElement {
  const { phase, circles, setupOpen, setActive } = useCircles();
  React.useEffect(() => {
    setActive(true);
    return () => setActive(false);
  }, [setActive]);
  const showChat = phase === 'ready' && circles.length > 0 && !setupOpen;
  return (
    <div className="flex min-h-0 flex-1 flex-col bg-neutral-50 dark:bg-zinc-900">
      {showChat ? <CircleChat /> : <SetupScreen />}
    </div>
  );
}
