import React from 'react';
import { desktopWindow, isDesktop as isDesktopShell } from '../../lib/desktop';
import { useI18n } from '../../i18n';
import { detectDesktopPlatform } from '../../lib/titleBarPlatform';
import { PanelResizeHandle } from '../PanelResizeHandle';
import { LEFT_SIDEBAR_WIDTH_PX, MIN_LEFT_SIDEBAR_WIDTH_PX } from '../../lib/layout';
import { SidebarToggleIcon } from '../SidebarToggleIcon';
import { isWeb } from '../../lib/runtime';
import { HostStatus } from './HostStatus';
import { AccountFooter } from './AccountFooter';

interface SidebarProps {
  chatsContent: React.ReactNode;
  /** Right side of the logo row, e.g. search and new chat. */
  headerActions?: React.ReactNode;
  width: number;
  maxWidth: number;
  isDesktop: boolean;
  onWidthChange: (width: number) => void;
  isOpen?: boolean;
  onOpenSettings: () => void;
  onClose?: () => void;
  titlebarControls?: React.ReactNode;
  showSettingsButton?: boolean;
}

export function Sidebar({
  chatsContent,
  headerActions,
  width,
  maxWidth,
  isDesktop,
  onWidthChange,
  isOpen = false,
  onOpenSettings,
  onClose,
  titlebarControls,
  showSettingsButton = true,
}: SidebarProps): React.ReactElement {
  const { t } = useI18n();
  const panelRef = React.useRef<HTMLElement>(null);
  const desktopPlatform = React.useMemo(
    () => detectDesktopPlatform(navigator.userAgent, navigator.platform),
    []
  );
  const canDragWindowFromSidebar =
    isDesktopShell() && (desktopPlatform === 'windows' || desktopPlatform === 'macos');

  function handleSidebarHeaderMouseDown(event: React.MouseEvent<HTMLElement>): void {
    if (!canDragWindowFromSidebar) return;
    const target = event.target as HTMLElement;
    const interactiveSelector = 'button, a, input, textarea, select, [role="button"]';
    if (target.closest(interactiveSelector)) return;
    desktopWindow.startDragging().catch(() => {});
  }

  return (
    <>
      {/* Mobile Backdrop */}
      {isDesktop && isOpen && (
        <div
          className="fixed inset-0 bg-brutal-black/50 z-40 lg:hidden backdrop-blur-sm"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        ref={panelRef}
        aria-hidden={!isOpen}
        style={{
          width: isDesktop ? width : '100%',
          marginLeft: isDesktop && !isOpen ? -width : 0,
          // Anchor the mobile drawer to the viewport so translating it out leaves nothing visible.
          left: isDesktop ? undefined : 0,
          visibility: isOpen ? 'visible' : 'hidden',
        }}
        // Desktop margin/width changes must settle at once to avoid reflowing the transcript every frame.
        className={`
        mobile-home fixed lg:relative z-50 h-full shrink-0
        flex flex-col bg-neutral-50 dark:bg-zinc-900
        transform-gpu transition-transform duration-[160ms] ease-out lg:transition-none motion-reduce:transition-none
        ${isOpen ? 'translate-x-0 lg:ml-0' : '-translate-x-full lg:translate-x-0'}
      `}
      >
        <div
          className="h-12 flex items-center justify-start px-4 border-b-3 border-brutal-black bg-white dark:bg-zinc-800 sticky top-0 z-10 shrink-0"
          onMouseDown={handleSidebarHeaderMouseDown}
          data-window-drag={canDragWindowFromSidebar ? '' : undefined}
        >
          {titlebarControls}

          {!isDesktop && <h1 className="flex-1 text-xl font-bold tracking-tight">SUZENT</h1>}
          {/* Toggle Button (Close) */}
          {isDesktop && (
            <button
              onClick={onClose}
              className="h-10 w-10 flex items-center justify-center rounded-md hover:bg-neutral-200 dark:hover:bg-zinc-700 transition-colors text-brutal-black dark:text-white"
              aria-label={t('sidebar.close')}
              title={t('sidebar.close')}
            >
              <SidebarToggleIcon side="left" open />
            </button>
          )}

          {headerActions}
        </div>

        <div className="relative flex-1 flex flex-col min-h-0 border-r-3 border-brutal-black">
          {isDesktop && isOpen && (
            <PanelResizeHandle
              panelRef={panelRef}
              side="left"
              width={width}
              minWidth={MIN_LEFT_SIDEBAR_WIDTH_PX}
              maxWidth={maxWidth}
              defaultWidth={LEFT_SIDEBAR_WIDTH_PX}
              onWidthChange={onWidthChange}
              onCollapse={onClose}
            />
          )}
          <div className="h-full min-h-0 flex flex-col">{chatsContent}</div>

          {showSettingsButton ? (
            <AccountFooter onOpenSettings={onOpenSettings} />
          ) : (
            isWeb() && <HostStatus />
          )}
        </div>
      </aside>
    </>
  );
}
