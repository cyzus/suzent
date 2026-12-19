import React from 'react';
import { MarkdownRenderer } from './MarkdownRenderer';
import { useI18n } from '../../i18n';
import { ImageWithFallback } from './ImageWithFallback';

interface WebSearchRendererProps {
  output: string;
}

interface SearchResult {
  title: string;
  url: string;
  description: string;
  sources?: string;
}

/** Hostname for a result url, stripped of a leading www. (e.g. "bbc.co.uk"). */
function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

/** Favicon via Google's service, with a 🔗 fallback if it fails to load. */
const ResultFavicon: React.FC<{ url: string; className?: string }> = ({
  url,
  className = 'w-4 h-4',
}) => {
  const domain = domainOf(url);
  if (!domain) {
    return (
      <span className={`inline-flex items-center justify-center leading-none ${className}`}>
        🔗
      </span>
    );
  }
  return (
    <ImageWithFallback
      src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=32`}
      imgClassName={`${className} shrink-0 rounded-[2px] object-contain`}
      fallbackClassName={`inline-flex items-center justify-center leading-none ${className}`}
      fallback="🔗"
    />
  );
};

export function parseSearchResults(output: string): {
  source: string;
  results: SearchResult[];
  isSuccess: boolean;
} {
  try {
    const parsedOutput = JSON.parse(output);

    // Check if it is a ToolResult envelope
    let data = parsedOutput;
    if (
      parsedOutput &&
      typeof parsedOutput === 'object' &&
      'success' in parsedOutput &&
      typeof parsedOutput.message === 'string'
    ) {
      if (!parsedOutput.success) {
        return { source: 'Web Search', results: [], isSuccess: false };
      }
      // Parse the inner JSON payload, falling back to structured metadata.results
      try {
        data = JSON.parse(parsedOutput.message);
      } catch {
        data =
          parsedOutput.metadata && typeof parsedOutput.metadata === 'object'
            ? parsedOutput.metadata
            : { results: [] };
      }
      if (
        (!data || !Array.isArray(data.results) || data.results.length === 0) &&
        parsedOutput.metadata &&
        Array.isArray(parsedOutput.metadata.results)
      ) {
        data = parsedOutput.metadata;
      }
    }

    if (data && data.results && Array.isArray(data.results)) {
      return {
        source: data.source || 'Web Search',
        results: data.results,
        isSuccess: data.results.length > 0,
      };
    }
    return { source: 'Web Search', results: [], isSuccess: false };
  } catch {
    // Fallback for older markdown outputs
    try {
      const sourceMatch = output.match(/# Search Results \(via (.*)\)/);
      const source = sourceMatch ? sourceMatch[1] : 'Web Search';

      const results: SearchResult[] = [];
      const resultRegex =
        /## \d+\. (.*?)\n\*\*URL:\*\* (.*?)\n\*\*Description:\*\* (.*?)(?:\n\*\*Sources:\*\* (.*?))?(?=\n## \d+\. |\n*$)/gs;

      let match;
      while ((match = resultRegex.exec(output)) !== null) {
        results.push({
          title: match[1]?.trim() || '',
          url: match[2]?.trim() || '',
          description: match[3]?.trim() || '',
          sources: match[4]?.trim(),
        });
      }

      return { source, results, isSuccess: results.length > 0 };
    } catch {
      return { source: 'Web Search', results: [], isSuccess: false };
    }
  }
}

export const WebSearchRenderer: React.FC<WebSearchRendererProps> = ({ output }) => {
  const { t } = useI18n();
  const { source, results, isSuccess } = parseSearchResults(output);

  // Fallback to MarkdownRenderer if parsing fails or no results (e.g. error messages)
  if (!isSuccess) {
    return (
      <div className="text-[11px] bg-neutral-50 dark:bg-zinc-800/50 p-2 border border-neutral-200 dark:border-zinc-700/50 rounded-xs">
        <MarkdownRenderer content={output} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 font-sans">
      <div className="flex items-center gap-1.5 pl-0.5">
        <span className="border border-neutral-200 bg-neutral-50 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
          {source}
        </span>
        <span className="font-sans text-[11px] text-neutral-500 dark:text-zinc-400">
          {t(results.length === 1 ? 'toolCallBlock.resultOne' : 'toolCallBlock.resultMany', {
            count: results.length,
          })}
        </span>
      </div>

      <div className="flex flex-col gap-1.5">
        {results.map((result, i) => (
          <a
            key={i}
            href={result.url}
            target="_blank"
            rel="noopener noreferrer"
            className="block border border-neutral-200 bg-white p-2.5 no-underline transition-colors hover:border-neutral-300 hover:bg-neutral-50/70 dark:border-zinc-700 dark:bg-zinc-800/70 dark:hover:border-zinc-600 dark:hover:bg-zinc-800 group"
          >
            <span className="flex items-center gap-1.5 min-w-0">
              <ResultFavicon url={result.url} className="w-3.5 h-3.5" />
              <span className="text-[10.5px] font-mono text-neutral-500 dark:text-neutral-400 truncate">
                {domainOf(result.url)}
              </span>
            </span>
            <span className="block mt-0.5 text-[13px] font-medium text-neutral-900 dark:text-neutral-100 group-hover:underline line-clamp-2">
              {result.title}
            </span>
            <span className="block mt-1 text-[11.5px] text-neutral-600 dark:text-neutral-300 line-clamp-2 leading-relaxed">
              {result.description}
            </span>
            {result.sources && (
              <span className="block mt-1 text-[10px] font-mono text-neutral-400 dark:text-neutral-500">
                {t('toolCallBlock.viaEngine', { engine: result.sources })}
              </span>
            )}
          </a>
        ))}
      </div>
    </div>
  );
};
