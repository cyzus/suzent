/**
 * QueuedMessages — messages waiting for the running turn to end.
 *
 * Enter redirects the agent mid-turn; Cmd/Ctrl+Enter holds the message here
 * instead, and each one is sent as its own turn in order. Any of them can
 * still be edited, sent now as a redirect, dropped, or dragged into a new order.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUturnRightIcon,
  Bars2Icon,
  PencilSquareIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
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
  onEdit: (id: string, text: string) => void;
  /** The message being edited, held back from sending until the edit ends. */
  onEditingChange?: (id: string | null) => void;
}

// A private type so the composer and the file-drop zone ignore this drag.
const DRAG_TYPE = 'application/x-suzent-queued-message';

const ICON_BUTTON_CLASS =
  'shrink-0 inline-flex h-6 w-6 items-center justify-center text-neutral-400 hover:text-brutal-black dark:hover:text-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue';

// Mouse users see row actions on hover; touch screens and keyboard focus always show them.
const HOVER_REVEAL_CLASS =
  '[@media(hover:hover)]:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity';

interface QueuedMessageEditorProps {
  initialText: string;
  onSave: (text: string) => void;
  onCancel: () => void;
}

const QueuedMessageEditor: React.FC<QueuedMessageEditorProps> = ({
  initialText,
  onSave,
  onCancel,
}) => {
  const { t } = useI18n();
  const [draft, setDraft] = useState(initialText);
  const ref = useRef<HTMLTextAreaElement>(null);
  const done = useRef(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(el.value.length, el.value.length);
  }, []);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  }, [draft]);

  const finish = (save: boolean) => {
    if (done.current) return;
    done.current = true;
    const text = draft.trim();
    if (save && text) onSave(text);
    else onCancel();
  };

  return (
    <div className="min-w-0 flex-1">
      <textarea
        ref={ref}
        value={draft}
        rows={1}
        aria-label={t('chatInput.editQueued')}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={() => finish(true)}
        onKeyDown={(event) => {
          if (isImeComposing(event)) return;
          if (event.key === 'Escape') {
            event.preventDefault();
            finish(false);
          } else if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault();
            finish(true);
          }
        }}
        className="block w-full max-h-48 resize-none overflow-y-auto bg-transparent text-sm leading-5 text-brutal-black dark:text-white focus:outline-hidden"
      />
      <div className="mt-0.5 text-[10px] font-mono text-neutral-400 dark:text-neutral-500">
        {t('chatInput.editQueuedHint')}
      </div>
    </div>
  );
};

