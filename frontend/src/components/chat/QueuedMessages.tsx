/**
 * QueuedMessages — messages waiting for the running turn to end.
 *
 * Enter redirects the agent mid-turn; Cmd/Ctrl+Enter holds the message here
 * instead, and each one is sent as its own turn in order. Any of them can
 * still be sent now as a redirect, dropped, or dragged into a new order.
 */
import React, { useState } from 'react';
import { Bars2Icon, XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import type { FileMentionSelection } from '../ChatInputPanel';

export interface QueuedMessage {
  id: string;
  text: string;
  fileMentions: FileMentionSelection[];
  files: File[];
}

interface QueuedMessagesProps {
  items: QueuedMessage[];
  onSteer: (id: string) => void;
  onRemove: (id: string) => void;
  onClear: () => void;
  onMove: (id: string, insertAt: number) => void;
}

// A private type so the composer and the file-drop zone ignore this drag.
const DRAG_TYPE = 'application/x-suzent-queued-message';

const ACTION_CLASS =
  'shrink-0 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-neutral-500 dark:text-neutral-400 hover:text-brutal-black dark:hover:text-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue';

export const QueuedMessages: React.FC<QueuedMessagesProps> = ({
  items,
  onSteer,
  onRemove,
  onClear,
  onMove,
}) => {
  const { t } = useI18n();
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dropAt, setDropAt] = useState<number | null>(null);
  const canReorder = items.length > 1;
  const draggingIndex = items.findIndex((item) => item.id === draggingId);
  // Dropping right above or below the dragged row would leave it in place.
  const showDropLine =
    dropAt !== null &&
    draggingIndex >= 0 &&
    dropAt !== draggingIndex &&
    dropAt !== draggingIndex + 1;

  const endDrag = () => {
    setDraggingId(null);
    setDropAt(null);
  };

  const handleRowDragOver = (event: React.DragEvent<HTMLDivElement>, index: number) => {
    if (!event.dataTransfer.types.includes(DRAG_TYPE)) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = 'move';
    const rect = event.currentTarget.getBoundingClientRect();
    setDropAt(event.clientY < rect.top + rect.height / 2 ? index : index + 1);
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    if (!event.dataTransfer.types.includes(DRAG_TYPE)) return;
    event.preventDefault();
    event.stopPropagation();
    const id = event.dataTransfer.getData(DRAG_TYPE);
    if (id && dropAt !== null) onMove(id, dropAt);
    endDrag();
  };

  const handleHandleKeyDown = (event: React.KeyboardEvent, id: string, index: number) => {
    if (event.key === 'ArrowUp' && index > 0) {
      event.preventDefault();
      onMove(id, index - 1);
    } else if (event.key === 'ArrowDown' && index < items.length - 1) {
      event.preventDefault();
      onMove(id, index + 2);
    }
  };

  return (
    <div
      className="px-1 flex flex-col gap-1"
      role="list"
      aria-label={t('chatInput.queuedLabel')}
      onDragOver={(event) => {
        // Keep the drop allowed over the gaps between rows.
        if (!event.dataTransfer.types.includes(DRAG_TYPE)) return;
        event.preventDefault();
        event.stopPropagation();
      }}
      onDrop={handleDrop}
    >
      <div className="flex items-center justify-between gap-2 px-1">
        <span className="text-[10px] font-mono font-bold uppercase tracking-wide text-neutral-500 dark:text-neutral-400">
          {t('chatInput.queuedCount', { count: items.length })}
        </span>
        {items.length > 1 && (
          <button type="button" onClick={onClear} className={ACTION_CLASS}>
            {t('chatInput.cancelAllQueued')}
          </button>
        )}
      </div>
      {items.map((item, index) => (
        <div
          key={item.id}
          role="listitem"
          onDragOver={(event) => handleRowDragOver(event, index)}
          className={`group relative flex items-start gap-2 min-w-0 px-2 py-1 bg-white dark:bg-zinc-800 border-2 border-dashed border-neutral-300 dark:border-zinc-600 ${
            item.id === draggingId ? 'opacity-50' : ''
          }`}
        >
          {showDropLine &&
            (dropAt === index || (dropAt === items.length && index === items.length - 1)) && (
              <div
                aria-hidden
                className={`pointer-events-none absolute left-0 right-0 h-0.5 bg-brutal-blue ${
                  dropAt === index ? 'top-[-5px]' : 'bottom-[-5px]'
                }`}
              />
            )}
          {canReorder ? (
            <button
              type="button"
              draggable
              onDragStart={(event) => {
                event.dataTransfer.setData(DRAG_TYPE, item.id);
                event.dataTransfer.effectAllowed = 'move';
                const row = event.currentTarget.closest('[role="listitem"]');
                if (row) event.dataTransfer.setDragImage(row, 12, 12);
                setDraggingId(item.id);
              }}
              onDragEnd={endDrag}
              onKeyDown={(event) => handleHandleKeyDown(event, item.id, index)}
              className="shrink-0 p-0.5 cursor-grab active:cursor-grabbing text-neutral-400 hover:text-brutal-black dark:hover:text-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
              title={t('chatInput.reorderQueuedHint')}
              aria-label={t('chatInput.reorderQueued', {
                position: index + 1,
                count: items.length,
              })}
            >
              <Bars2Icon className="w-4 h-4" />
            </button>
          ) : (
            <span className="shrink-0 font-mono text-xs leading-5 text-neutral-400" aria-hidden>
              &rarr;
            </span>
          )}
          <div className="min-w-0 flex-1">
            <div className="text-sm leading-5 text-neutral-700 dark:text-neutral-200 whitespace-pre-wrap wrap-break-word line-clamp-3">
              {item.text}
            </div>
            {item.files.length > 0 && (
              <div className="text-[10px] font-mono text-neutral-500 dark:text-neutral-400 truncate">
                {item.files.map((file) => file.name).join(', ')}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => onSteer(item.id)}
            // Mouse users see it on hover; touch screens and keyboard focus always show it.
            className="[@media(hover:hover)]:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity shrink-0 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide border-2 border-brutal-black bg-brutal-yellow hover:brightness-95 text-brutal-black focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
            title={t('chatInput.steerQueuedHint')}
          >
            {t('chatInput.steerQueued')}
          </button>
          <button
            type="button"
            onClick={() => onRemove(item.id)}
            className="shrink-0 p-0.5 text-neutral-400 hover:text-brutal-black dark:hover:text-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
            title={t('chatInput.removeQueued')}
            aria-label={t('chatInput.removeQueued')}
          >
            <XMarkIcon className="w-4 h-4" />
          </button>
        </div>
      ))}
    </div>
  );
};
