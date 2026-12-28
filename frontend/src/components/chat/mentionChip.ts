/**
 * One look for every `@` mention chip: the live chips in the composer
 * (built as raw DOM in MentionTextArea) and the chips rendered from the
 * serialized `@[path]` form in sent messages (ClickableContent).
 */

export type MentionKind = 'chat' | 'folder' | 'file';

export const MENTION_ICON_PATHS: Record<MentionKind, string> = {
  chat: 'M20.25 8.511c.884.284 1.5 1.128 1.5 2.097v4.286c0 1.136-.847 2.1-1.98 2.193-.34.027-.68.052-1.02.072v3.091l-3-3c-1.354 0-2.694-.055-4.02-.163a2.115 2.115 0 0 1-.825-.242m9.345-8.334a2.126 2.126 0 0 0-.476-.095 48.64 48.64 0 0 0-8.048 0c-1.131.094-1.976 1.057-1.976 2.192v4.286c0 .837.46 1.58 1.155 1.951m9.345-8.334V6.637c0-1.621-1.152-3.026-2.76-3.235A48.455 48.455 0 0 0 11.25 3c-2.115 0-4.198.137-6.24.402-1.608.209-2.76 1.614-2.76 3.235v6.226c0 1.621 1.152 3.026 2.76 3.235.577.075 1.157.14 1.74.194V21l4.155-4.155',
  folder:
    'M2.25 12.75V12A2.25 2.25 0 0 1 4.5 9.75h15A2.25 2.25 0 0 1 21.75 12v.75m-8.69-6.44-2.12-2.12a1.5 1.5 0 0 0-1.061-.44H4.5A2.25 2.25 0 0 0 2.25 6v12a2.25 2.25 0 0 0 2.25 2.25h15A2.25 2.25 0 0 0 21.75 18V9a2.25 2.25 0 0 0-2.25-2.25h-5.379a1.5 1.5 0 0 1-1.06-.44Z',
  file: 'M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z',
};

/** A path with no extension is most likely a folder; only the icon depends on this guess. */
export function mentionKind(path: string): MentionKind {
  if (path.startsWith('chat://')) return 'chat';
  const name = path.replace(/\\/g, '/').replace(/\/+$/, '').split('/').pop() ?? '';
  return path.endsWith('/') || path.endsWith('\\') || !name.includes('.') ? 'folder' : 'file';
}

export const MENTION_CHIP_CLASS =
  'mention-chip inline-flex max-w-[min(24em,100%)] items-center gap-[0.25em] mx-[0.1em] align-[-0.2em] text-[0.9em] ' +
  'font-medium leading-[1.4] text-neutral-900 whitespace-nowrap dark:text-zinc-100';

export const MENTION_LABEL_CLASS =
  'min-w-0 overflow-x-clip text-ellipsis underline decoration-neutral-400 decoration-[1.5px] ' +
  'underline-offset-[3px] transition-colors dark:decoration-zinc-500 ' +
  'group-hover/mention:decoration-neutral-800 dark:group-hover/mention:decoration-zinc-200';

export const MENTION_CHIP_INTERACTIVE_CLASS =
  'group/mention cursor-pointer rounded-[2px] focus-visible:outline-hidden ' +
  'focus-visible:ring-2 focus-visible:ring-brutal-blue focus-visible:ring-offset-1';

export const MENTION_ICON_CLASS: Record<MentionKind, string> = {
  chat: 'h-[1.05em] w-[1.05em] shrink-0 text-brutal-blue dark:text-sky-400',
  folder: 'h-[1.05em] w-[1.05em] shrink-0 text-amber-600 dark:text-amber-400',
  file: 'h-[1.05em] w-[1.05em] shrink-0 text-neutral-500 dark:text-zinc-400',
};

/** A slash in a box, as the composer's add menu shows slash commands. */
export const COMMAND_ICON_PATH =
  'M6 3.75h12A2.25 2.25 0 0 1 20.25 6v12A2.25 2.25 0 0 1 18 20.25H6A2.25 2.25 0 0 1 3.75 18V6A2.25 2.25 0 0 1 6 3.75ZM14.25 7.5l-4.5 9';

/** A filled block, so the command stands apart from the underlined mentions after it. */
export const COMMAND_CHIP_CLASS =
  'mention-chip inline-flex max-w-[min(24em,100%)] items-center gap-[0.25em] mr-[0.1em] rounded-[3px] ' +
  'px-[0.4em] align-[-0.2em] text-[0.9em] font-medium leading-[1.4] text-neutral-900 ' +
  'whitespace-nowrap dark:bg-zinc-700 dark:text-zinc-100';

export const COMMAND_LABEL_CLASS = 'min-w-0 overflow-x-clip text-ellipsis';

export const COMMAND_ICON_CLASS =
  'h-[1.05em] w-[1.05em] shrink-0 text-neutral-500 dark:text-zinc-400';

/** What a command chip reads: the skill for `/skill <name>`, else the command. */
export function commandLabel(command: string): string {
  const [name, argument] = command.slice(1).split(/ +/);
  return argument ?? name;
}

export const MENTION_ICON_STROKE = '1.75';
