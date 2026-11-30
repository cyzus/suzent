/**
 * Unsent composer content, one draft per input.
 *
 * Module scope rather than storage: a draft lives for the session, survives the
 * remount that leaving for Settings or Memory causes, and clears on send. Keyed
 * so that switching chats leaves what was typed in each one where it was.
 */

export interface ComposerDraft<Mention> {
  input: string;
  mentions: Mention[];
  files: File[];
}

/** The key for the composer of a chat that does not exist yet. */
export const NEW_CHAT_DRAFT_KEY = '';

export class ComposerDraftStore<Mention> {
  private readonly drafts = new Map<string, ComposerDraft<Mention>>();

  read(key: string): ComposerDraft<Mention> {
    return this.drafts.get(key) ?? { input: '', mentions: [], files: [] };
  }

  write(key: string, patch: Partial<ComposerDraft<Mention>>): void {
    const next = { ...this.read(key), ...patch };
    if (isEmpty(next)) this.drafts.delete(key);
    else this.drafts.set(key, next);
  }

  /** Hand one draft to another key, in front of whatever that key already holds. */
  move(from: string, to: string): void {
    if (from === to) return;
    const source = this.read(from);
    this.drafts.delete(from);
    if (isEmpty(source)) return;
    const target = this.read(to);
    const mergedInput =
      source.input.trim() && target.input.trim()
        ? `${source.input}\n\n${target.input}`
        : source.input.trim()
          ? source.input
          : target.input;
    this.write(to, {
      input: mergedInput,
      mentions: [...source.mentions, ...target.mentions],
      files: [...source.files, ...target.files],
    });
  }

  hasUnsentWork(): boolean {
    for (const draft of this.drafts.values()) {
      if (!isEmpty(draft)) return true;
    }
    return false;
  }
}

function isEmpty(draft: ComposerDraft<unknown>): boolean {
  return draft.input.trim() === '' && draft.mentions.length === 0 && draft.files.length === 0;
}

/** Text typed into a sub-agent's redirect box, kept per task. */
export const subAgentSteerDrafts = new Map<string, string>();
