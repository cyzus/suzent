import { splitQuotes } from '../../lib/composerInsert';
import { QuoteBlock, QuoteText } from './QuoteCard';
import { showImageMenu } from '../ImageContextMenu';
import { FOCAL_CHAT_ID } from '../../lib/focalAgent';
import { useChatImages } from '../ChatImageGallery';
import React, { useEffect, useRef, useState } from 'react';
import type { Message } from '../../types/api';
import { FileIcon } from '../FileIcon';
import { ClickableContent } from '../ClickableContent';
import {
  ArrowDownTrayIcon,
  EyeIcon,
  PencilSquareIcon,
  ArrowPathIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
} from '@heroicons/react/24/outline';
import { getApiBase, getSandboxParams } from '../../lib/api';
import { formatMessageTime } from '../../lib/chatUtils';
import { useChatStore } from '../../hooks/useChatStore';
import { useI18n } from '../../i18n';
import { CopyButton } from './CopyButton';
import { MessageActionMenu } from './MessageActionMenu';
import { copyMessageText, openOwnedMenu, type MessageMenuAction } from './messageMenuActions';
import { BrutalButton } from '../BrutalButton';
import { isImeComposing } from '../../lib/ime';

// Must match the CSS max-w-sm / max-h-64 constraints on the rendered <img>.
const IMG_MAX_W = 384;
const IMG_MAX_H = 256;

/**
 * Downsamples a base64 image to display size via canvas before creating an object URL.
 * Caps the GPU texture to ≤384×256 and enables loading="lazy" (a no-op on data: URLs).
 */
function LazyImage({
  data,
  mimeType,
  alt,
  className,
  title,
  onClick,
  style,
}: {
  data: string;
  mimeType: string;
  alt?: string;
  className?: string;
  title?: string;
  onClick?: () => void;
  style?: React.CSSProperties;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const blobUrlRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    const img = new window.Image();
    img.onload = () => {
      if (cancelled) return;
      const scale = Math.min(1, IMG_MAX_W / img.naturalWidth, IMG_MAX_H / img.naturalHeight);
      const w = Math.round(img.naturalWidth * scale);
      const h = Math.round(img.naturalHeight * scale);

      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        if (!cancelled) setSrc(`data:${mimeType};base64,${data}`);
        return;
      }
      ctx.drawImage(img, 0, 0, w, h);

      const outputMime =
        mimeType === 'image/png' || mimeType === 'image/webp' || mimeType === 'image/jpeg'
          ? mimeType
          : 'image/jpeg';
      canvas.toBlob(
        (blob) => {
          if (cancelled || !blob) return;
          const url = URL.createObjectURL(blob);
          blobUrlRef.current = url;
          setSrc(url);
        },
        outputMime,
        outputMime === 'image/jpeg' ? 0.88 : undefined
      );
    };
    img.onerror = () => {
      if (!cancelled) setSrc(`data:${mimeType};base64,${data}`);
    };
    img.src = `data:${mimeType};base64,${data}`;

    return () => {
      cancelled = true;
      if (blobUrlRef.current) {
        URL.revokeObjectURL(blobUrlRef.current);
        blobUrlRef.current = null;
      }
    };
  }, [data, mimeType]);

  if (!src) {
    return (
      <div className="w-24 h-16 bg-neutral-200 dark:bg-zinc-700 border-2 border-brutal-black animate-pulse" />
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      className={className}
      title={title}
      onClick={onClick}
      style={style}
      loading="lazy"
      decoding="async"
    />
  );
}

/**
 * Sanitizes message content that was accidentally stored as a Python list repr,
 * e.g. "['user text', BinaryContent(data=b'\\x89PNG...')]".
 * Extracts only the human-readable text segments and discards binary blobs.
 */
function sanitizeContent(content: string): string {
  if (!content.includes('BinaryContent(data=')) return content;
  // Truncate at the first BinaryContent object
  let cleaned = content;
  const binaryIdx = cleaned.indexOf(', BinaryContent(');
  if (binaryIdx !== -1) {
    cleaned = cleaned.slice(0, binaryIdx);
  }
  // Strip leading Python list bracket + opening quote: [' or ["
  if (cleaned.startsWith("['") || cleaned.startsWith('["')) {
    cleaned = cleaned.slice(2);
  }
  // Strip trailing quote
  if (cleaned.endsWith("'") || cleaned.endsWith('"')) {
    cleaned = cleaned.slice(0, -1);
  }
  return cleaned;
}

