import type { Message } from '../types/api';
import type { AGUIPart } from '../types/agui';

export function lastReplyPart(message: Partial<Message>): AGUIPart | undefined {
  const parts = message.parts?.filter(
    (part) =>
      part.type === 'tool' ||
      part.type === 'reasoning' ||
      (part.type === 'text' && part.text?.trim()) ||
      part.type === 'a2ui'
  );
  return parts?.at(-1);
}

export function hasToolContinuation(message: Partial<Message>): boolean {
  return lastReplyPart(message)?.type === 'tool';
}
