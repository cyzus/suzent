import React, { useMemo } from 'react';
import { useI18n } from '../i18n';
import { FileExtensionIcon } from './FileIcon';
import { isKnownExtensionlessFile } from '../lib/fileUtils';
import {
  MENTION_CHIP_CLASS,
  MENTION_LABEL_CLASS,
  MENTION_CHIP_INTERACTIVE_CLASS,
  MENTION_ICON_CLASS,
  MENTION_ICON_PATHS,
  MENTION_ICON_STROKE,
  mentionKind,
  type MentionKind,
} from './chat/mentionChip';

interface ClickableContentProps {
  content: string;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
}

type ContentSegment =
  { type: 'text'; value: string; path: string } | { type: 'path'; value: string; path: string };

const MentionIcon: React.FC<{ kind: MentionKind }> = ({ kind }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={MENTION_ICON_STROKE}
    aria-hidden="true"
    className={MENTION_ICON_CLASS[kind]}
  >
    <path strokeLinecap="round" strokeLinejoin="round" d={MENTION_ICON_PATHS[kind]} />
  </svg>
);

function basename(path: string): string {
  const normalized = path.replace(/\\/g, '/').replace(/\/+$/, '');
  return normalized.split('/').pop() || path;
}

/**
 * Minimal fallback for clickable file paths in user messages.
 * Only detects absolute paths with extensions (e.g., /workspace/file.txt).
 * Agent messages should use markdown links with file:// protocol instead.
 */
export const ClickableContent: React.FC<ClickableContentProps> = ({ content, onFileClick }) => {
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
                className={`${MENTION_CHIP_CLASS} cursor-default`}
                title={segment.path}
              >
                <MentionIcon kind="chat" />
                <span className={MENTION_LABEL_CLASS}>{title}</span>
              </span>
            );
          }
          const fileName = basename(segment.path);
          const isFolder =
            mentionKind(segment.path) === 'folder' && !isKnownExtensionlessFile(segment.path);

          return (
            <button
              key={idx}
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onFileClick?.(segment.path, fileName, e.shiftKey);
              }}
              className={`${MENTION_CHIP_CLASS} ${MENTION_CHIP_INTERACTIVE_CLASS}`}
              title={t('fileLink.clickToView', { path: segment.path })}
            >
              <FileExtensionIcon
                path={segment.path}
                isFolder={isFolder}
                className="h-[1.05em] w-[1.05em] shrink-0"
              />
              <span className={MENTION_LABEL_CLASS}>{fileName || segment.path}</span>
            </button>
          );
        }
      })}
    </>
  );
};
