import React, { useEffect, useState } from 'react';
import type { BackgroundTaskSummary } from '../../hooks/useBackgroundTasks';
import { useI18n } from '../../i18n';
import { isSubAgentActive } from '../chat/subAgentStatus';

export function BackgroundTaskElapsed({
  task,
}: {
  task: BackgroundTaskSummary;
}): React.ReactElement | null {
  const { t } = useI18n();
  const start = Date.parse(task.started_at ?? '');
  const live = Number.isFinite(start) && !task.finished_at && isSubAgentActive(task.status);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    if (!live) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [live, start]);

  const end = live ? now : Date.parse(task.finished_at ?? '');
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null;
  const seconds = Math.floor((end - start) / 1000);
  const duration = seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
  return (
    <span className="font-mono text-[10px] tabular-nums text-neutral-600 dark:text-neutral-300">
      {t('backgroundTasks.elapsed', { duration })}
    </span>
  );
}
