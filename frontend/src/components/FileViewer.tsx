import { ArtifactActions } from './artifacts/ArtifactCard';
import { ExpandedSurfaceCard } from './ExpandedSurfaceCard';
import React, { useState } from 'react';
import { FilePreview } from './sidebar/FilePreview';
import { useI18n } from '../i18n';
import { WorkspacePanel } from './WorkspacePanel';
import { useChatStore } from '../hooks/useChatStore';

interface FileViewerProps {
  filePath: string | null;
  fileName: string | null;
  chatId: string | null;
  onClose: () => void;
  line?: number;
  controlAnchor?: DOMRect;
  /** Send the open chat's mount overrides; off when the file belongs to another chat. */
  inheritChatVolumes?: boolean;
}

export const FileViewer: React.FC<FileViewerProps> = ({
  filePath,
  fileName,
  chatId,
  onClose,
  controlAnchor,
  line,
  inheritChatVolumes = true,
}) => {
  const { t } = useI18n();
  const volumes = useChatStore().config.sandbox_volumes;
  const [toolbarSlot, setToolbarSlot] = useState<HTMLDivElement | null>(null);

  if (!filePath || !chatId) return null;

  return (
    <WorkspacePanel open={Boolean(filePath && chatId)} onClose={onClose}>
      <ExpandedSurfaceCard
        title={fileName || t('fileViewer.title')}
        dockedToolbar
        controlAnchor={controlAnchor}
        onShrink={onClose}
        actions={
          <>
            <div ref={setToolbarSlot} className="flex shrink-0 items-center gap-1 empty:hidden" />
            <ArtifactActions
              path={filePath}
              chatId={chatId}
              volumes={inheritChatVolumes ? volumes : undefined}
            />
          </>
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
          />
        </div>
      </ExpandedSurfaceCard>
    </WorkspacePanel>
  );
};
