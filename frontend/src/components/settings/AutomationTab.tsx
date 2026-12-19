import React, { useEffect, useState } from 'react';
import {
  CheckIcon,
  ClipboardDocumentIcon,
  ClockIcon,
  LinkIcon,
  PencilIcon,
  PlayIcon,
  TrashIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  BindableChat,
  CronJob,
  CronRun,
  fetchBindableChats,
  fetchCronJobs,
  createCronJob,
  updateCronJob,
  deleteCronJob,
  triggerCronJob,
  regenerateWebhook,
  type WebhookUrls,
  webhookUrl,
  fetchCronStatus,
  fetchCronJobRuns,
  fetchHeartbeatGlobalConfig,
  saveHeartbeatGlobalConfig,
  saveResumeAfterRestart,
} from '../../lib/api';
import { BrutalMultiSelect } from '../BrutalMultiSelect';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { BrutalSelect } from '../BrutalSelect';
import {
  DEFAULT_SCHEDULE,
  ScheduleBuilder,
  ScheduleValue,
  describeSchedule,
} from './ScheduleBuilder';
import { SettingsHeader } from './SettingsHeader';
import {
  CollapsibleSettingsCard,
  SettingsCard,
  SectionCardHeader,
  SettingsPage,
} from './SettingsCard';
import { BrutalOnOff } from '../BrutalOnOff';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { hoverText } from '../../lib/hoverText';

