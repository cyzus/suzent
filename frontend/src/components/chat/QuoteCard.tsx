import React from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';

/** A quote waiting above the composer; it joins the message when it is sent. */
export function QuoteCard({
  text,
  onRemove,
}: {
  text: string;
  onRemove: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  return (
    <div className="group/quote flex items-start gap-2 border-l-[3px] border-brutal-black bg-neutral-100 py-1.5 pl-2.5 pr-1 dark:border-zinc-400 dark:bg-zinc-700/60">
      <p
        className="min-w-0 flex-1 whitespace-pre-wrap break-words text-xs leading-relaxed text-neutral-600 line-clamp-3 dark:text-zinc-300"
        title={text}
      >
        {text}
      </p>
      <button
        type="button"
        onClick={onRemove}
        className="shrink-0 p-0.5 text-neutral-500 hover:bg-neutral-200 hover:text-brutal-black focus:outline-none focus-visible:ring-2 focus-visible:ring-brutal-blue dark:text-zinc-400 dark:hover:bg-zinc-600 dark:hover:text-white"
        title={t('chatInput.removeQuote')}
        aria-label={t('chatInput.removeQuote')}
      >
        <XMarkIcon className="h-3.5 w-3.5 stroke-[2.5]" />
      </button>
    </div>
  );
}

/** How a sent message shows the text it quoted. */
export function QuoteBlock({ children }: { children: React.ReactNode }): React.ReactElement {
  return (
    <div className="mb-1.5 border-l-[3px] border-brutal-black/70 pl-2.5 text-[0.92em] text-neutral-600 dark:border-zinc-500 dark:text-zinc-400">
      {children}
    </div>
  );
}
