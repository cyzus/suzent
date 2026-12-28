import React from 'react';
import {
  ArrowsRightLeftIcon,
  ChatBubbleLeftRightIcon,
  CodeBracketIcon,
  ComputerDesktopIcon,
  InboxArrowDownIcon,
} from '@heroicons/react/24/outline';
import type { ChatSource } from '../../types/api';

/** Three members on a ring: an enoxian circle. */
function CircleGlyph({ className }: { className: string }): React.ReactElement {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="8.25" strokeDasharray="3 2.4" />
      <circle cx="12" cy="7.25" r="1.75" fill="currentColor" stroke="none" />
      <circle cx="7.9" cy="14.4" r="1.75" fill="currentColor" stroke="none" />
      <circle cx="16.1" cy="14.4" r="1.75" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function ChatSourceIcon({
  source,
  className = 'h-3.5 w-3.5',
}: {
  source: ChatSource | null;
  className?: string;
}): React.ReactElement {
  switch (source?.kind) {
    case 'circle':
      return <CircleGlyph className={className} />;
    case 'editor':
      return <CodeBracketIcon className={className} aria-hidden="true" />;
    case 'chat_app':
      return <ChatBubbleLeftRightIcon className={className} aria-hidden="true" />;
    case 'suzent':
      return <ComputerDesktopIcon className={className} aria-hidden="true" />;
    case 'a2a':
      return <ArrowsRightLeftIcon className={className} aria-hidden="true" />;
    default:
      return <InboxArrowDownIcon className={className} aria-hidden="true" />;
  }
}
