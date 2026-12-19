import { useSidebarExpansion } from './SidebarExpansionContext';
import React, { useMemo } from 'react';
import { TextFileEditor } from './TextFileEditor';
import { isImageFile, isPdfFile, isVideoFile, isAudioFile } from '../../lib/fileUtils';
import { getApiBase, getSandboxParams, getSandboxServeUrl } from '../../lib/api';
import { useChatStore } from '../../hooks/useChatStore';

interface FilePreviewProps {
  line?: number;
  filename: string;
  chatId: string;
  path: string;
  inheritChatVolumes?: boolean;
  toolbarSlot?: HTMLElement | null;
  snapshot?: string;
  version?: string;
}

export const FilePreview: React.FC<FilePreviewProps> = ({
  filename,
  line,
  chatId,
  path,
  inheritChatVolumes = true,
  toolbarSlot,
  snapshot,
  version,
}) => {
  const { config } = useChatStore();
  const volumes = inheritChatVolumes ? config.sandbox_volumes : undefined;
  const expanded = useSidebarExpansion()?.expanded ?? false;

  // Construct raw serve URL using the wildcard route for both live files and snapshots
  // so relative links (e.g. <img src="assets/chart.png">) in HTML files resolve against
  // the file's workspace directory instead of `/sandbox/`.
  const serveUrl = useMemo(() => {
    const cleanPath = path.startsWith('/') ? path.slice(1) : path;
    const params = getSandboxParams('', '', volumes, { snapshot, version });
    const encodedPath = cleanPath.split('/').map(encodeURIComponent).join('/');
    const queryPart = params ? `?${params}` : '';

    return `${getApiBase()}/sandbox/serve/${encodeURIComponent(chatId)}/${encodedPath}${queryPart}`;
  }, [chatId, path, volumes, snapshot, version]);

  const downloadUrl = useMemo(
    () =>
      getSandboxServeUrl(chatId, path, volumes, {
        snapshot,
        version,
        download: true,
      }),
    [chatId, path, volumes, snapshot, version]
  );

  // 1. Images
  if (isImageFile(filename)) {
    return (
      <div className="flex items-center justify-center p-8 bg-neutral-50 dark:bg-zinc-900/50 h-full w-full">
        <img
          src={serveUrl}
          alt={filename}
          className={
            expanded
              ? 'max-w-full max-h-full object-contain'
              : 'max-w-full max-h-full object-contain border border-neutral-200 dark:border-zinc-800'
          }
        />
      </div>
    );
  }

  if (isVideoFile(filename)) {
    return (
      <div className="flex items-center justify-center p-4 bg-zinc-950 h-full w-full">
        <video
          key={serveUrl}
          src={serveUrl}
          controls
          playsInline
          preload="metadata"
          className="max-w-full max-h-full"
        />
      </div>
    );
  }

  if (isAudioFile(filename)) {
    return (
      <div className="flex items-center justify-center p-6 bg-neutral-50 dark:bg-zinc-900/50 h-full w-full">
        <audio
          key={serveUrl}
          src={serveUrl}
          controls
          preload="metadata"
          className="w-full max-w-md"
        />
      </div>
    );
  }

  // 2. PDF
  if (isPdfFile(filename)) {
    return (
      <iframe src={serveUrl} className="w-full h-full border-none bg-white" title={filename} />
    );
  }

  const params = getSandboxParams(chatId, path, volumes);
  return (
    <TextFileEditor
      key={JSON.stringify([params, line, snapshot ?? null])}
      line={line}
      params={params}
      filename={filename}
      path={path}
      serveUrl={serveUrl}
      toolbarSlot={toolbarSlot}
      snapshot={snapshot}
      downloadUrl={downloadUrl}
    />
  );
};
