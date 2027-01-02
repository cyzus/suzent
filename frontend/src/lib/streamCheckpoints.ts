import type { AGUIPart } from '../types/agui';
import type { Message } from '../types/api';
import type { StreamCursor } from './recoverableStream';

export interface StreamCheckpoint {
  parts: AGUIPart[];
  cursor?: StreamCursor;
  baseParts?: AGUIPart[];
  startedAtMs?: number;
  role: Message['role'];
}

/** The main window and Regent's side panel can unmount independently. */
export class StreamCheckpoints {
  private readonly entries = new Map<string, StreamCheckpoint>();

  save(chatId: string, checkpoint: StreamCheckpoint): void {
    this.entries.delete(chatId);
    if (!checkpoint.parts.length) return;
    this.entries.set(chatId, checkpoint);
    // Tool outputs can be large. Older runs can always request a fresh snapshot.
    if (this.entries.size > 8) this.entries.delete(this.entries.keys().next().value!);
  }

  get(chatId: string): StreamCheckpoint | undefined {
    return this.entries.get(chatId);
  }

  discard(chatId: string, expected: StreamCheckpoint | undefined): void {
    if (this.entries.get(chatId) === expected) this.entries.delete(chatId);
  }
}
