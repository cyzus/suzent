import { showImageMenu } from '../ImageContextMenu';
import React, { useState } from 'react';
import {
  ArrowTopRightOnSquareIcon,
  DocumentTextIcon,
  MusicalNoteIcon,
  PhotoIcon,
  VideoCameraIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useChatStore } from '../../hooks/useChatStore';
import { getSandboxServeUrl } from '../../lib/api';
import type { ChatArtifact } from '../../lib/chatArtifacts';
import { ImageViewer } from '../ImageViewer';
import { VideoPlayer } from '../VideoPlayer';
import { ArtifactCover } from '../artifacts/ArtifactCard';

export type OpenArtifact = (path: string, name: string) => void;

function useServeUrl(): (artifact: Pick<ChatArtifact, 'path' | 'version'>) => string {
  const { currentChatId, config } = useChatStore();
  return (artifact) =>
    getSandboxServeUrl(currentChatId || '', artifact.path, config.sandbox_volumes, {
      version: artifact.version,
    });
}

export const ARTIFACT_KIND_ICONS = {
  image: PhotoIcon,
  video: VideoCameraIcon,
  audio: MusicalNoteIcon,
  file: DocumentTextIcon,
} as const;

const Thumbnail: React.FC<{ artifact: ChatArtifact; src: string; onOpen: () => void }> = ({
  artifact,
  src,
  onOpen,
}) => (
  <button
    type="button"
    onClick={onOpen}
    onContextMenu={(e) => showImageMenu(e, { src, name: artifact.name, open: onOpen })}
    title={artifact.displayPath}
    className="group relative aspect-square cursor-zoom-in overflow-hidden border border-neutral-200 bg-neutral-100 transition-colors hover:border-neutral-400 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:border-zinc-800 dark:bg-zinc-800 dark:hover:border-zinc-500"
  >
    <ArtifactCover kind="image" name={artifact.name} src={src} />
  </button>
);

const ArtifactRow: React.FC<{
  artifact: ChatArtifact;
  onOpen: OpenArtifact;
  children?: React.ReactNode;
}> = ({ artifact, onOpen, children }) => {
  const { t } = useI18n();
  const Icon = ARTIFACT_KIND_ICONS[artifact.kind];
  const directory = artifact.displayPath.slice(0, artifact.displayPath.lastIndexOf('/') + 1);
  return (
    <li className="min-w-0">
      <button
        type="button"
        onClick={() => onOpen(artifact.path, artifact.name)}
        title={artifact.displayPath}
        aria-label={t('artifacts.openInFiles', { file: artifact.name })}
        className="group flex w-full min-w-0 items-center gap-2.5 px-2.5 py-2 text-left transition-colors hover:bg-neutral-100 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:hover:bg-zinc-800/70"
      >
        <Icon className="h-4 w-4 shrink-0 text-neutral-400 dark:text-zinc-500" />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-sans text-xs font-medium leading-5 text-neutral-900 dark:text-zinc-100">
            {artifact.name}
          </span>
          {directory && (
            <span className="block truncate font-mono text-[10px] leading-4 text-neutral-500 dark:text-zinc-400">
              {directory}
            </span>
          )}
        </span>
        <ArrowTopRightOnSquareIcon
          className="h-3.5 w-3.5 shrink-0 text-neutral-400 opacity-60 transition-opacity group-hover:opacity-100 dark:text-zinc-500"
          aria-hidden="true"
        />
      </button>
      {children}
    </li>
  );
};

interface ArtifactsViewProps {
  artifacts: ChatArtifact[];
  onOpen: OpenArtifact;
}

