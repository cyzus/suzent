import React, { useState } from 'react';
import { ArrowTopRightOnSquareIcon, GlobeAltIcon } from '@heroicons/react/24/outline';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { parseSearchResults } from '../chat/WebSearchRenderer';
import { useI18n } from '../../i18n';

interface WebSearchSidebarViewProps {
  output: string;
}

/** Hostname for a result url, stripped of a leading www. (e.g. "bbc.co.uk"). */
function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

/** Favicon via Google's service, with a quiet globe icon fallback if it fails to load. */
const ResultFavicon: React.FC<{ url: string; className?: string }> = ({
  url,
  className = 'w-4 h-4',
}) => {
  const [failed, setFailed] = useState(false);
  const domain = domainOf(url);
  if (failed || !domain) {
    return (
      <GlobeAltIcon
        className={`${className} shrink-0 text-neutral-400 dark:text-zinc-500`}
        aria-hidden="true"
      />
    );
  }
  return (
    <img
      src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=32`}
      alt=""
      className={`${className} shrink-0 object-contain`}
      onError={() => setFailed(true)}
      loading="lazy"
    />
  );
};

export const WebSearchSidebarView: React.FC<WebSearchSidebarViewProps> = ({ output }) => {
  const { t } = useI18n();
  const { source, results, isSuccess } = parseSearchResults(output);

  // Fallback to MarkdownRenderer if parsing fails or no results (e.g. error messages)
  if (!isSuccess) {
    return (
      <div className="scrollbar-thin h-full overflow-y-auto bg-white p-4 font-sans dark:bg-zinc-900">
        <div className="border border-neutral-200 bg-neutral-50 p-4 text-sm dark:border-zinc-800 dark:bg-zinc-800/50">
          <MarkdownRenderer content={output} />
        </div>
      </div>
    );
  }

  return (
    <div className="scrollbar-thin flex h-full w-full flex-col overflow-y-auto bg-neutral-50 font-sans dark:bg-zinc-900">
      <div className="sticky top-0 z-10 flex shrink-0 items-center justify-between gap-2 border-b border-neutral-200 bg-white/95 px-4 py-2.5 backdrop-blur-xs dark:border-zinc-800 dark:bg-zinc-900/95">
        <span className="truncate font-sans text-xs font-semibold text-neutral-900 dark:text-zinc-100">
          {source}
        </span>
        <span className="shrink-0 border border-neutral-200 bg-neutral-100 px-1.5 py-0.5 font-sans text-[11px] font-medium tabular-nums text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
          {t(results.length === 1 ? 'toolCallBlock.resultOne' : 'toolCallBlock.resultMany', {
            count: results.length,
          })}
        </span>
      </div>

      <div className="flex-1 p-4">
        <div className="flex flex-col gap-2.5">
          {results.map((result, i) => (
            <a
              key={i}
              href={result.url}
              target="_blank"
              rel="noopener noreferrer"
              className="group block border border-neutral-200 bg-white p-3.5 no-underline transition-colors hover:border-neutral-400 hover:bg-neutral-50/80 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:border-zinc-800 dark:bg-zinc-800/40 dark:hover:border-zinc-500 dark:hover:bg-zinc-800/70"
            >
              <span className="flex min-w-0 items-center justify-between gap-2">
                <span className="flex min-w-0 items-center gap-1.5">
                  <ResultFavicon url={result.url} className="h-3.5 w-3.5" />
                  <span className="truncate font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
                    {domainOf(result.url)}
                  </span>
                </span>
                <ArrowTopRightOnSquareIcon
                  className="h-3.5 w-3.5 shrink-0 text-neutral-400 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 dark:text-zinc-500"
                  aria-hidden="true"
                />
              </span>
              <span className="mt-1.5 block line-clamp-2 font-sans text-sm font-semibold leading-snug text-neutral-900 group-hover:underline dark:text-zinc-100">
                {result.title}
              </span>
              <span className="mt-1.5 block line-clamp-4 font-sans text-xs leading-relaxed text-neutral-600 dark:text-zinc-300">
                {result.description}
              </span>
              {result.sources && (
                <span className="mt-2.5 inline-flex w-fit border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 font-sans text-[11px] font-medium text-neutral-500 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-400">
                  {t('toolCallBlock.viaEngine', { engine: result.sources })}
                </span>
              )}
            </a>
          ))}
        </div>
      </div>
    </div>
  );
};
