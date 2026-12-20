import React, { useEffect, useState } from 'react';
import { invoke, listen } from '../lib/desktop';
import { useI18n } from '../i18n';
import { isWeb } from '../lib/runtime';
import { BrutalDialog } from './BrutalDialog';

type CloseChoice = 'tray' | 'quit';

/**
 * Asks what closing the window should do. The desktop shell sends
 * `close-prompt` only while the close preference is "ask"; dismissing the
 * dialog keeps the window open.
 */
export function ClosePrompt(): React.ReactElement | null {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [remember, setRemember] = useState(true);

  useEffect(() => {
    if (isWeb()) return;
    let unlisten: (() => void) | undefined;
    let cancelled = false;
    void listen<number>('close-prompt', (seq) => {
      void invoke('ack_close_prompt', { seq });
      setRemember(true);
      setOpen(true);
    }).then((stop) => {
      if (cancelled) stop();
      else unlisten = stop;
    });
    return () => {
      cancelled = true;
      unlisten?.();
    };
  }, []);

  if (isWeb()) return null;

  const resolve = (choice: CloseChoice) => async () => {
    await invoke('resolve_close', { choice, remember });
  };

  return (
    <BrutalDialog
      open={open}
      title={t('closePrompt.title')}
      message={
        <>
          <p>{t('closePrompt.message')}</p>
          <label className="mt-4 flex cursor-pointer items-start gap-3">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="mt-0.5 h-4 w-4 border border-neutral-300 accent-zinc-900 dark:border-zinc-600 dark:accent-zinc-100"
            />
            <span>
              <span className="block text-xs font-medium text-zinc-900 dark:text-zinc-100">
                {t('closePrompt.remember')}
              </span>
              <span className="mt-1 block text-sm text-neutral-600 dark:text-neutral-400">
                {t('closePrompt.rememberHint')}
              </span>
            </span>
          </label>
        </>
      }
      actions={[
        { label: t('closePrompt.quit'), onClick: resolve('quit') },
        { label: t('closePrompt.tray'), tone: 'primary', onClick: resolve('tray') },
      ]}
      onClose={() => setOpen(false)}
    />
  );
}