/** Collapse raw markdown headings/backticks/newlines into one readable summary line. */
function cleanPreviewText(raw: string): string {
  return raw
    .replace(/^\s*#{1,6}\s+/gm, '')
    .replace(/[`*_~]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

interface AutomationTabProps {
  models: string[];
  tools?: string[];
  resumeAfterRestart?: boolean;
  onResumeAfterRestartSaved?: () => void | Promise<void>;
}

export function AutomationTab({
  models,
  tools = [],
  resumeAfterRestart = true,
  onResumeAfterRestartSaved,
}: AutomationTabProps): React.ReactElement {
  const { t } = useI18n();
  const [resumeRuns, setResumeRuns] = useState(resumeAfterRestart);
  const [resumeError, setResumeError] = useState<string | null>(null);

  useEffect(() => {
    setResumeRuns(resumeAfterRestart);
  }, [resumeAfterRestart]);

  const handleResumeRunsChange = async (enabled: boolean): Promise<void> => {
    setResumeRuns(enabled);
    setResumeError(null);
    try {
      await saveResumeAfterRestart(enabled);
      await onResumeAfterRestartSaved?.();
    } catch (error) {
      setResumeRuns(!enabled);
      setResumeError(
        t('settings.automation.resumeAfterRestartFailed', {
          error: error instanceof Error ? error.message : String(error),
        })
      );
    }
  };
  const [jobs, setJobs] = useState<CronJob[]>([]);
  const [status, setStatus] = useState<{
    scheduler_running: boolean;
    total_jobs: number;
    active_jobs: number;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);

  // Global heartbeat allowed tools
  const [heartbeatAllowedTools, setHeartbeatAllowedTools] = useState<string[]>([]);
  const [useCustomHeartbeatTools, setUseCustomHeartbeatTools] = useState(false);

  // Form state (new job)
  const [name, setName] = useState('');
  // Default to a friendly, valid schedule (daily at 9:00) so the builder opens populated.
  const [schedule, setSchedule] = useState<ScheduleValue>(DEFAULT_SCHEDULE);
  const [prompt, setPrompt] = useState('');
  const [deliveryMode, setDeliveryMode] = useState<'announce' | 'none'>('announce');
  const [modelOverride, setModelOverride] = useState('');
  const [isActive, setIsActive] = useState(true);
  // '' means an isolated cron-{id} chat; otherwise the task is bound to a chat.
  const [boundChatId, setBoundChatId] = useState('');
  const [quietWhenNothingToReport, setQuietWhenNothingToReport] = useState(true);

  // Chats a task can be bound to.
  const [chats, setChats] = useState<BindableChat[]>([]);

  // Edit state
  const [editingJobId, setEditingJobId] = useState<number | null>(null);
  const [editFields, setEditFields] = useState<Partial<CronJob>>({});

  // A webhook URL is returned only by the save that minted it, so it is held
  // here until the user dismisses it.
  const [revealedWebhook, setRevealedWebhook] = useState<{
    jobId: number;
    urls: { label: string; url: string }[];
  } | null>(null);
  const [webhookCopied, setWebhookCopied] = useState<string | null>(null);

  const revealWebhook = (jobId: number, minted: WebhookUrls) => {
    if (!minted.webhook_path) return;
    const urls = [
      { label: t('settings.automation.webhookLocal'), url: webhookUrl(minted.webhook_path) },
    ];
    if (minted.webhook_relay_url)
      urls.push({ label: t('settings.automation.webhookRelay'), url: minted.webhook_relay_url });
    setRevealedWebhook({ jobId, urls });
    setWebhookCopied(null);
  };

  // History state
  const [historyJobId, setHistoryJobId] = useState<number | null>(null);
  const [historyRunsByJob, setHistoryRunsByJob] = useState<Record<number, CronRun[]>>({});

  const refresh = async () => {
    try {
      const [jobList, statusData] = await Promise.all([fetchCronJobs(), fetchCronStatus()]);
      setJobs(jobList);
      setStatus(statusData);
    } catch (e) {
      console.error('Failed to load automation data:', e);
    }
  };

  useEffect(() => {
    refresh();
    fetchBindableChats()
      .then(setChats)
      .catch((e) => console.error('Failed to load chats for binding:', e));
    fetchHeartbeatGlobalConfig().then((cfg) => {
      const allowed = cfg.allowed_tools || [];
      setHeartbeatAllowedTools(allowed);
      setUseCustomHeartbeatTools(allowed.length > 0);
    });
  }, []);

  /** True when the builder has produced something the backend will accept. */
  const scheduleIsComplete = (value: ScheduleValue) => {
    if (value.schedule_kind === 'interval') return (value.interval_minutes ?? 0) >= 1;
    if (value.schedule_kind === 'once') return Boolean(value.run_at);
    if (value.schedule_kind === 'webhook') return true;
    return Boolean(value.cron_expr.trim());
  };

  const canCreate = Boolean(name.trim()) && Boolean(prompt.trim()) && scheduleIsComplete(schedule);

  const handleCreate = async () => {
    if (!canCreate) return;
    setLoading(true);
    try {
      const created = await createCronJob({
        name: name.trim(),
        prompt: prompt.trim(),
        active: isActive,
        delivery_mode: deliveryMode,
        model_override: modelOverride || null,
        ...schedule,
        ...(boundChatId
          ? {
              chat_id: boundChatId,
              context_mode: 'bound' as const,
              suppress_ok: quietWhenNothingToReport,
            }
          : { chat_id: null, context_mode: 'isolated' as const, suppress_ok: false }),
      });
      setName('');
      setSchedule(DEFAULT_SCHEDULE);
      setPrompt('');
      setDeliveryMode('announce');
      setModelOverride('');
      setIsActive(true);
      setBoundChatId('');
      setQuietWhenNothingToReport(true);
      setShowCreateForm(false);
      revealWebhook(created.job.id, created);
      await refresh();
    } catch (e: any) {
      alert(e.message || t('settings.automation.failedToCreateJob'));
    } finally {
      setLoading(false);
    }
  };

  const handleToggle = async (job: CronJob) => {
    setLoading(true);
    try {
      await updateCronJob(job.id, { active: !job.active });
      await refresh();
    } finally {
      setLoading(false);
    }
  };

  const handleTrigger = async (job: CronJob) => {
    setLoading(true);
    try {
      await triggerCronJob(job.id);
      setTimeout(refresh, 2000);
    } finally {
      setLoading(false);
    }
  };

  const handleDelete = async (job: CronJob) => {
    setLoading(true);
    try {
      await deleteCronJob(job.id);
      await refresh();
    } finally {
      setLoading(false);
    }
  };

  const handleRegenerateWebhook = async (job: CronJob) => {
    if (!window.confirm(t('settings.automation.webhookRegenerateConfirm'))) return;
    setLoading(true);
    try {
      revealWebhook(job.id, await regenerateWebhook(job.id));
    } catch (e: any) {
      alert(e.message);
    } finally {
      setLoading(false);
    }
  };

  const copyWebhook = async (url: string) => {
    try {
      await navigator.clipboard.writeText(url);
      setWebhookCopied(url);
    } catch (e) {
      console.error('Failed to copy webhook URL:', e);
    }
  };

  const startEdit = (job: CronJob) => {
    setEditingJobId(job.id);
    setEditFields({
      name: job.name,
      prompt: job.prompt,
      delivery_mode: job.delivery_mode,
      model_override: job.model_override,
      schedule_kind: job.schedule_kind,
      cron_expr: job.cron_expr,
      interval_minutes: job.interval_minutes,
      run_at: job.run_at,
      timezone: job.timezone,
      jitter_seconds: job.jitter_seconds,
      catch_up: job.catch_up,
      chat_id: job.chat_id,
      context_mode: job.context_mode,
      suppress_ok: job.suppress_ok,
    });
  };

  /** The schedule half of the edit form, in the shape ScheduleBuilder speaks. */
  const editSchedule = (): ScheduleValue => ({
    schedule_kind: editFields.schedule_kind || 'cron',
    cron_expr: editFields.cron_expr || '',
    interval_minutes: editFields.interval_minutes ?? null,
    run_at: editFields.run_at ?? null,
    timezone: editFields.timezone ?? null,
    jitter_seconds: editFields.jitter_seconds ?? 0,
    catch_up: editFields.catch_up || 'skip',
  });

  /** Heartbeats are configured from the chat's own Config tab; the scheduler
   *  recreates their rows to match, so editing them here would not stick. */
  const isReadOnly = (job: CronJob) => job.source === 'heartbeat';

  const cancelEdit = () => {
    setEditingJobId(null);
    setEditFields({});
  };

  const handleSaveEdit = async () => {
    if (editingJobId === null) return;
    setLoading(true);
    try {
      const saved = await updateCronJob(editingJobId, editFields);
      revealWebhook(editingJobId, saved);
      setEditingJobId(null);
      setEditFields({});
      await refresh();
    } catch (e: any) {
      alert(e.message || t('settings.automation.failedToUpdateJob'));
    } finally {
      setLoading(false);
    }
  };

  const toggleHistory = async (jobId: number) => {
    if (historyJobId === jobId) {
      setHistoryJobId(null);
      return;
    }
    setHistoryJobId(jobId);
    setHistoryRunsByJob((runsByJob) => ({ ...runsByJob, [jobId]: [] }));
    const runs = await fetchCronJobRuns(jobId);
    setHistoryRunsByJob((runsByJob) => ({ ...runsByJob, [jobId]: runs }));
  };

  const formatDate = (iso: string | null) => {
    if (!iso) return '-';
    try {
      return new Date(iso).toLocaleString();
    } catch {
      return iso;
    }
  };

  const modelOptions = [
    { value: '', label: t('settings.automation.defaultModel') },
    ...models.map((m) => ({ value: m, label: m })),
  ];

  const runsInOptions = [
    { value: '', label: t('settings.automation.runsInIsolated') },
    ...chats.map((c) => ({ value: c.id, label: c.title })),
  ];

  /** The "runs in" picker plus the quiet toggle a bound task needs. */
  const bindingControls = (
    chatId: string,
    quiet: boolean,
    onChat: (id: string) => void,
    onQuiet: (value: boolean) => void
  ) => (
    <div className="flex flex-wrap gap-4 items-center">
      <BrutalSelect
        value={chatId}
        onChange={onChat}
        options={runsInOptions}
        label={t('settings.automation.runsIn')}
        className="w-64"
      />
      {chatId && (
        <label className="flex items-center gap-2 cursor-pointer pt-4">
          <input
            type="checkbox"
            checked={quiet}
            onChange={(e) => onQuiet(e.target.checked)}
            className="w-5 h-5 border border-neutral-300 accent-neutral-900 dark:border-zinc-600 dark:accent-zinc-200"
          />
          <span className="font-bold text-xs uppercase">
            {t('settings.automation.quietWhenNothing')}
          </span>
        </label>
      )}
    </div>
  );

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.automation.title')} />

      {/* Compact status strip: this is a summary, not a full settings section. */}
      <div className="flex items-center gap-3 border border-neutral-200 bg-white p-3 dark:border-zinc-700 dark:bg-zinc-900 dark:text-white">
        <div
          className={`flex h-6 w-6 shrink-0 items-center justify-center ${
            status?.scheduler_running
              ? 'text-emerald-600 dark:text-emerald-400'
              : 'text-neutral-400 dark:text-zinc-500'
          }`}
        >
          <svg
            className="h-5 w-5"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        </div>
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-neutral-900 dark:text-white">
            {t('settings.automation.schedulerStatusTitle')}
          </h3>
          <p className="text-xs text-neutral-500 dark:text-neutral-400">
            <span
              className={
                status?.scheduler_running
                  ? 'font-medium text-emerald-700 dark:text-emerald-400'
                  : 'font-medium text-red-700 dark:text-red-400'
              }
            >
              {status?.scheduler_running
                ? t('settings.automation.running')
                : t('settings.automation.stopped')}
            </span>
            {status &&
              ` · ${t('settings.automation.activeOfTotal', { active: String(status.active_jobs), total: String(status.total_jobs) })}`}
          </p>
        </div>
      </div>

      <SettingsCard>
        <SectionCardHeader
          iconTone="blue"
          icon={
            <svg
              className="w-6 h-6"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0 3.181 3.183a8.25 8.25 0 0 0 13.803-3.7M4.031 9.865a8.25 8.25 0 0 1 13.803-3.7l3.181 3.182m0-4.991v4.99"
              />
            </svg>
          }
          title={t('settings.automation.resumeAfterRestartTitle')}
          description={t('settings.automation.resumeAfterRestartDesc')}
          actions={
            <BrutalOnOff
              checked={resumeRuns}
              onChange={(enabled) => void handleResumeRunsChange(enabled)}
              aria-label={t('settings.automation.resumeAfterRestartTitle')}
            />
          }
        />
        {resumeError && (
          <p className="text-xs font-bold text-red-700 dark:text-red-400">{resumeError}</p>
        )}
      </SettingsCard>

      {/* Heartbeat Tool Approvals */}
      {tools.length > 0 && (
        <SettingsCard>
          <SectionCardHeader
            iconTone="green"
            icon={
              <svg
                className="w-6 h-6"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                strokeWidth={2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
                />
              </svg>
            }
            title={t('settings.automation.heartbeatToolsTitle')}
            description={t('settings.automation.heartbeatToolsDesc')}
          />

          <div className="space-y-3">
            <BrutalSegmentedTabs<'all' | 'custom'>
              value={useCustomHeartbeatTools ? 'custom' : 'all'}
              onChange={(mode) => {
                if (mode === 'all') {
                  setUseCustomHeartbeatTools(false);
                  setHeartbeatAllowedTools([]);
                  saveHeartbeatGlobalConfig({ allowed_tools: [] });
                } else {
                  setUseCustomHeartbeatTools(true);
                }
              }}
              tabs={[
                { id: 'all', label: t('settings.social.allTools') },
                { id: 'custom', label: t('settings.social.custom') },
              ]}
            />
            {useCustomHeartbeatTools && (
              <BrutalMultiSelect
                variant="list"
                value={heartbeatAllowedTools}
                onChange={(newTools) => {
                  setHeartbeatAllowedTools(newTools);
                  saveHeartbeatGlobalConfig({ allowed_tools: newTools });
                }}
                options={tools.map((t) => ({
                  value: t,
                  label: t
                    .replace(/Tool$/, '')
                    .replace(/([a-z])([A-Z])/g, '$1 $2')
                    .toUpperCase(),
                }))}
                emptyMessage={t('settings.automation.noToolsSelected')}
              />
            )}
          </div>
        </SettingsCard>
      )}

      {/* Add Job Form */}
      <CollapsibleSettingsCard
        open={showCreateForm}
        onOpenChange={setShowCreateForm}
        openLabel={t('common.add')}
        closeLabel={t('common.close')}
        iconTone="blue"
        icon={
          <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 6v6m0 0v6m0-6h6m-6 0H6"
            />
          </svg>
        }
        title={t('settings.automation.addNewJobTitle')}
        description={t('settings.automation.addNewJobDesc')}
      >
        <div className="space-y-4">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={t('settings.automation.jobNamePlaceholder')}
            className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
          />

          <ScheduleBuilder value={schedule} onChange={setSchedule} />

          {bindingControls(
            boundChatId,
            quietWhenNothingToReport,
            setBoundChatId,
            setQuietWhenNothingToReport
          )}
          <p className="text-[11px] text-neutral-500 dark:text-neutral-400 -mt-2">
            {t('settings.automation.runsInHint')}
          </p>

          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={t('settings.automation.promptPlaceholder')}
            rows={3}
            className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500 resize-y"
          />

          <div className="flex flex-wrap gap-4 items-center">
            <BrutalSelect
              value={deliveryMode}
              onChange={(val) => setDeliveryMode(val as 'announce' | 'none')}
              options={[
                { value: 'announce', label: t('settings.automation.announce') },
                { value: 'none', label: t('settings.automation.silent') },
              ]}
              label={t('settings.automation.delivery')}
              className="w-36"
            />

            <BrutalSelect
              value={modelOverride}
              onChange={setModelOverride}
              options={modelOptions}
              label={t('settings.automation.model')}
              className="w-48"
            />

            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="w-5 h-5 border border-neutral-300 accent-neutral-900 dark:border-zinc-600 dark:accent-zinc-200"
              />
              <span className="font-bold text-xs uppercase">{t('settings.automation.active')}</span>
            </label>
          </div>

          <BrutalButton
            variant="primary"
            onClick={handleCreate}
            disabled={loading || !canCreate}
            className="px-4 py-2"
          >
            {loading ? t('settings.automation.creating') : t('settings.automation.addJob')}
          </BrutalButton>
        </div>
      </CollapsibleSettingsCard>

      {/* Job List */}
      <SettingsCard>
        <SectionCardHeader
          iconTone="black"
          icon={
            <svg
              className="w-6 h-6"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2"
              />
            </svg>
          }
          title={t('settings.automation.scheduledJobsTitle')}
        />

        {jobs.length === 0 ? (
          <div className="py-8 text-center text-xs text-neutral-500 dark:text-neutral-400">
            {t('settings.automation.noCronJobs')}
          </div>
        ) : (
          <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
            {jobs.map((job) => {
              const metaParts: string[] = [describeSchedule(job, t)];
              if (job.schedule_kind === 'cron' && job.cron_expr) {
                metaParts.push(job.cron_expr);
              }
              if (job.context_mode === 'bound') {
                metaParts.push(
                  t('settings.automation.boundTo', {
                    chat: job.chat_title || job.chat_id || '',
                  })
                );
              }
              if (job.source !== 'user') {
                metaParts.push(t(`settings.automation.jobSource.${job.source}`));
              }
              if (job.delivery_mode && job.delivery_mode !== 'none') {
                metaParts.push(job.delivery_mode);
              }
              if (job.model_override) {
                metaParts.push(job.model_override);
              }
              const previewText = job.last_result
                ? cleanPreviewText(job.last_result)
                : cleanPreviewText(job.prompt);
              const previewFull = job.last_result || job.prompt;

              return (
                <div key={job.id} className="px-4 py-3.5">
                  {editingJobId === job.id && !isReadOnly(job) ? (
                    /* Edit mode */
                    <div className="space-y-3">
                      <input
                        value={editFields.name || ''}
                        onChange={(e) => setEditFields({ ...editFields, name: e.target.value })}
                        placeholder={t('settings.automation.jobNamePlaceholder')}
                        className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
                      />
                      <ScheduleBuilder
                        value={editSchedule()}
                        onChange={(next) => setEditFields({ ...editFields, ...next })}
                      />
                      {bindingControls(
                        // context_mode is placement; chat_id can also be present
                        // purely as ownership on an agent-created isolated task,
                        // so reading chat_id here would show it as bound.
                        editFields.context_mode === 'bound' ? editFields.chat_id || '' : '',
                        editFields.suppress_ok ?? true,
                        (id) =>
                          setEditFields({
                            ...editFields,
                            // Switching to isolated keeps chat_id: dropping it
                            // would erase the owning chat and strand the task
                            // outside its creator's listing and quota.
                            ...(id ? { chat_id: id } : {}),
                            context_mode: id ? 'bound' : 'isolated',
                            suppress_ok: id ? (editFields.suppress_ok ?? true) : false,
                          }),
                        (quiet) => setEditFields({ ...editFields, suppress_ok: quiet })
                      )}
                      <textarea
                        value={editFields.prompt || ''}
                        onChange={(e) => setEditFields({ ...editFields, prompt: e.target.value })}
                        rows={3}
                        className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500 resize-y"
                      />
                      <div className="flex flex-wrap gap-4 items-center">
                        <BrutalSelect
                          value={editFields.delivery_mode || 'announce'}
                          onChange={(val) =>
                            setEditFields({
                              ...editFields,
                              delivery_mode: val as 'announce' | 'none',
                            })
                          }
                          options={[
                            { value: 'announce', label: t('settings.automation.announce') },
                            { value: 'none', label: t('settings.automation.silent') },
                          ]}
                          label={t('settings.automation.delivery')}
                          className="w-36"
                        />
                        <BrutalSelect
                          value={editFields.model_override || ''}
                          onChange={(val) =>
                            setEditFields({ ...editFields, model_override: val || null })
                          }
                          options={modelOptions}
                          label={t('settings.automation.model')}
                          className="w-48"
                        />
                      </div>
                      <div className="flex gap-1.5">
                        <BrutalIconButton
                          variant="primary"
                          onClick={handleSaveEdit}
                          disabled={loading}
                          label={t('common.save')}
                        >
                          <CheckIcon className="h-4 w-4 stroke-[2]" />
                        </BrutalIconButton>
                        <BrutalIconButton
                          variant="default"
                          onClick={cancelEdit}
                          disabled={loading}
                          label={t('common.cancel')}
                        >
                          <XMarkIcon className="h-4 w-4 stroke-[2]" />
                        </BrutalIconButton>
                      </div>
                    </div>
                  ) : (
                    /* View mode */
                    <div className="space-y-1.5">
                      <div className="flex items-start gap-3">
                        <div className="pt-0.5 shrink-0">
                          <BrutalOnOff
                            size="sm"
                            checked={job.active}
                            onChange={() => handleToggle(job)}
                            disabled={loading || isReadOnly(job)}
                          />
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="truncate text-sm font-semibold text-neutral-900 dark:text-white">
                              {job.name}
                            </span>
                          </div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                            {metaParts.map((part, idx) => (
                              <React.Fragment key={`${idx}:${part}`}>
                                {idx > 0 && (
                                  <span
                                    aria-hidden="true"
                                    className="text-neutral-300 dark:text-zinc-600"
                                  >
                                    ·
                                  </span>
                                )}
                                <span
                                  className={
                                    idx === 0
                                      ? 'font-medium text-neutral-700 dark:text-zinc-300'
                                      : 'truncate max-w-[16rem]'
                                  }
                                  title={part}
                                >
                                  {part}
                                </span>
                              </React.Fragment>
                            ))}
                          </div>
                          {isReadOnly(job) && (
                            <div className="mt-0.5 text-[11px] text-neutral-400 dark:text-zinc-500">
                              {t('settings.automation.heartbeatManagedHint')}
                            </div>
                          )}
                        </div>
                        <div className="flex gap-1.5 shrink-0">
                          <BrutalIconButton
                            variant="default"
                            onClick={() => handleTrigger(job)}
                            disabled={loading}
                            label={t('settings.automation.run')}
                          >
                            <PlayIcon className="h-4 w-4 stroke-[1.75]" />
                          </BrutalIconButton>
                          <BrutalIconButton
                            variant="default"
                            isActive={historyJobId === job.id}
                            onClick={() => toggleHistory(job.id)}
                            label={
                              historyJobId === job.id
                                ? t('settings.automation.hideHistory')
                                : t('settings.automation.showHistory')
                            }
                          >
                            <ClockIcon className="h-4 w-4 stroke-[1.75]" />
                          </BrutalIconButton>
                          {job.schedule_kind === 'webhook' && (
                            <BrutalIconButton
                              variant="default"
                              onClick={() => handleRegenerateWebhook(job)}
                              disabled={loading}
                              label={t('settings.automation.webhookRegenerate')}
                            >
                              <LinkIcon className="h-4 w-4 stroke-[1.75]" />
                            </BrutalIconButton>
                          )}
                          {!isReadOnly(job) && (
                            <>
                              <BrutalIconButton
                                variant="default"
                                onClick={() => startEdit(job)}
                                disabled={loading}
                                label={t('common.edit')}
                              >
                                <PencilIcon className="h-4 w-4 stroke-[1.75]" />
                              </BrutalIconButton>
                              <BrutalIconButton
                                variant="default"
                                onClick={() => handleDelete(job)}
                                disabled={loading}
                                label={t('common.remove')}
                                className="hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
                              >
                                <TrashIcon className="h-4 w-4 stroke-[1.75]" />
                              </BrutalIconButton>
                            </>
                          )}
                        </div>
                      </div>

                      {revealedWebhook?.jobId === job.id && (
                        <div className="mt-2 border border-amber-300 bg-amber-50 p-3 space-y-2 text-amber-950 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-100">
                          <div className="text-xs font-semibold">
                            {t('settings.automation.webhookUrlTitle')}
                          </div>
                          {revealedWebhook.urls.map(({ label, url }) => (
                            <div key={url} className="space-y-1">
                              {revealedWebhook.urls.length > 1 && (
                                <div className="text-[11px] font-medium">{label}</div>
                              )}
                              <div className="flex gap-2 items-center">
                                <input
                                  readOnly
                                  value={url}
                                  onFocus={(e) => e.target.select()}
                                  className="flex-1 min-w-0 bg-white dark:bg-zinc-900 dark:text-white border border-neutral-300 dark:border-zinc-600 px-2 py-1 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                                />
                                <BrutalIconButton
                                  variant="default"
                                  onClick={() => copyWebhook(url)}
                                  label={
                                    webhookCopied === url ? t('common.copied') : t('common.copy')
                                  }
                                >
                                  {webhookCopied === url ? (
                                    <CheckIcon className="h-4 w-4 stroke-[2]" />
                                  ) : (
                                    <ClipboardDocumentIcon className="h-4 w-4 stroke-[1.75]" />
                                  )}
                                </BrutalIconButton>
                              </div>
                            </div>
                          ))}
                          <div className="flex justify-end">
                            <BrutalIconButton
                              variant="default"
                              onClick={() => setRevealedWebhook(null)}
                              label={t('common.close')}
                            >
                              <XMarkIcon className="h-4 w-4 stroke-[2]" />
                            </BrutalIconButton>
                          </div>
                          <p className="text-[11px] text-neutral-700 dark:text-neutral-300">
                            {t('settings.automation.webhookUrlOnce')}
                          </p>
                        </div>
                      )}

                      {/* Concise run time + single-line preview */}
                      {(job.last_run_at || job.next_run_at) && (
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] tabular-nums text-neutral-400 dark:text-zinc-500">
                          {job.last_run_at && (
                            <span>
                              {t('settings.automation.lastRun')} {formatDate(job.last_run_at)}
                            </span>
                          )}
                          {job.next_run_at && (
                            <span>
                              {t('settings.automation.nextRun')} {formatDate(job.next_run_at)}
                            </span>
                          )}
                        </div>
                      )}

                      {job.last_error ? (
                        <p
                          className="truncate text-xs text-red-600 dark:text-red-400"
                          title={hoverText(job.last_error)}
                        >
                          {job.last_error}
                        </p>
                      ) : previewText ? (
                        <p
                          className="truncate text-xs text-neutral-500 dark:text-zinc-400"
                          title={hoverText(previewFull)}
                        >
                          {previewText}
                        </p>
                      ) : null}

                      {historyJobId === job.id && (
                        <div className="mt-2 space-y-2 border-t border-neutral-200 pt-2.5 dark:border-zinc-800">
                          {job.prompt && (
                            <p
                              className="line-clamp-2 font-mono text-[11px] text-neutral-500 dark:text-zinc-400"
                              title={hoverText(job.prompt)}
                            >
                              {job.prompt}
                            </p>
                          )}
                          {(historyRunsByJob[job.id] ?? []).length === 0 ? (
                            <div className="text-xs text-neutral-400 dark:text-zinc-500">
                              {t('settings.automation.noRunHistory')}
                            </div>
                          ) : (
                            <div className="space-y-1">
                              {(historyRunsByJob[job.id] ?? []).map((run) => (
                                <div key={run.id} className="flex items-start gap-2 text-xs">
                                  <span
                                    aria-hidden="true"
                                    className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                                      run.status === 'success'
                                        ? 'bg-emerald-500/80'
                                        : run.status === 'error'
                                          ? 'bg-red-500/80'
                                          : 'bg-amber-500/80'
                                    }`}
                                  />
                                  <span className="shrink-0 tabular-nums text-neutral-500 dark:text-zinc-400">
                                    {formatDate(run.started_at)}
                                  </span>
                                  <span
                                    className="truncate text-neutral-500 dark:text-zinc-400"
                                    title={hoverText(run.result || run.error)}
                                  >
                                    {run.error
                                      ? run.error
                                      : run.result
                                        ? cleanPreviewText(run.result)
                                        : ''}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </SettingsCard>
    </SettingsPage>
  );
}
