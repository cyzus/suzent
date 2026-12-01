import React, { useEffect, useState } from 'react';
import { useI18n } from '../i18n';
import { getApiBase } from '../lib/api';
import { ContextMenu } from './ContextMenu';
import { itemBase, itemDefault } from './contextMenuStyles';

interface ImageMenuTarget {
  src: string;
  name?: string;
  open?: () => void;
}

interface ImageMenuRequest extends ImageMenuTarget {
  x: number;
  y: number;
  dialog: Element | null;
}

const eventName = 'suzent:image-menu';

export function showImageMenu(event: React.MouseEvent, target: ImageMenuTarget): void {
  const source = new URL(target.src, document.baseURI);
  // External images can render without granting the renderer access to their bytes.
  if (
    (source.protocol === 'https:' || source.protocol === 'http:') &&
    source.origin !== location.origin &&
    source.origin !== new URL(getApiBase(), document.baseURI).origin
  ) {
    return;
  }
  event.preventDefault();
  event.stopPropagation();
  window.dispatchEvent(
    new CustomEvent<ImageMenuRequest>(eventName, {
      detail: {
        ...target,
        x: event.clientX,
        y: event.clientY,
        dialog: event.currentTarget.closest('[data-image-viewer-panel], [role="dialog"]'),
      },
    })
  );
}

async function imageBlob(src: string): Promise<Blob> {
  const response = await fetch(src);
  if (!response.ok) throw new Error('Image unavailable');
  return response.blob();
}

async function clipboardPng(src: string): Promise<Blob> {
  const blob = await imageBlob(src);
  if (blob.type === 'image/png') return blob;
  const url = URL.createObjectURL(blob);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas unavailable');
    context.drawImage(image, 0, 0);
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (png) => (png ? resolve(png) : reject(new Error('PNG conversion failed'))),
        'image/png'
      )
    );
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function ImageContextMenu(): React.ReactElement | null {
  const { t } = useI18n();
  const [menu, setMenu] = useState<ImageMenuRequest | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const show = (event: Event): void => {
      setFailed(false);
      setMenu((event as CustomEvent<ImageMenuRequest>).detail);
    };
    window.addEventListener(eventName, show);
    return () => window.removeEventListener(eventName, show);
  }, []);
  if (!menu) return null;

  const act = async (action: 'open' | 'copy' | 'save'): Promise<void> => {
    try {
      if (action === 'open') menu.open?.();
      if (action === 'copy') {
        await navigator.clipboard.write([
          new ClipboardItem({ 'image/png': clipboardPng(menu.src) }),
        ]);
      }
      if (action === 'save') {
        const source = new URL(menu.src, location.href);
        const path =
          source.searchParams.get('path') ||
          (/^https?:$/.test(source.protocol) ? source.pathname : '');
        const name = menu.name || path.split(/[\\/]/).pop();
        const mime = menu.src.match(/^data:image\/([\w+-]+)/)?.[1]?.split('+')[0];
        const picker = window as Window & {
          showSaveFilePicker?: (options: {
            suggestedName: string;
          }) => Promise<FileSystemFileHandle>;
        };
        if (picker.showSaveFilePicker) {
          const handle = await picker.showSaveFilePicker({
            suggestedName: name || `image.${mime || 'png'}`,
          });
          const blob = await imageBlob(menu.src);
          const stream = await handle.createWritable();
          await stream.write(blob);
          await stream.close();
        } else {
          const blob = await imageBlob(menu.src);
          const url = URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.href = url;
          link.download = name || `image.${blob.type.split('/')[1]?.split('+')[0] || 'png'}`;
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(url), 60000);
        }
      }
      setMenu((current) => (current === menu ? null : current));
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        setMenu(null);
        return;
      }
      setFailed(true);
    }
  };
  return (
    <ContextMenu
      anchor={menu}
      portalRoot={menu.dialog}
      onClose={() => setMenu(null)}
      label={t('imageViewer.menu')}
    >
      {(['open', 'copy', 'save'] as const)
        .filter((action) => action !== 'open' || menu.open)
        .map((action) => (
          <button
            key={action}
            type="button"
            role="menuitem"
            className={`${itemBase} ${itemDefault}`}
            onClick={() => void act(action)}
          >
            {t(`imageViewer.${action}`)}
          </button>
        ))}
      {failed && (
        <p role="alert" className="px-3 py-1 text-xs">
          {t('imageViewer.actionFailed')}
        </p>
      )}
    </ContextMenu>
  );
}
