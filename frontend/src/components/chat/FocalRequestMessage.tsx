import React from 'react';
import { ChatBubbleLeftRightIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import type { FocalRequest } from '../../lib/focalAgent';
import { triggerPreview } from '../../lib/triggerRows';
import type { Message } from '../../types/api';
import { MarkdownRenderer } from './MarkdownRenderer';
import { EventLine } from './StatusMessages';
import { UserMessage } from './UserMessage';

/**
 * Work Regent handed this chat. The user's own words read as theirs, with
 * whatever Regent added shown under them as Regent's.
 */
export function FocalRequestMessage({
  request,
  message,
  chatId,
  onImageClick,
  onFileClick,
}: {
  request: FocalRequest;
  message?: Message;
  chatId?: string;
  onImageClick?: (src: string) => void;
  onFileClick?: (path: string, name: string, shiftKey?: boolean) => void;
}): React.ReactElement {
  const { t } = useI18n();
  return (
    <>
      <UserMessage
        message={{ ...(message ?? {}), role: 'user', content: request.text }}
        chatId={chatId}
        onImageClick={onImageClick}
        onFileClick={onFileClick}
        senderLabel={t(
          request.quoted ? 'chatMessage.forwardedByRegent' : 'chatMessage.sentByRegent'
        )}
      />
      {request.note && (
        <div data-regent-note className="mt-1 max-w-[85%] text-left">
          <EventLine
            icon={ChatBubbleLeftRightIcon}
            label={(name) => name}
            subject={t('chatMessage.regentNote')}
            preview={triggerPreview(request.note)}
            details={
              <div className="mt-1 max-h-80 overflow-y-auto overscroll-contain border-l border-neutral-200 pl-3 text-xs leading-relaxed wrap-break-word text-neutral-600 dark:border-zinc-700 dark:text-neutral-300">
                <MarkdownRenderer content={request.note} />
              </div>
            }
          />
        </div>
      )}
    </>
  );
}
