import React, { useState } from 'react';
import { ArrowTopRightOnSquareIcon } from '@heroicons/react/24/outline';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { parseToolResultEnvelope } from '../chat/ToolCallBlock';
import { EmbeddedWebPage } from './EmbeddedWebPage';
import { useI18n } from '../../i18n';

interface WebPageReaderViewProps {
  markdown: string;
  title?: string;
  url?: string;
  visible?: boolean;
}

export const WebPageReaderView: React.FC<WebPageReaderViewProps> = ({
  markdown,
  title,
  url,
  visible = true,
}) => {
  const { t } = useI18n();
  const [showReader, setShowReader] = useState(false);
  const content = parseToolResultEnvelope(markdown)?.message ?? markdown;
  let browserUrl: string | null = null;
  try {
    const parsed = new URL(url || '');
    if (['http:', 'https:'].includes(parsed.protocol) && !parsed.username && !parsed.password) {
      browserUrl = parsed.href;
    }
  } catch {
    // Historical tool calls may have no usable URL; their extracted text is still available.
  }

  const displayTitle = title || t('webActivities.webPage');

  return (
    <div className="flex h-full w-full flex-col bg-white font-sans dark:bg-zinc-900">
      {/* Header */}
      <div className="sticky top-0 z-10 flex shrink-0 items-center justify-between gap-3 border-b border-neutral-200 bg-white/95 px-4 py-2.5 backdrop-blur-xs dark:border-zinc-800 dark:bg-zinc-900/95">
        <div className="min-w-0 flex-1">
          <h3
            title={displayTitle}
            className="truncate font-sans text-sm font-semibold leading-snug text-neutral-900 dark:text-zinc-100"
          >
            {displayTitle}
          </h3>
          {url && (
            <div className="mt-0.5 flex min-w-0 items-center font-mono text-[11px] leading-tight text-neutral-500 dark:text-zinc-400">
              {browserUrl ? (
                <a
                  href={browserUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={url}
                  className="truncate transition-colors hover:text-neutral-900 hover:underline focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:hover:text-zinc-100"
                >
                  {url}
                </a>
              ) : (
                <span title={url} className="truncate">
                  {url}
                </span>
              )}
            </div>
          )}
        </div>

        {browserUrl && (
          <div className="flex shrink-0 items-center gap-1.5">
            <div
              role="group"
              aria-label={t('webActivities.webPage')}
              className="flex items-center border border-neutral-200 bg-neutral-100 p-0.5 dark:border-zinc-700 dark:bg-zinc-800"
            >
              <button
                type="button"
                onClick={() => setShowReader(false)}
                aria-pressed={!showReader}
                className={`px-2 py-0.5 font-sans text-xs font-medium whitespace-nowrap transition-colors focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue ${
                  !showReader
                    ? 'bg-white text-neutral-900 shadow-xs dark:bg-zinc-700 dark:text-zinc-100'
                    : 'text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100'
                }`}
              >
                {t('webActivities.showPage')}
              </button>
              <button
                type="button"
                onClick={() => setShowReader(true)}
                aria-pressed={showReader}
                className={`px-2 py-0.5 font-sans text-xs font-medium whitespace-nowrap transition-colors focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue ${
                  showReader
                    ? 'bg-white text-neutral-900 shadow-xs dark:bg-zinc-700 dark:text-zinc-100'
                    : 'text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100'
                }`}
              >
                {t('webActivities.showReader')}
              </button>
            </div>
            <a
              href={browserUrl}
              target="_blank"
              rel="noopener noreferrer"
              title={browserUrl}
              aria-label={browserUrl}
              className="inline-flex h-7 w-7 items-center justify-center border border-transparent text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-neutral-900 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              <ArrowTopRightOnSquareIcon
                className="h-4 w-4"
                strokeWidth={1.75}
                aria-hidden="true"
              />
            </a>
          </div>
        )}
      </div>

      {browserUrl && !showReader ? (
        <div className="min-h-0 flex-1">
          <EmbeddedWebPage url={browserUrl} visible={visible} />
        </div>
      ) : (
        <div className="scrollbar-thin w-full flex-1 overflow-y-auto bg-white px-6 py-8 sm:px-8 dark:bg-zinc-900">
          <div className="prose prose-sm md:prose-base mx-auto max-w-2xl dark:prose-invert prose-headings:font-sans prose-headings:font-semibold prose-pre:rounded-none prose-pre:border prose-pre:border-neutral-200 prose-pre:bg-neutral-50 dark:prose-pre:border-zinc-700 dark:prose-pre:bg-zinc-800/60">
            <MarkdownRenderer content={content} />
          </div>
        </div>
      )}
    </div>
  );
};
