import React, { useState } from 'react';
import { useI18n } from '../../i18n';

interface LogBlockProps {
  title?: string;
  content: string;
}

export const LogBlock: React.FC<LogBlockProps> = ({ title, content }) => {
  const [expanded, setExpanded] = useState(() => {
    return content.length < 300 && content.split('\n').length <= 5;
  });
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const lineCount = content.split('\n').length;

  const copyToClipboard = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="my-4 font-mono text-sm border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 group">
      {/* Header Bar */}
      <div className="flex items-center justify-between px-3 py-2 bg-neutral-50 dark:bg-zinc-800/80 border-b border-neutral-200 dark:border-zinc-700 select-none overflow-hidden">
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <div className="flex items-center justify-center w-5 h-5 bg-neutral-200/80 dark:bg-zinc-700 text-neutral-700 dark:text-neutral-200 font-bold text-[10px] shrink-0">
            <span>{'>_'}</span>
          </div>
          <span className="text-neutral-900 dark:text-neutral-100 font-semibold uppercase tracking-wider text-xs truncate">
            {title || t('logBlock.systemLog')}
          </span>
          <span className="text-neutral-400 dark:text-neutral-500 text-[10px] font-medium shrink-0">
            {t('logBlock.lines', { count: lineCount })}
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={copyToClipboard}
            className="w-7 h-7 flex items-center justify-center text-neutral-500 dark:text-neutral-400 hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-white transition-colors"
            title={t('status.copyToClipboard')}
          >
            {copied ? (
              <svg
                className="w-4 h-4"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2.5}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
              </svg>
            ) : (
              <svg
                className="w-4 h-4"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <rect x="8" y="8" width="12" height="12" rx="2" ry="2" />
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2"
                />
              </svg>
            )}
          </button>
          <button
            onClick={() => setExpanded(!expanded)}
            className="w-7 h-7 flex items-center justify-center text-neutral-500 dark:text-neutral-400 text-base font-semibold hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-white transition-colors uppercase"
            title={expanded ? t('logBlock.collapse') : t('logBlock.expand')}
          >
            {expanded ? '−' : '+'}
          </button>
        </div>
      </div>

      {/* Content Area */}
      <div
        className={`bg-neutral-50/50 dark:bg-zinc-900 transition-all duration-300 ease-in-out overflow-y-auto scrollbar-thin ${expanded ? 'max-h-[800px] opacity-100' : 'max-h-0 opacity-0'}`}
      >
        <div className="w-full p-3">
          <pre className="text-xs text-neutral-800 dark:text-neutral-200 leading-relaxed font-mono whitespace-pre-wrap break-all">
            {content}
          </pre>
        </div>
      </div>

      {/* Footer/Status Bar */}
      <div className="px-3 py-1 bg-neutral-50 dark:bg-zinc-800/60 border-t border-neutral-200 dark:border-zinc-700 text-[10px] text-neutral-500 dark:text-neutral-400 flex justify-between items-center">
        <span>{t('logBlock.chars', { count: content.length })}</span>
        <span>UTF-8</span>
      </div>
    </div>
  );
};
