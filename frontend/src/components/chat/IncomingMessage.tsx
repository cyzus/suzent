import React from 'react';
import { parseFocalRequest } from '../../lib/focalAgent';
import { FocalRequestMessage } from './FocalRequestMessage';
import { SystemTriggeredMessage } from './StatusMessages';

/**
 * A message the running turn took in partway through, shown where it landed.
 *
 * Another agent's message reaches a busy chat this way rather than as a new
 * turn. Regent relays the user's requests, so its messages read as the user's.
 */
export function IncomingMessage({
  text,
  chatId,
  className,
}: {
  text: string;
  chatId?: string;
  /** The trigger row's inset; inside a plain reply it lines up with the reply's own edge. */
  className?: string;
}): React.ReactElement | null {
  const request = parseFocalRequest(text);
  if (request) {
    return (
      <div className="my-3 flex w-full flex-col items-end">
        <FocalRequestMessage request={request} chatId={chatId} />
      </div>
    );
  }
  if (!text.trim()) return null;
  return (
    <SystemTriggeredMessage
      message={{ role: 'system_triggered', content: text }}
      className={className}
    />
  );
}
