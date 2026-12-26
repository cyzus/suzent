import React from 'react';
import { useI18n } from '../../i18n';
import type { ChatStatePr } from '../../lib/chatStates';
import { openUrl } from '../../lib/desktop';
import { prStateMeta } from '../../lib/pullRequestStatus';

interface ChatPrStatusProps {
  pr: ChatStatePr;
  className?: string;
}

/** A chat's pull request as its number and state; clicking opens it. */
export function ChatPrStatus({ pr, className = '' }: ChatPrStatusProps): React.ReactElement {
  const { t } = useI18n();
  const meta = prStateMeta(t, {
    number: pr.number,
    title: pr.title ?? '',
    state: pr.state,
    url: pr.url ?? '',
    is_draft: pr.isDraft ?? false,
  });
  return (
    <button
      type="button"
      onClick={() => pr.url && void openUrl(pr.url)}
      title={pr.title || undefined}
      className={`inline-flex items-center gap-1 tabular-nums hover:underline focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${className}`}
    >
      <span className="text-neutral-500 dark:text-zinc-400">#{pr.number}</span>
      {meta && <span className={meta.className}>{meta.label}</span>}
    </button>
  );
}
