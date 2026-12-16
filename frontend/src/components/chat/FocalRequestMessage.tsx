import React from 'react';
import { useI18n } from '../../i18n';
import type { FocalRequest } from '../../lib/focalAgent';
import type { Message } from '../../types/api';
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
        <div
          data-regent-note
          className="mt-1 max-w-[85%] text-right text-xs text-neutral-500 dark:text-neutral-400 whitespace-pre-wrap wrap-break-word"
        >
          {t('chatMessage.regentNote', { note: request.note })}
        </div>
      )}
    </>
  );
}
