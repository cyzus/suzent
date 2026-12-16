import React, { useMemo } from 'react';
import { DocumentTextIcon, FolderIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../i18n';

interface ClickableContentProps {
  content: string;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  fileChipTone?: 'accent' | 'neutral';
}

type ContentSegment =
  { type: 'text'; value: string; path: string } | { type: 'path'; value: string; path: string };

function basename(path: string): string {
  const normalized = path.replace(/\\/g, '/').replace(/\/+$/, '');
  return normalized.split('/').pop() || path;
}

/**
 * Minimal fallback for clickable file paths in user messages.
 * Only detects absolute paths with extensions (e.g., /workspace/file.txt).
 * Agent messages should use markdown links with file:// protocol instead.
 */
export const ClickableContent: React.FC<ClickableContentProps> = ({
  content,
  onFileClick,
  fileChipTone = 'accent',
}) => {
  const { t } = useI18n();
  const segments = useMemo(() => {
    if (!content || (!onFileClick && !content.includes('@[chat://'))) return [];

    // File mention chips serialize to `@[path]`. Match those first so a
    // Windows host path like `@[D:/workspace/file.md]` is not split into
    // literal `@[D:` text plus a nested `/workspace/file.md` path match.
    const tokenRegex = /@\[([^\]]+)\]|\/(?:workspace|shared|mnt)\/[\w\-./]+\.\w{2,5}\b/g;

    const parts: ContentSegment[] = [];
    let lastIndex = 0;
    let match;

    while ((match = tokenRegex.exec(content)) !== null) {
      // Add text before the path
      if (match.index > lastIndex) {
        parts.push({
          type: 'text',
          value: content.slice(lastIndex, match.index),
          path: '',
        });
      }

      // Add the path
      const path = match[1] || match[0];
      parts.push({
        type: 'path',
        value: path,
        path,
      });

      lastIndex = match.index + match[0].length;
    }

    // Add remaining text
    if (lastIndex < content.length) {
      parts.push({
        type: 'text',
        value: content.slice(lastIndex),
        path: '',
      });
    }

    return parts;
  }, [content, onFileClick]);

  if (segments.length === 0) {
    return <>{content}</>;
  }

  return (
    <>
      {segments.map((segment, idx) => {
        if (segment.type === 'text') {
          return <React.Fragment key={idx}>{segment.value}</React.Fragment>;
        } else {
          if (segment.path.startsWith('chat://')) {
            let title = segment.path;
            try {
              title = decodeURIComponent(segment.path.split('/').slice(3).join('/'));
            } catch {
              /* Keep malformed references readable. */
            }
            return (
              <span
                key={idx}
                className="inline-flex items-center gap-1 border-2 border-brutal-black bg-brutal-yellow px-2 py-1 text-xs font-bold"
                title={segment.path}
              >
                💬 {title}
              </span>
            );
          }
          const fileName = basename(segment.path);

          return (
            <button
              key={idx}
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onFileClick?.(segment.path, fileName, e.shiftKey);
              }}
              className={`mx-px inline-flex max-w-full items-center gap-1 rounded-[3px] border-2 border-brutal-black px-1.5 align-[-0.2em] text-[0.88em] font-semibold leading-snug cursor-pointer transition-colors focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue focus-visible:ring-offset-2 ${
                fileChipTone === 'neutral'
                  ? 'bg-white text-brutal-black hover:bg-neutral-100 dark:border-zinc-400 dark:bg-zinc-900 dark:text-white dark:hover:bg-zinc-700'
                  : 'bg-brutal-yellow text-brutal-black'
              }`}
              title={t('fileLink.clickToView', { path: segment.path })}
            >
              {/\.[^/]+$/.test(fileName) ? (
                <DocumentTextIcon className="h-[1em] w-[1em] shrink-0 stroke-2 text-neutral-500" />
              ) : (
                <FolderIcon className="h-[1em] w-[1em] shrink-0 stroke-2 text-neutral-500" />
              )}
              <span className="truncate">{fileName || segment.path}</span>
            </button>
          );
        }
      })}
    </>
  );
};
