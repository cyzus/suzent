import React, { useState } from 'react';
import type { A2UIImage } from '../../../types/a2ui';
import { useChatCoreStore } from '../../../hooks/useChatStore';
import { useI18n } from '../../../i18n';
import { getSandboxServeUrl } from '../../../lib/api';
import { ImageViewer } from '../../ImageViewer';

interface Props {
  component: A2UIImage;
  /** Cover of a card: runs edge to edge, with its caption lined up with the card's text. */
  cover?: boolean;
}

const ASPECT_CLASSES: Record<NonNullable<A2UIImage['aspect']>, string> = {
  auto: 'w-full h-auto object-contain',
  square: 'w-full aspect-square object-cover',
  video: 'w-full aspect-video object-cover',
  wide: 'w-full aspect-[16/9] object-cover',
  portrait: 'w-full aspect-[3/4] object-cover',
};

export type A2UIImageSource = { kind: 'url'; url: string } | { kind: 'file'; path: string };

/** Sorts out what `src` points at; null when it is nothing an image may load from. */
export function resolveImageSource(src: string): A2UIImageSource | null {
  const trimmed = src.trim();
  if (!trimmed || trimmed.startsWith('//')) return null;
  if (/^(https?:\/\/|data:image\/|blob:|\/sandbox\/serve[/?])/i.test(trimmed)) {
    return { kind: 'url', url: trimmed };
  }
  // A single letter before the colon is a Windows drive, not a protocol.
  if (/^[a-z][a-z0-9+.-]+:/i.test(trimmed)) return null;
  return { kind: 'file', path: trimmed };
}

export const A2UIImageComponent: React.FC<Props> = ({ component, cover }) => {
  const source = resolveImageSource(component.src);
  if (!source) return null;
  return source.kind === 'file' ? (
    <WorkspaceImage component={component} cover={cover} path={source.path} />
  ) : (
    <ImageFigure key={source.url} component={component} cover={cover} src={source.url} />
  );
};

function WorkspaceImage({
  path,
  component,
  cover,
}: Props & { path: string }): React.ReactElement | null {
  const { currentChatId, config } = useChatCoreStore();
  if (!currentChatId) return null;
  const src = getSandboxServeUrl(currentChatId, path, config.sandbox_volumes);
  return <ImageFigure key={src} component={component} cover={cover} src={src} />;
}

function ImageFigure({
  src,
  component,
  cover = false,
}: Props & { src: string }): React.ReactElement {
  const { t } = useI18n();
  const [failed, setFailed] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const { caption, subtitle } = component;
  const alt = component.alt || caption || '';
  const aspectCls =
    ASPECT_CLASSES[component.aspect ?? (cover ? 'video' : 'auto')] ?? ASPECT_CLASSES.auto;
  const frameCls = cover
    ? 'border-b border-neutral-200 dark:border-zinc-700'
    : 'border border-neutral-200 dark:border-zinc-700';

  return (
    <figure className="m-0 flex min-w-0 flex-col">
      <div className={`overflow-hidden bg-neutral-100 dark:bg-zinc-800 ${frameCls}`}>
        {failed ? (
          <div className="flex aspect-video w-full items-center justify-center px-3 text-center text-xs text-neutral-500 dark:text-zinc-400">
            {alt || t('a2uiCommon.imageUnavailable')}
          </div>
        ) : (
          <button
            type="button"
            aria-label={alt || t('a2uiCommon.openImage')}
            onClick={() => setZoomed(true)}
            className="block w-full cursor-zoom-in"
          >
            <img
              src={src}
              alt={alt}
              loading="lazy"
              onError={() => setFailed(true)}
              className={`block ${aspectCls}`}
            />
          </button>
        )}
      </div>
      {(caption || subtitle) && (
        <figcaption className={`flex flex-col gap-0.5 ${cover ? 'px-3 pt-3' : 'pt-2 text-center'}`}>
          {caption && (
            <span
              className={`font-semibold leading-snug text-brutal-black dark:text-neutral-100 ${cover ? 'text-sm' : 'text-[13px]'}`}
            >
              {caption}
            </span>
          )}
          {subtitle && (
            <span className="text-xs leading-snug text-neutral-500 dark:text-zinc-400">
              {subtitle}
            </span>
          )}
        </figcaption>
      )}
      <ImageViewer src={zoomed ? src : null} onClose={() => setZoomed(false)} />
    </figure>
  );
}
