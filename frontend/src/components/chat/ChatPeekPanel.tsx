import React, { useRef, useState } from 'react';
import { ArrowsPointingOutIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useChatStates } from '../../hooks/useChatStates';
import { useEventBus } from '../../hooks/useEventBus';
import { useI18n } from '../../i18n';
import { needsUser } from '../../lib/chatStates';
import { PanelResizeHandle } from '../PanelResizeHandle';
import { PeekTodo } from '../sidebar/RegentTodo';
import { ChatIdentity } from '../StatusBar';

const WIDTH_KEY = 'suzent.chatPeekWidth';
const MIN_WIDTH_PX = 400;
const DEFAULT_WIDTH_PX = 560;

function storedWidth(): number {
  try {
    const value = Number(localStorage.getItem(WIDTH_KEY));
    return value >= MIN_WIDTH_PX ? value : DEFAULT_WIDTH_PX;
  } catch {
    return DEFAULT_WIDTH_PX;
  }
}

interface ChatPeekPanelProps {
  chatId: string;
  title?: string;
  projectName?: string | null;
  maxWidthPx: number;
  onClose: () => void;
  onExpand: (chatId: string) => void;
  /** The chat itself: a full chat window scoped to `chatId`. */
  renderChat: (chatId: string) => React.ReactNode;
}

/**
 * A chat opened beside Regent, so following a hand-off does not mean leaving
 * it. The panel is only the frame -- the chat's own `Regent / title` line with
 * its resolve box, expand, close, width; inside is the chat's own window.
 */
export const ChatPeekPanel: React.FC<ChatPeekPanelProps> = ({
  chatId,
  title,
  projectName,
  maxWidthPx,
  onClose,
  onExpand,
  renderChat,
}) => {
  const { t } = useI18n();
  const { activeStreams, snapshotReady } = useEventBus();
  const running = snapshotReady && activeStreams.has(chatId);
  const { states } = useChatStates();
  const [width, setWidth] = useState(storedWidth);
  const panelRef = useRef<HTMLElement>(null);

  const changeWidth = (next: number): void => {
    setWidth(next);
    try {
      localStorage.setItem(WIDTH_KEY, String(Math.round(next)));
    } catch {
      /* the width is a convenience */
    }
  };
  const shownWidth = Math.min(width, maxWidthPx);
  const label = title && title !== chatId ? title : t('chatList.untitled');
  const iconButton =
    'inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-neutral-400 hover:bg-neutral-100 hover:text-neutral-700 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:text-neutral-500 dark:hover:bg-zinc-800 dark:hover:text-neutral-200';

  return (
    <aside
      ref={panelRef}
      data-testid="chat-peek-panel"
      aria-label={label}
      className="chat-peek-panel absolute inset-y-0 right-0 z-30 max-w-full md:relative md:inset-auto md:z-auto flex h-full min-h-0 shrink-0 flex-col border-l border-neutral-200 dark:border-zinc-800 bg-neutral-50 dark:bg-zinc-900"
      style={{ width: shownWidth }}
    >
      <PanelResizeHandle
        panelRef={panelRef}
        side="right"
        width={shownWidth}
        minWidth={MIN_WIDTH_PX}
        maxWidth={maxWidthPx}
        defaultWidth={DEFAULT_WIDTH_PX}
        onWidthChange={changeWidth}
      />
      <header className="flex h-11 shrink-0 items-center gap-1 border-b border-neutral-200 pl-4 pr-2 dark:border-zinc-800">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <ChatIdentity
            chatId={chatId}
            title={label}
            projectName={projectName}
            onBackToRegent={chatId.startsWith('subagent-') ? undefined : onClose}
            todoCount={states?.chats.filter(needsUser).length}
          />
          {running && (
            <span
              className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-brutal-yellow"
              title={t('chatMessage.dispatch.peekRunning')}
              aria-label={t('chatMessage.dispatch.peekRunning')}
            />
          )}
        </div>
        <button
          type="button"
          className={iconButton}
          onClick={() => onExpand(chatId)}
          title={t('chatMessage.dispatch.peekExpand')}
          aria-label={t('chatMessage.dispatch.peekExpand')}
        >
          <ArrowsPointingOutIcon className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          className={iconButton}
          onClick={onClose}
          title={t('chatMessage.dispatch.peekClose')}
          aria-label={t('chatMessage.dispatch.peekClose')}
        >
          <XMarkIcon className="h-4 w-4" aria-hidden="true" />
        </button>
      </header>
      <PeekTodo key={chatId} chatId={chatId} />
      <div className="relative flex min-h-0 flex-1">{renderChat(chatId)}</div>
    </aside>
  );
};
