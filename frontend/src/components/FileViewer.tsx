import { ArtifactActions } from './artifacts/ArtifactCard';
import { ExpandedSurfaceCard } from './ExpandedSurfaceCard';
import React, { useState } from 'react';
import { FilePreview } from './sidebar/FilePreview';
import { useI18n } from '../i18n';
import { WorkspacePanel } from './WorkspacePanel';
import { useChatStore } from '../hooks/useChatStore';
import { getSandboxServeUrl } from '../lib/api';

interface FileViewerProps {
  filePath: string | null;
  fileName: string | null;
  chatId: string | null;
  onClose: () => void;
  line?: number;
  controlAnchor?: DOMRect;
  /** Send the open chat's mount overrides; off when the file belongs to another chat. */
  inheritChatVolumes?: boolean;
  snapshot?: string;
  version?: string;
}

export const FileViewer: React.FC<FileViewerProps> = ({
  filePath,
  fileName,
  chatId,
  onClose,
  controlAnchor,
  line,
  inheritChatVolumes = true,
  snapshot,
  version,
}) => {
  const { t } = useI18n();
  const volumes = useChatStore().config.sandbox_volumes;
  const [toolbarSlot, setToolbarSlot] = useState<HTMLDivElement | null>(null);

  if (!filePath || !chatId) return null;

  const effectiveVolumes = inheritChatVolumes ? volumes : undefined;
  const downloadUrl = getSandboxServeUrl(chatId, filePath, effectiveVolumes, {
    snapshot,
    version,
    download: true,
  });

  const displayName = fileName || t('fileViewer.title');
  const displayPath = filePath !== displayName ? filePath : null;

  return (
    <WorkspacePanel open={Boolean(filePath && chatId)} onClose={onClose}>
      <ExpandedSurfaceCard
        title={displayName}
        navigation={
          <div className="min-w-0 flex flex-col">
            <h2
              title={displayName}
              className="truncate font-sans text-sm font-semibold leading-snug text-neutral-900 dark:text-zinc-100"
            >
              {displayName}
            </h2>
            {displayPath && (
              <p
                title={filePath}
                className="truncate font-mono text-[11px] leading-tight text-neutral-500 dark:text-zinc-400"
              >
                {displayPath}
              </p>
            )}
          </div>
        }
        dockedToolbar
        controlAnchor={controlAnchor}
        onShrink={onClose}
        actions={
          <div className="flex shrink-0 items-center gap-1 text-neutral-600 dark:text-zinc-300">
            <div ref={setToolbarSlot} className="flex shrink-0 items-center gap-1 empty:hidden" />
            <ArtifactActions
              path={filePath}
              chatId={chatId}
              volumes={effectiveVolumes}
              downloadUrl={downloadUrl}
              downloadName={fileName || undefined}
              downloadLabel={
                snapshot ? t('sentFile.downloadVersion') : t('sandbox.contextMenu.download')
              }
              revealLabel={snapshot ? t('sentFile.revealCurrentFile') : undefined}
            />
          </div>
        }
      >
        {/* Content */}
        <div className="min-h-0 flex-1 overflow-auto scrollbar-thin bg-white dark:bg-zinc-900">
          <FilePreview
            line={line}
            filename={fileName || 'file'}
            chatId={chatId}
            path={filePath}
            inheritChatVolumes={inheritChatVolumes}
            toolbarSlot={toolbarSlot}
            snapshot={snapshot}
            version={version}
          />
        </div>
      </ExpandedSurfaceCard>
    </WorkspacePanel>
  );
};
