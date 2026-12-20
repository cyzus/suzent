import { showImageMenu } from '../ImageContextMenu';
import React, { useState } from 'react';
import { getApiBase, getSandboxParams } from '../../lib/api';
import { useChatStore } from '../../hooks/useChatStore';
import { useI18n } from '../../i18n';
import { useChatImages } from '../ChatImageGallery';
import { ImageViewer } from '../ImageViewer';
import { MarkdownRenderer } from './MarkdownRenderer';
import { VideoResultPlayer } from './VideoResultPlayer';
import type { ToolRendererProps } from './ToolCallBlock';

export function getMediaToolPaths({ toolName, parsedArgs, metadata }: ToolRendererProps): string[] {
  const paths =
    toolName === 'generate_image' || toolName === 'edit_image'
      ? metadata?.saved_paths
      : [
          metadata?.visual_path ??
            metadata?.image_path ??
            parsedArgs?.visual_path ??
            parsedArgs?.image_path,
        ];
  return Array.isArray(paths)
    ? [
        ...new Set(
          paths.filter((path): path is string => typeof path === 'string' && !!path.trim())
        ),
      ]
    : [];
}

const ImagePreview: React.FC<{ src: string; path: string; onOpen: (src: string) => void }> = ({
  src,
  path,
  onOpen,
}) => {
  const [failed, setFailed] = useState(false);
  const { t } = useI18n();
  const name = path.split(/[\\/]/).pop() || path;
  return (
    <button
      type="button"
      onContextMenu={(e) => showImageMenu(e, { src, name, open: () => onOpen(src) })}
      onClick={() => onOpen(src)}
      className="group block min-w-0 max-w-full overflow-hidden border border-neutral-200 bg-white text-left cursor-zoom-in transition-colors hover:border-neutral-400 focus-visible:ring-2 focus-visible:ring-brutal-blue dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-500"
    >
      <div className="flex min-h-[72px] min-w-[120px] items-center justify-center bg-neutral-50 dark:bg-zinc-950/60">
        {failed ? (
          <span className="px-4 py-6 text-xs text-neutral-500 dark:text-zinc-400">
            {t('imageTool.previewFailed')}
          </span>
        ) : (
          <img
            src={src}
            alt={name}
            loading="lazy"
            decoding="async"
            onError={() => setFailed(true)}
            className="block max-w-full max-h-80 object-contain"
          />
        )}
      </div>
      <span
        title={name}
        className="block truncate border-t border-neutral-200 bg-white px-2.5 py-1.5 font-mono text-[11px] text-neutral-600 transition-colors group-hover:text-neutral-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:group-hover:text-white"
      >
        {name}
      </span>
    </button>
  );
};

export const MediaToolRenderer: React.FC<ToolRendererProps> = (props) => {
  const { currentChatId, config } = useChatStore();
  const paths = getMediaToolPaths(props);
  const imageUrls = paths.map(
    (path) =>
      `${getApiBase()}/sandbox/serve?${getSandboxParams(currentChatId || '', path, config.sandbox_volumes)}`
  );
  const gallery = useChatImages(imageUrls);
  const [viewingImage, setViewingImage] = useState<string | null>(null);
  if (
    props.toolName === 'analyze_visual' &&
    paths[0] &&
    /\.(mp4|mov|webm|avi|mkv)$/i.test(paths[0])
  ) {
    return (
      <div className="space-y-3 min-w-0">
        {currentChatId && <VideoResultPlayer src={imageUrls[0]} path={paths[0]} />}
        {props.output && <MarkdownRenderer content={props.output} />}
      </div>
    );
  }
  return (
    <div ref={gallery.ref} className="space-y-3 min-w-0">
      {currentChatId && paths.length > 0 && (
        <div className="flex flex-wrap gap-3">
          {paths.map((path) => {
            const src = `${getApiBase()}/sandbox/serve?${getSandboxParams(currentChatId, path, config.sandbox_volumes)}`;
            return (
              <ImagePreview
                key={src}
                src={src}
                path={path}
                onOpen={gallery.open ?? setViewingImage}
              />
            );
          })}
        </div>
      )}
      <ImageViewer
        src={viewingImage}
        onClose={() => setViewingImage(null)}
        images={imageUrls}
        onNavigate={setViewingImage}
      />
      {props.output && <MarkdownRenderer content={props.output} />}
    </div>
  );
};
