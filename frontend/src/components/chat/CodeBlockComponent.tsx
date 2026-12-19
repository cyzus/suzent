import React, { useMemo, useRef, useState } from 'react';
import DOMPurify from 'dompurify';
import { useI18n } from '../../i18n';
import { MermaidDiagram } from '../MermaidDiagram';
import { useSelectionContainment } from '../../hooks/useSelectionContainment';

interface CodeBlockComponentProps {
  lang?: string;
  content: string;
  isStreaming?: boolean;
  showCursor?: boolean;
}

export const CodeBlockComponent: React.FC<CodeBlockComponentProps> = ({
  lang,
  content,
  isStreaming,
  showCursor = true,
}) => {
  const [expanded, setExpanded] = useState(true);
  const [wrapped, setWrapped] = useState(false);
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const lineCount = content.split('\n').length;

  const normalizedLang = (lang || '').toLowerCase();
  const isHtml = normalizedLang === 'html';
  const isMermaid = normalizedLang === 'mermaid';
  const isRenderable = isHtml || isMermaid;
  // Only switch to the rendered preview once streaming has finished, so we don't
  // sanitize/inject half-written markup or parse incomplete diagrams on every token.
  const [showPreview, setShowPreview] = useState(true);
  const renderPreview = isRenderable && showPreview && !isStreaming;
  const sanitizedHtml = useMemo(
    () => (renderPreview && isHtml ? DOMPurify.sanitize(content) : ''),
    [renderPreview, isHtml, content]
  );

  // A code line is often far wider than it is tall, so a drag that slips a few
  // pixels off the line would otherwise select every block above or below it.
  const preRef = useRef<HTMLPreElement>(null);
  useSelectionContainment(preRef, !renderPreview);

  const handleCopy = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const safeLang = (lang || 'text').replace(/[^a-zA-Z0-9_-]/g, '').toLowerCase();

  return (
    <div className="my-3 font-mono text-sm border border-neutral-300/90 dark:border-white/15 bg-white dark:bg-black/25 group/code relative overflow-hidden">
      {/* Header Bar */}
      <div className="flex items-center justify-between gap-3 px-3 py-1.5 bg-neutral-100 dark:bg-zinc-800 border-b border-neutral-200 dark:border-white/10 select-none overflow-hidden">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <span className="text-neutral-700 dark:text-neutral-300 font-semibold uppercase tracking-wide text-[10px] truncate">
            {lang || t('codeBlock.code')}
          </span>
          <span className="font-sans tabular-nums text-neutral-500 dark:text-neutral-400 text-[10px] font-medium shrink-0">
            {t('codeBlock.lines', { count: lineCount })}
          </span>
        </div>
        <div className="flex items-center gap-1 opacity-0 group-hover/code:opacity-100 focus-within:opacity-100 transition-opacity">
          {isRenderable && !isStreaming && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setShowPreview((v) => !v);
              }}
              className="h-6 px-1.5 flex items-center justify-center font-sans text-neutral-600 dark:text-neutral-300 text-[10px] font-semibold uppercase border border-transparent hover:border-neutral-300 dark:hover:border-white/15 hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-neutral-100 transition-colors"
              title={showPreview ? t('codeBlock.viewSource') : t('codeBlock.viewPreview')}
            >
              {showPreview ? t('codeBlock.source') : t('codeBlock.preview')}
            </button>
          )}
          {!renderPreview && (
            <button
              type="button"
              aria-pressed={wrapped}
              aria-label={wrapped ? t('codeBlock.unwrapLines') : t('codeBlock.wrapLines')}
              onClick={(e) => {
                e.stopPropagation();
                setWrapped((v) => !v);
              }}
              className="w-6 h-6 flex items-center justify-center text-neutral-600 dark:text-neutral-300 border border-transparent hover:border-neutral-300 dark:hover:border-white/15 hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-neutral-100 transition-colors"
              title={wrapped ? t('codeBlock.unwrapLines') : t('codeBlock.wrapLines')}
            >
              {wrapped ? (
                <svg
                  className="w-3.5 h-3.5"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={2}
                  aria-hidden="true"
                >
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 6h12" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 12h18" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M18 9l3 3-3 3" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 18h10" />
                </svg>
              ) : (
                <svg
                  className="w-3.5 h-3.5"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={2}
                  aria-hidden="true"
                >
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 6h18" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 12h15a3 3 0 010 6h-4" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16 15l-3 3 3 3" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 18h6" />
                </svg>
              )}
            </button>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className="w-6 h-6 flex items-center justify-center text-neutral-600 dark:text-neutral-300 border border-transparent hover:border-neutral-300 dark:hover:border-white/15 hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-neutral-100 transition-colors"
            title={t('codeBlock.copyCode')}
          >
            {copied ? (
              <svg
                className="w-3.5 h-3.5"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={3}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
              </svg>
            ) : (
              <svg
                className="w-3.5 h-3.5"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2.5}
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
            type="button"
            onClick={() => setExpanded(!expanded)}
            className="w-6 h-6 flex items-center justify-center text-neutral-600 dark:text-neutral-300 text-sm font-semibold border border-transparent hover:border-neutral-300 dark:hover:border-white/15 hover:bg-neutral-200/70 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-neutral-100 transition-colors uppercase"
            title={expanded ? t('codeBlock.collapse') : t('codeBlock.expand')}
          >
            {expanded ? '−' : '+'}
          </button>
        </div>
      </div>

      {/* Content Area */}
      <div
        className={`bg-white dark:bg-transparent overflow-hidden ${expanded ? 'block' : 'hidden'}`}
      >
        {renderPreview && isMermaid ? (
          <div className="px-3 py-2.5">
            <MermaidDiagram code={content} />
          </div>
        ) : renderPreview && isHtml ? (
          <div
            className="max-w-full px-3 py-2.5 overflow-x-auto bg-white text-brutal-black"
            dangerouslySetInnerHTML={{ __html: sanitizedHtml }}
          />
        ) : (
          <pre
            ref={preRef}
            style={{
              fontSize: 'var(--suzent-chat-code-font-size, 0.75rem)',
              lineHeight: 'var(--suzent-chat-code-line-height, 1.55)',
            }}
            className={`max-w-full text-[12px] text-neutral-800 dark:text-neutral-200 px-3 py-2.5 leading-5 scrollbar-thin bg-transparent! font-mono m-0 ${
              wrapped
                ? 'overflow-x-hidden whitespace-pre-wrap! wrap-anywhere'
                : 'overflow-x-auto whitespace-pre'
            }`}
          >
            <code
              className={`language-${safeLang} ${wrapped ? 'whitespace-pre-wrap! wrap-anywhere' : ''}`}
            >
              {content}
              {isStreaming && showCursor && (
                <span className="animate-brutal-blink inline-block w-2.5 h-4 bg-neutral-600 dark:bg-neutral-300 align-middle ml-1"></span>
              )}
            </code>
          </pre>
        )}
      </div>
    </div>
  );
};
