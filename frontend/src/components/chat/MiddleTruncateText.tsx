import React from 'react';

export interface MiddleTruncateSplit {
  head: string;
  tail: string;
}

const TRAILING_FILENAME_EXT_RE = /^[^\s]+\.[A-Za-z0-9]{1,8}(?::\d+)?$/;
const EXT_SUFFIX_RE = /\.[A-Za-z0-9]{1,8}(?::\d+)?$/;

/**
 * Splits a label whose trailing token is a long filename/path with an extension
 * (e.g. "Editing EnvironmentSummary.tsx" or "EnvironmentSummary.tsx:42") into a
 * shrinkable head and a non-shrinking tail so pure-CSS flexbox performs middle
 * truncation while keeping the extension visible and preserving exact textContent.
 *
 * Returns null for short filenames or non-filename labels (which use tail ellipsis).
 */
export function splitMiddleTruncate(text: string): MiddleTruncateSplit | null {
  if (!text) return null;
  const lastSpace = text.lastIndexOf(' ');
  const token = lastSpace >= 0 ? text.slice(lastSpace + 1) : text;
  if (token.length <= 14 || !TRAILING_FILENAME_EXT_RE.test(token)) {
    return null;
  }
  const extMatch = token.match(EXT_SUFFIX_RE);
  if (!extMatch) return null;
  const desiredTail = Math.max(extMatch[0].length + 3, 7);
  const tailLen = Math.min(token.length - 6, desiredTail);
  if (tailLen <= 0 || text.length - tailLen <= 0) return null;
  return {
    head: text.slice(0, text.length - tailLen),
    tail: text.slice(text.length - tailLen),
  };
}

export const MiddleTruncateText: React.FC<{
  text: string;
  className?: string;
  title?: string;
  disabled?: boolean;
}> = ({ text, className = '', title, disabled = false }) => {
  const split = disabled ? null : splitMiddleTruncate(text);
  if (!split) {
    return (
      <span className={`truncate min-w-0 ${className}`.trim()} title={title}>
        {text}
      </span>
    );
  }
  return (
    <span
      className={`inline-flex min-w-0 max-w-full items-baseline overflow-hidden ${className}`.trim()}
      title={title}
    >
      <span className="truncate min-w-0">{split.head}</span>
      <span className="shrink-0 whitespace-nowrap">{split.tail}</span>
    </span>
  );
};