/** Everything the agent produced in this conversation: media first, then written files. */
export const ArtifactsView: React.FC<ArtifactsViewProps> = ({ artifacts, onOpen }) => {
  const { t } = useI18n();
  const serveUrl = useServeUrl();
  const [viewing, setViewing] = useState<string | null>(null);
  const images = artifacts.filter((artifact) => artifact.kind === 'image');
  const players = artifacts.filter(
    (artifact) => artifact.kind === 'video' || artifact.kind === 'audio'
  );
  const files = artifacts.filter((artifact) => artifact.kind === 'file');
  const imageUrls = images.map((artifact) => serveUrl(artifact));

  if (artifacts.length === 0) {
    return (
      <p className="px-5 py-6 font-sans text-xs text-neutral-500 dark:text-zinc-400">
        {t('artifacts.empty')}
      </p>
    );
  }

  const heading = (label: string, count: number): React.ReactNode => (
    <h3 className="flex items-center gap-1.5 px-2.5 pb-1.5 font-sans text-xs font-semibold text-neutral-600 dark:text-zinc-400">
      {label}
      <span className="font-mono text-[11px] font-normal tabular-nums text-neutral-400 dark:text-zinc-500">
        {count}
      </span>
    </h3>
  );

  return (
    <div className="flex flex-col gap-5 px-2 py-3 font-sans">
      {images.length > 0 && (
        <section>
          {heading(t('artifacts.images'), images.length)}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(96px,1fr))] gap-1.5 px-2">
            {images.map((artifact, index) => (
              <Thumbnail
                key={artifact.path}
                artifact={artifact}
                src={imageUrls[index]}
                onOpen={() => setViewing(imageUrls[index])}
              />
            ))}
          </div>
        </section>
      )}
      {players.length > 0 && (
        <section>
          {heading(t('artifacts.media'), players.length)}
          <ul className="flex flex-col gap-2">
            {players.map((artifact) => (
              <ArtifactRow key={artifact.path} artifact={artifact} onOpen={onOpen}>
                {artifact.kind === 'video' ? (
                  <div className="mx-2 mt-1">
                    <VideoPlayer
                      src={serveUrl(artifact)}
                      title={artifact.name}
                      variant="card"
                      compact
                    />
                  </div>
                ) : (
                  <audio
                    src={serveUrl(artifact)}
                    controls
                    preload="metadata"
                    className="mx-2 mt-1 w-[calc(100%-1rem)]"
                  />
                )}
              </ArtifactRow>
            ))}
          </ul>
        </section>
      )}
      {files.length > 0 && (
        <section>
          {heading(t('artifacts.files'), files.length)}
          <ul className="flex flex-col">
            {files.map((artifact) => (
              <ArtifactRow key={artifact.path} artifact={artifact} onOpen={onOpen} />
            ))}
          </ul>
        </section>
      )}
      <ImageViewer
        src={viewing}
        images={imageUrls}
        onNavigate={setViewing}
        onClose={() => setViewing(null)}
      />
    </div>
  );
};

/** A row of the newest image thumbnails, or the newest file names, for the overview. */
export const ArtifactsPreview: React.FC<{
  artifacts: ChatArtifact[];
  onSelect?: (artifact: ChatArtifact) => void;
}> = ({ artifacts, onSelect }) => {
  const serveUrl = useServeUrl();
  const images = artifacts.filter((artifact) => artifact.kind === 'image').slice(0, 4);
  if (images.length > 0) {
    return (
      <div className="mt-1.5 grid grid-cols-4 gap-1.5">
        {images.map((artifact) =>
          onSelect ? (
            <button
              key={artifact.path}
              type="button"
              onClick={() => onSelect(artifact)}
              title={artifact.name}
              className="group relative h-12 overflow-hidden border border-neutral-200 bg-neutral-100 text-left transition-colors hover:border-neutral-400 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:border-zinc-700 dark:bg-zinc-800 dark:hover:border-zinc-500"
            >
              <img
                src={serveUrl(artifact)}
                alt={artifact.name}
                loading="lazy"
                className="h-full w-full object-cover"
              />
            </button>
          ) : (
            <img
              key={artifact.path}
              src={serveUrl(artifact)}
              alt={artifact.name}
              loading="lazy"
              className="h-12 w-full border border-neutral-200 object-cover dark:border-zinc-700"
            />
          )
        )}
      </div>
    );
  }
  return (
    <ul className="mt-1 space-y-0.5">
      {artifacts.slice(0, 3).map((artifact) => (
        <li key={artifact.path}>
          {onSelect ? (
            <button
              type="button"
              onClick={() => onSelect(artifact)}
              title={artifact.name}
              className="block w-full truncate px-1 py-0.5 text-left font-sans text-xs text-neutral-600 transition-colors hover:bg-neutral-100 hover:text-neutral-900 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              {artifact.name}
            </button>
          ) : (
            <div className="truncate font-sans text-xs text-neutral-500 dark:text-zinc-400">
              {artifact.name}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
};
