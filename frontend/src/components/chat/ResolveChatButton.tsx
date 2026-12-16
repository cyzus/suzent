import React, { useEffect, useRef, useState } from 'react';
import { CheckIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { resolveChat, useChatStates } from '../../hooks/useChatStates';
import { canResolve, fetchChatState, withResolved, type ChatStateRow } from '../../lib/chatStates';

/**
 * Resolve the open chat, or reopen it, from its header. The header shows it on
 * chats opened from Regent's board, and it renders only for chats the board
 * tracks. A chat too quiet for the board is looked up on its own.
 */
export function ResolveChatButton({ chatId }: { chatId: string }): React.ReactElement | null {
  const { t } = useI18n();
  const { states } = useChatStates();
  const boardRow = states?.chats.find((item) => item.chatId === chatId) ?? null;
  const [ownRow, setOwnRow] = useState<ChatStateRow | null>(null);
  const [failed, setFailed] = useState(false);
  // Clicks while a save is out would race it, so they wait instead of the button dimming.
  const saving = useRef(false);

  useEffect(() => setFailed(false), [chatId]);

  useEffect(() => {
    // A lookup during a save would read the old state over the shown one.
    if (boardRow || saving.current) return;
    let current = true;
    fetchChatState(chatId)
      .then((row) => current && setOwnRow(row))
      .catch(() => {});
    return () => {
      current = false;
    };
    // The board refreshing is what can change a quiet chat's state.
  }, [chatId, boardRow, states]);

  const row = boardRow ?? (ownRow?.chatId === chatId ? ownRow : null);
  if (!row) return null;
  const resolved = row.state === 'resolved';
  const blocked = !resolved && !canResolve(row);
  const label = failed
    ? t('chatBoard.failed')
    : blocked
      ? t('chatBoard.answerFirst')
      : resolved
        ? t('chatBoard.reopen')
        : t('chatBoard.resolve');
  return (
    <button
      type="button"
      disabled={blocked}
      aria-pressed={resolved}
      aria-label={label}
      title={label}
      onClick={() => {
        if (saving.current) return;
        saving.current = true;
        setFailed(false);
        // The board's copy updates itself; a quiet chat's own row is shown here.
        if (!boardRow) setOwnRow(withResolved(row, !resolved, new Date()));
        resolveChat(chatId, !resolved)
          .catch(() => {
            if (!boardRow) setOwnRow(row);
            setFailed(true);
          })
          .finally(() => {
            saving.current = false;
          });
      }}
      className={`inline-flex h-6 w-6 shrink-0 items-center justify-center self-center border border-neutral-300 dark:border-zinc-600 transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue disabled:opacity-60 ${failed ? 'bg-brutal-red text-white' : resolved ? 'bg-brutal-green text-brutal-black' : 'text-neutral-500 enabled:hover:bg-brutal-green enabled:hover:text-brutal-black dark:text-neutral-300'}`}
    >
      <CheckIcon className="h-3.5 w-3.5 stroke-3" aria-hidden="true" />
    </button>
  );
}
