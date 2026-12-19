import React from 'react';
import { useI18n } from '../i18n';
import { desktopWindow, hasNativeWindowsControls, isDesktop } from '../lib/desktop';
import { detectDesktopPlatform } from '../lib/titleBarPlatform';

// The native traffic lights float over the left side of the header.
export function MacTrafficLightsSpacer(): React.ReactElement {
  return <div className="pointer-events-none mr-3 h-10 w-[54px] shrink-0" aria-hidden="true" />;
}

interface WindowControlsProps {
  className?: string;
}

export function WindowControls({ className = '' }: WindowControlsProps): React.ReactElement {
  const { t } = useI18n();
  const [isMaximized, setIsMaximized] = React.useState(false);

  React.useEffect(() => {
    let active = true;
    function syncMaximized(): void {
      desktopWindow
        .isMaximized()
        .then((maximized) => {
          if (active) setIsMaximized(maximized);
        })
        .catch(() => undefined);
    }
    syncMaximized();
    window.addEventListener('resize', syncMaximized);
    return () => {
      active = false;
      window.removeEventListener('resize', syncMaximized);
    };
  }, []);

  async function handleMaximize(): Promise<void> {
    setIsMaximized(await desktopWindow.toggleMaximize());
  }

  const baseButton =
    'flex h-full w-[46px] items-center justify-center motion-safe:transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-current';
  const standardButton = `${baseButton} hover:bg-black/6 active:bg-black/10 dark:hover:bg-white/8 dark:active:bg-white/12`;
  const closeButton = `${baseButton} hover:bg-[#c42b1c] hover:text-white active:bg-[#b22719] active:text-white`;

  return (
    <div
      className={`flex shrink-0 overflow-hidden text-[#18181b] dark:text-white ${className}`}
      data-no-drag
    >
      <button
        type="button"
        onClick={() => desktopWindow.minimize()}
        className={standardButton}
        title={t('titlebar.minimize')}
      >
        <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
          <line x1="0" y1="5.5" x2="10" y2="5.5" stroke="currentColor" strokeWidth="1" />
        </svg>
      </button>
      <button
        type="button"
        onClick={handleMaximize}
        className={standardButton}
        title={isMaximized ? t('titlebar.restore') : t('titlebar.maximize')}
      >
        {isMaximized ? (
          <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
            <rect x="0.5" y="2.5" width="7" height="7" stroke="currentColor" strokeWidth="1" />
            <path d="M2.5 2.5V0.5H9.5V7.5H7.5" stroke="currentColor" strokeWidth="1" />
          </svg>
        ) : (
          <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
            <rect x="0.5" y="0.5" width="9" height="9" stroke="currentColor" strokeWidth="1" />
          </svg>
        )}
      </button>
      <button
        type="button"
        onClick={() => desktopWindow.close()}
        className={closeButton}
        title={t('titlebar.close')}
      >
        <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
          <path d="M0.5 0.5L9.5 9.5M9.5 0.5L0.5 9.5" stroke="currentColor" strokeWidth="1.1" />
        </svg>
      </button>
    </div>
  );
}

interface TitleBarProps {
  startup?: boolean;
  title?: string;
}

export function TitleBar({ startup = false, title }: TitleBarProps): React.ReactElement | null {
  const { t } = useI18n();
  if (!isDesktop()) return null;

  const platform = detectDesktopPlatform(navigator.userAgent, navigator.platform);
  const customHeader = platform === 'windows' || platform === 'macos';
  if (!startup && customHeader) return null;

  const nativeWindowsControls = hasNativeWindowsControls();
  const label = title ?? (startup && customHeader ? '' : t('app.title'));

  return (
    <header
      className={`${customHeader ? 'h-12' : 'h-8'} ${
        startup ? 'shrink-0' : 'fixed inset-x-0 top-0 z-9999'
      } flex select-none border-b border-neutral-200 dark:border-zinc-700 bg-brutal-white dark:bg-zinc-800`}
    >
      <div
        className={`flex min-w-0 flex-1 items-center px-4 ${
          nativeWindowsControls ? 'windows-titlebar-inset' : ''
        }`}
        data-tauri-drag-region
      >
        {platform === 'macos' && <MacTrafficLightsSpacer />}
        {label && (
          <span className="pointer-events-none truncate font-brutal text-sm uppercase leading-none tracking-tight text-brutal-black dark:text-white">
            {label}
          </span>
        )}
      </div>
      {platform !== 'macos' && !nativeWindowsControls && <WindowControls />}
    </header>
  );
}