/** A user-attached image normalized from either base64 (`images`) or a file (`files`). */
interface UserImage {
  key: string;
  /** Full-size source for click-to-zoom (data URL or serve URL). */
  fullSrc: string;
  /** base64 payload when available — lets LazyImage downsample without a fetch. */
  data?: string;
  mimeType: string;
  filename?: string;
}

/**
 * Renders a user's image attachment(s). A single image shows as one thumbnail;
 * multiple images become a slideshow with prev/next controls and a counter.
 */
function UserImageGallery({
  images,
  onImageClick,
}: {
  images: UserImage[];
  onImageClick?: (src: string) => void;
}) {
  const gallery = useChatImages(images.map((image) => image.fullSrc));
  const openImage = gallery.open ?? onImageClick;
  const [index, setIndex] = useState(0);
  // Clamp if the image list shrinks (e.g. an edit removed attachments).
  const safeIndex = Math.min(index, images.length - 1);
  const current = images[safeIndex];

  const go = (delta: number) => (e: React.MouseEvent) => {
    e.stopPropagation();
    setIndex((i) => (i + delta + images.length) % images.length);
  };

  const imageMenu = (e: React.MouseEvent): void =>
    showImageMenu(e, {
      src: current.fullSrc,
      name: current.filename,
      open: openImage && (() => openImage(current.fullSrc)),
    });
  const renderThumb = (img: UserImage) =>
    img.data ? (
      <LazyImage
        data={img.data}
        mimeType={img.mimeType}
        alt={img.filename}
        className="max-w-sm max-h-64 border-2 border-brutal-black object-contain bg-white"
        title={img.filename}
        onClick={() => openImage?.(img.fullSrc)}
        style={{ cursor: onImageClick ? 'pointer' : 'default' }}
      />
    ) : (
      <img
        src={img.fullSrc}
        alt={img.filename}
        className="max-w-sm max-h-64 border-2 border-brutal-black object-contain bg-white"
        title={img.filename}
        onClick={() => openImage?.(img.fullSrc)}
        style={{ cursor: onImageClick ? 'pointer' : 'default' }}
        loading="lazy"
        decoding="async"
      />
    );

  if (images.length === 0) return null;

  if (images.length === 1) {
    return (
      <div ref={gallery.ref} className="flex flex-wrap gap-3 justify-end">
        <div onContextMenu={imageMenu} className="relative group animate-brutal-pop">
          {renderThumb(current)}
          {current.filename && (
            <div className="absolute bottom-0 left-0 right-0 bg-brutal-black text-brutal-white text-xs px-2 py-1 font-bold opacity-0 group-hover:opacity-100 transition-opacity duration-100">
              {current.filename}
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div ref={gallery.ref} className="flex justify-end">
      <div className="relative group animate-brutal-pop inline-block">
        <div onContextMenu={imageMenu}>{renderThumb(current)}</div>

        {/* Prev / next controls */}
        <button
          type="button"
          onClick={go(-1)}
          className="absolute left-1 top-1/2 -translate-y-1/2 w-7 h-7 bg-brutal-white border-2 border-brutal-black text-brutal-black flex items-center justify-center shadow-brutal-sm hover:bg-brutal-yellow opacity-0 group-hover:opacity-100 transition-opacity"
          aria-label="Previous image"
        >
          <ChevronLeftIcon className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={go(1)}
          className="absolute right-1 top-1/2 -translate-y-1/2 w-7 h-7 bg-brutal-white border-2 border-brutal-black text-brutal-black flex items-center justify-center shadow-brutal-sm hover:bg-brutal-yellow opacity-0 group-hover:opacity-100 transition-opacity"
          aria-label="Next image"
        >
          <ChevronRightIcon className="w-4 h-4" />
        </button>

        {/* Counter + filename */}
        <div className="absolute bottom-0 left-0 right-0 bg-brutal-black text-brutal-white text-xs px-2 py-1 font-bold flex items-center justify-between gap-2">
          <span className="truncate">{current.filename}</span>
          <span className="shrink-0">
            {safeIndex + 1} / {images.length}
          </span>
        </div>

        {/* Dot indicators */}
        <div className="absolute top-1 left-1/2 -translate-x-1/2 flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
          {images.map((img, i) => (
            <button
              key={img.key}
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setIndex(i);
              }}
              className={`w-2 h-2 border border-brutal-black ${i === safeIndex ? 'bg-brutal-yellow' : 'bg-brutal-white'}`}
              aria-label={`Go to image ${i + 1}`}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

interface UserMessageProps {
  reaction?: string;
  message: Message;
  chatId?: string;
  onImageClick?: (src: string) => void;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  /** Whether this is the latest user message — only it shows edit/rerun controls. */
  isLatest?: boolean;
  /** Resend the latest user message with new text (truncates responses below). */
  onEdit?: (newContent: string) => void;
  /** Re-run the latest user message unchanged. */
  onRerun?: () => void;
  /** Who sent this on the user's behalf, when it did not come from this window. */
  senderLabel?: string;
}

const UserMessageComponent: React.FC<UserMessageProps> = ({
  message,
  reaction,
  chatId,
  onImageClick,
  onFileClick,
  isLatest,
  onEdit,
  onRerun,
  senderLabel,
}) => {
  const { config } = useChatStore();
  const { t } = useI18n();
  const [isEditing, setIsEditing] = useState(false);
  const [menuAnchor, setMenuAnchor] = useState<{ x: number; y: number } | null>(null);
  const [draft, setDraft] = useState('');
  const editTextareaRef = useRef<HTMLTextAreaElement>(null);

  const content = message.content ? sanitizeContent(message.content) : '';
  const { sender, channel, context: hiddenContext } = message.metadata ?? {};
  const label =
    senderLabel ??
    (typeof sender === 'string' && typeof channel === 'string'
      ? t('chatMessage.sentVia', { sender, channel })
      : null);
  // What a relaying client sent for the model alone: kept off the bubble, one
  // click away for anyone who wants to see what the agent was shown.
  const promptContext =
    typeof hiddenContext === 'string' && hiddenContext.trim() ? hiddenContext : null;
  const canEdit = isLatest && !!content && (!!onEdit || !!onRerun);

  const startEditing = () => {
    setDraft(content);
    setIsEditing(true);
  };

  const cancelEditing = () => {
    setIsEditing(false);
    setDraft('');
  };

  const resendEditing = () => {
    const next = draft.trim();
    if (next && next !== content) {
      onEdit?.(next);
    }
    setIsEditing(false);
    setDraft('');
  };

  // Focus + size the edit textarea when entering edit mode.
  useEffect(() => {
    if (!isEditing) return;
    const ta = editTextareaRef.current;
    if (!ta) return;
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
    ta.style.height = '0px';
    ta.style.height = `${Math.min(Math.max(ta.scrollHeight, 40), 240)}px`;
  }, [isEditing]);

  const imageFiles = message.files?.filter((f) => f.mime_type.startsWith('image/')) ?? [];
  const otherFiles = message.files?.filter((f) => !f.mime_type.startsWith('image/')) ?? [];

  // Normalize images into one list for the gallery. Image `files` are
  // authoritative (they carry a serve URL that survives reload, plus an optional
  // base64 preview for instant display); only fall back to the base64-only
  // `message.images` when there are no image files. This prevents the same image
  // rendering twice when a message happens to carry both.
  const galleryImages: UserImage[] =
    imageFiles.length > 0
      ? imageFiles.map((file, idx) => ({
          key: file.id || file.path || String(idx),
          fullSrc: file.preview_data
            ? `data:${file.mime_type};base64,${file.preview_data}`
            : `${getApiBase()}/sandbox/serve?${getSandboxParams(chatId || '', file.path, config.sandbox_volumes)}`,
          data: file.preview_data,
          mimeType: file.mime_type,
          filename: file.filename,
        }))
      : (message.images ?? []).map((img, idx) => ({
          key: img.id || String(idx),
          fullSrc: `data:${img.mime_type};base64,${img.data}`,
          data: img.data,
          mimeType: img.mime_type,
          filename: img.filename,
        }));

  if (!message.content?.trim() && !message.images?.length && !message.files?.length) {
    return null;
  }

  const userMenuActions: MessageMenuAction[] = [];
  if (canEdit && content && !isEditing) {
    userMenuActions.push({
      key: 'copy',
      label: t('chatMessage.copy'),
      onSelect: () => copyMessageText(content),
    });
    if (onEdit) {
      userMenuActions.push({
        key: 'edit',
        label: t('chatMessage.edit'),
        onSelect: startEditing,
      });
    }
    if (onRerun) {
      userMenuActions.push({
        key: 'rerun',
        label: t('chatMessage.rerun'),
        onSelect: () => onRerun(),
      });
    }
  }

  return (
    <div
      className={`w-full max-w-3xl space-y-3 pl-8 md:pl-16 ${chatId === FOCAL_CHAT_ID ? 'regent-user-message' : ''}`}
      onContextMenu={
        userMenuActions.length > 0 ? (event) => openOwnedMenu(event, setMenuAnchor) : undefined
      }
      onKeyDown={
        userMenuActions.length > 0 ? (event) => openOwnedMenu(event, setMenuAnchor) : undefined
      }
    >
      <div
        className={
          chatId === FOCAL_CHAT_ID
            ? `regent-user-content space-y-3 ${reaction && !isEditing ? 'regent-user-content-reacted' : ''}`
            : 'space-y-3'
        }
      >
        {(label || (promptContext && !isEditing)) && (
          <div className="flex flex-col items-end gap-1 pr-1">
            {label && (
              <span className="text-[10px] font-medium text-neutral-400 dark:text-neutral-500">
                {label}
              </span>
            )}
            {promptContext && !isEditing && (
              <details className="group flex w-full flex-col items-end">
                <summary className="ml-auto w-fit cursor-pointer list-none text-[10px] font-medium text-neutral-400 hover:text-neutral-600 dark:text-neutral-500 dark:hover:text-neutral-300 [&::-webkit-details-marker]:hidden">
                  <span className="group-open:hidden">▸ </span>
                  <span className="hidden group-open:inline">▾ </span>
                  {t('chatMessage.promptContext', {
                    size: Math.max(0.1, new Blob([promptContext]).size / 1024).toFixed(1),
                  })}
                </summary>
                <pre className="mt-2 max-h-80 w-full overflow-auto whitespace-pre-wrap break-words border-2 border-brutal-black bg-white px-3 py-2 text-left font-mono text-[11px] leading-relaxed text-neutral-600 dark:border-white/10 dark:bg-zinc-900 dark:text-zinc-400">
                  {promptContext}
                </pre>
              </details>
            )}
          </div>
        )}

        {/* Images — single thumbnail or a slideshow when there are several */}
        <UserImageGallery images={galleryImages} onImageClick={onImageClick} />

        {/* Non-image file attachments — download cards */}
        {otherFiles.length > 0 && (
          <div className="flex flex-col gap-2 items-end">
            {otherFiles.map((file, fileIdx) => {
              const downloadUrl = `${getApiBase()}/sandbox/serve?${getSandboxParams(chatId || '', file.path, config.sandbox_volumes)}`;
              return (
                <div
                  key={fileIdx}
                  className="bg-white dark:bg-zinc-800 border-3 border-brutal-black px-4 py-3 flex items-center gap-3 max-w-md w-full animate-brutal-pop"
                >
                  <FileIcon mimeType={file.mime_type} className="w-6 h-6 shrink-0" />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-bold text-brutal-black dark:text-white truncate">
                      {file.filename}
                    </div>
                    <div className="text-xs text-neutral-500 dark:text-neutral-400">
                      {file.size > 0 ? `${(file.size / 1024).toFixed(1)} KB` : file.mime_type}
                    </div>
                  </div>
                  {chatId && (
                    <div className="flex gap-2">
                      <button
                        onClick={(e) => onFileClick?.(file.path, file.filename, e.shiftKey)}
                        className="shrink-0 p-2 bg-brutal-yellow border-2 border-brutal-black text-brutal-black hover:translate-x-[1px] hover:translate-y-[1px] transition-all"
                        title={t('chatMessage.viewFile')}
                      >
                        <EyeIcon className="w-4 h-4" />
                      </button>
                      <a
                        href={downloadUrl}
                        download={file.filename}
                        className="shrink-0 p-2 bg-brutal-blue border-2 border-brutal-black text-white hover:translate-x-[1px] hover:translate-y-[1px] transition-all"
                        title={t('chatMessage.downloadFile')}
                      >
                        <ArrowDownTrayIcon className="w-4 h-4" />
                      </a>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Text content — edit mode swaps the bubble for a textarea */}
        {message.content && !isEditing && (
          <div className="flex justify-end pr-1 pb-1">
            <div
              className={`relative min-w-0 max-w-full border-2 border-brutal-black bg-neutral-100 px-4 py-2.5 shadow-brutal-sm select-text dark:border-white/10 dark:bg-zinc-800 ${chatId === FOCAL_CHAT_ID ? 'regent-user-bubble' : ''}`}
            >
              <div className="prose prose-sm max-w-none break-words text-brutal-black dark:text-zinc-200 font-sans font-normal leading-relaxed whitespace-pre-wrap">
                {splitQuotes(content).map((part, idx) =>
                  part.quote ? (
                    <QuoteBlock key={idx}>
                      <QuoteText
                        text={part.text}
                        renderText={(text) => (
                          <ClickableContent
                            content={text}
                            onFileClick={onFileClick}
                            fileChipTone="neutral"
                          />
                        )}
                      />
                    </QuoteBlock>
                  ) : (
                    <ClickableContent
                      key={idx}
                      content={part.text}
                      onFileClick={onFileClick}
                      fileChipTone="neutral"
                    />
                  )
                )}
              </div>
            </div>
          </div>
        )}

        {reaction && !isEditing && chatId === FOCAL_CHAT_ID && (
          <div className="regent-reaction-anchor" aria-live="polite">
            <span
              className="regent-reaction"
              role="img"
              aria-label={t('chatMessage.regentReaction', { emoji: reaction })}
              title={t('chatMessage.regentReaction', { emoji: reaction })}
              tabIndex={0}
            >
              <span aria-hidden="true">{reaction}</span>
            </span>
          </div>
        )}
      </div>

      {/* Inline edit form */}
      {isEditing && (
        <div className="space-y-2">
          <textarea
            ref={editTextareaRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onInput={(e) => {
              const ta = e.currentTarget;
              ta.style.height = '0px';
              ta.style.height = `${Math.min(Math.max(ta.scrollHeight, 40), 240)}px`;
            }}
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === 'Escape') {
                e.preventDefault();
                cancelEditing();
              } else if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                e.preventDefault();
                resendEditing();
              }
            }}
            className="w-full resize-none bg-neutral-100 dark:bg-zinc-800 border-2 border-brutal-blue px-4 py-2.5 text-sm leading-relaxed font-sans text-brutal-black dark:text-zinc-200 focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="min-w-0 basis-40 text-xs text-neutral-500 dark:text-neutral-400 flex-1">
              {t('chatMessage.editHint')}
            </span>
            <div className="flex gap-2 shrink-0">
              <BrutalButton onClick={cancelEditing} type="button" size="sm" surface="flat">
                {t('chatMessage.cancel')}
              </BrutalButton>
              <BrutalButton
                onClick={resendEditing}
                type="button"
                variant="primary"
                size="sm"
                disabled={!draft.trim() || draft.trim() === content}
              >
                {t('chatMessage.resend')}
              </BrutalButton>
            </div>
          </div>
        </div>
      )}

      {/* Action toolbar + label + timestamp */}
      {!isEditing && (chatId !== FOCAL_CHAT_ID || canEdit) && (
        <div
          className={`flex items-center justify-end gap-2 ${chatId === FOCAL_CHAT_ID ? 'regent-user-actions' : ''}`}
        >
          {canEdit && (
            <div className="flex items-center gap-1 opacity-0 group-hover/message:opacity-100 focus-within:opacity-100 transition-opacity">
              <CopyButton
                text={content}
                className="w-6 h-6 flex items-center justify-center bg-transparent text-neutral-400 hover:text-brutal-black dark:hover:text-white transition-colors"
              />
              {onEdit && (
                <button
                  onClick={startEditing}
                  type="button"
                  title={t('chatMessage.edit')}
                  className="w-6 h-6 flex items-center justify-center bg-transparent text-neutral-400 hover:text-brutal-black dark:hover:text-white transition-colors"
                >
                  <PencilSquareIcon className="w-3.5 h-3.5" />
                </button>
              )}
              {onRerun && (
                <button
                  onClick={() => onRerun()}
                  type="button"
                  title={t('chatMessage.rerun')}
                  className="w-6 h-6 flex items-center justify-center bg-transparent text-neutral-400 hover:text-brutal-black dark:hover:text-white transition-colors"
                >
                  <ArrowPathIcon className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}
          <div className="text-[10px] font-bold text-neutral-400 uppercase select-none flex items-center gap-2 opacity-0 group-hover/message:opacity-100 focus-within:opacity-100 transition-opacity">
            {chatId !== FOCAL_CHAT_ID && message.timestamp && (
              <span className="normal-case font-normal">
                {formatMessageTime(message.timestamp)}
              </span>
            )}
            <span>{t('chatMessage.userLabel')}</span>
          </div>
        </div>
      )}
      {menuAnchor && userMenuActions.length > 0 && (
        <MessageActionMenu
          anchor={menuAnchor}
          actions={userMenuActions}
          onClose={() => setMenuAnchor(null)}
        />
      )}
    </div>
  );
};

// Memoised alongside AssistantMessage -- see the note there.
export const UserMessage = React.memo(UserMessageComponent);
