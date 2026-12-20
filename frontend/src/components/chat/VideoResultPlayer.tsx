import React from 'react';
import { VideoPlayer } from '../VideoPlayer';
import { getApiBase, shownComputer } from '../../lib/api';
import { useChatStore } from '../../hooks/useChatStore';
import { useI18n } from '../../i18n';

export function VideoResultPlayer({
  src,
  path,
}: {
  src: string;
  path: string;
}): React.ReactElement {
  const { t } = useI18n();
  const { currentChatId } = useChatStore();
  const name = path.split(/[\\/]/).filter(Boolean).pop() || path;

  const onReveal =
    currentChatId && !shownComputer()
      ? async (): Promise<void> => {
          const response = await fetch(`${getApiBase()}/system/open_explorer`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path, chat_id: currentChatId }),
          });
          if (!response.ok) throw new Error('Reveal failed');
        }
      : undefined;

  return (
    <VideoPlayer
      src={src}
      title={name || t('videoPlayer.title')}
      caption={name}
      variant="card"
      onReveal={onReveal}
      className="my-2"
    />
  );
}