export const QueuedMessages: React.FC<QueuedMessagesProps> = ({
  items,
  onSteer,
  onRemove,
  onClear,
  onMove,
  onEdit,
  onEditingChange,
}) => {
  const { t } = useI18n();
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dropAt, setDropAt] = useState<number | null>(null);
  const [editingId, setEditingIdState] = useState<string | null>(null);
  const canReorder = items.length > 1 && editingId === null;
  const draggingIndex = items.findIndex((item) => item.id === draggingId);
  // Dropping right above or below the dragged row would leave it in place.
  const showDropLine =
    dropAt !== null &&
    draggingIndex >= 0 &&
    dropAt !== draggingIndex &&
    dropAt !== draggingIndex + 1;

  const setEditingId = (id: string | null) => {
    setEditingIdState(id);
    onEditingChange?.(id);
  };

  // A message that leaves the queue while being edited (sent now, cancelled)
  // must not keep the rest of the queue on hold.
  useEffect(() => {
    if (editingId && !items.some((item) => item.id === editingId)) {
      setEditingIdState(null);
      onEditingChange?.(null);
    }
  }, [items, editingId, onEditingChange]);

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
      className="flex flex-col gap-1.5"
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
          <button
            type="button"
            onClick={onClear}
            className="shrink-0 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-neutral-500 dark:text-neutral-400 hover:text-brutal-black dark:hover:text-white focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
          >
            {t('chatInput.cancelAllQueued')}
          </button>
        )}
      </div>
      {items.map((item, index) => {
        const editing = item.id === editingId;
        return (
          <div
            key={item.id}
            role="listitem"
            draggable={canReorder || undefined}
            onDragStart={(event) => {
              event.dataTransfer.setData(DRAG_TYPE, item.id);
              event.dataTransfer.effectAllowed = 'move';
              setDraggingId(item.id);
            }}
            onDragEnd={endDrag}
            onDragOver={(event) => handleRowDragOver(event, index)}
            className={`group relative flex items-start gap-2 min-w-0 pl-1.5 pr-1 py-1 bg-white dark:bg-zinc-800 border-2 transition-colors ${
              editing
                ? 'border-brutal-black dark:border-white'
                : 'border-neutral-300 dark:border-zinc-600 hover:border-brutal-black dark:hover:border-zinc-400'
            } ${canReorder ? 'cursor-grab active:cursor-grabbing' : ''} ${
              item.id === draggingId ? 'opacity-40' : ''
            }`}
          >
            {showDropLine &&
              (dropAt === index || (dropAt === items.length && index === items.length - 1)) && (
                <div
                  aria-hidden
                  className={`pointer-events-none absolute -left-0.5 -right-0.5 h-0.5 bg-brutal-blue ${
                    dropAt === index ? '-top-[5px]' : '-bottom-[5px]'
                  }`}
                />
              )}
            {canReorder ? (
              <button
                type="button"
                onKeyDown={(event) => handleHandleKeyDown(event, item.id, index)}
                className={`${ICON_BUTTON_CLASS} cursor-grab active:cursor-grabbing`}
                title={t('chatInput.reorderQueuedHint')}
                aria-label={t('chatInput.reorderQueued', {
                  position: index + 1,
                  count: items.length,
                })}
              >
                <Bars2Icon className="w-4 h-4" />
              </button>
            ) : (
              <span
                className="shrink-0 inline-flex h-6 w-6 items-center justify-center font-mono text-[11px] font-bold text-neutral-400"
                aria-hidden
              >
                {index + 1}
              </span>
            )}
            {editing ? (
              <QueuedMessageEditor
                initialText={item.text}
                onSave={(text) => {
                  setEditingId(null);
                  if (text !== item.text) onEdit(item.id, text);
                }}
                onCancel={() => setEditingId(null)}
              />
            ) : (
              <div
                className="min-w-0 flex-1 py-0.5 cursor-text"
                onDoubleClick={() => setEditingId(item.id)}
              >
                <div className="text-sm leading-5 text-neutral-800 dark:text-neutral-100 whitespace-pre-wrap wrap-break-word line-clamp-3">
                  {item.text}
                </div>
                {item.files.length > 0 && (
                  <div className="text-[10px] font-mono text-neutral-500 dark:text-neutral-400 truncate">
                    {item.files.map((file) => file.name).join(', ')}
                  </div>
                )}
              </div>
            )}
            {!editing && (
              <div className={`flex shrink-0 items-center gap-0.5 ${HOVER_REVEAL_CLASS}`}>
                <button
                  type="button"
                  onClick={() => setEditingId(item.id)}
                  className={ICON_BUTTON_CLASS}
                  title={t('chatInput.editQueued')}
                  aria-label={t('chatInput.editQueued')}
                >
                  <PencilSquareIcon className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => onSteer(item.id)}
                  className="shrink-0 inline-flex h-6 items-center gap-1 px-1.5 text-[10px] font-bold uppercase tracking-wide border-2 border-brutal-black bg-brutal-yellow hover:brightness-95 text-brutal-black focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
                  title={t('chatInput.steerQueuedHint')}
                >
                  <ArrowUturnRightIcon className="w-3 h-3 stroke-[2.5]" aria-hidden="true" />
                  {t('chatInput.steerQueued')}
                </button>
                <button
                  type="button"
                  onClick={() => onRemove(item.id)}
                  className={ICON_BUTTON_CLASS}
                  title={t('chatInput.removeQueued')}
                  aria-label={t('chatInput.removeQueued')}
                >
                  <XMarkIcon className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
