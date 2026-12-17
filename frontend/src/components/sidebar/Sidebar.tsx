import React from 'react';
import { desktopWindow, isDesktop as isDesktopShell } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { useTitleBarShade } from '../../lib/titleBarShade';
import { useI18n } from '../../i18n';
import { detectDesktopPlatform } from '../../lib/titleBarPlatform';
import { PanelResizeHandle } from '../PanelResizeHandle';
import {
  LEFT_SIDEBAR_WIDTH_PX,
  MIN_LEFT_SIDEBAR_WIDTH_PX,
  type SidebarLayoutMode,
} from '../../lib/layout';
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
  mode: SidebarLayoutMode;
  topOffset?: boolean;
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
  mode,
  topOffset = false,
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

  const isDocked = mode === 'docked';
  const isDrawer = mode === 'drawer';
  const isMobileHome = mode === 'mobile-home';

  useTitleBarShade(isDrawer && isOpen && !topOffset, 0.25, 0.45);

  React.useEffect(() => {
    if (!isDrawer || !isOpen || !onClose) return;
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape' || event.defaultPrevented || isImeComposing(event)) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (document.querySelector('[role="menu"], [role="dialog"]')) return;
      event.preventDefault();
      onClose();
    };
    document.addEventListener('keydown', onKeyDown, true);
    return () => document.removeEventListener('keydown', onKeyDown, true);
  }, [isDrawer, isOpen, onClose]);

  function handleSidebarHeaderMouseDown(event: React.MouseEvent<HTMLElement>): void {
    if (!canDragWindowFromSidebar) return;
    const target = event.target as HTMLElement;
    const interactiveSelector = 'button, a, input, textarea, select, [role="button"]';
    if (target.closest(interactiveSelector)) return;
    desktopWindow.startDragging().catch(() => {});
  }

  return (
    <>
      {/* Overlay drawer backdrop on narrow desktop and tablet viewports */}
      {isDrawer && isOpen && (
        <div
          data-testid="sidebar-drawer-backdrop"
          className={`fixed inset-x-0 bottom-0 ${topOffset ? 'top-8' : 'top-0'} z-40 bg-brutal-black/25 dark:bg-black/45`}
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        ref={panelRef}
        data-sidebar-mode={mode}
        aria-hidden={!isOpen}
        style={{
          width: isMobileHome ? '100%' : width,
          marginLeft: isDocked && !isOpen ? -width : 0,
          left: isDocked ? undefined : 0,
          visibility: isOpen ? 'visible' : 'hidden',
        }}
        // Desktop margin/width changes must settle at once to avoid reflowing the transcript every frame.
        className={`
        ${isMobileHome ? 'mobile-home fixed inset-0 h-full' : isDrawer ? `fixed left-0 bottom-0 ${topOffset ? 'top-8' : 'top-0'}` : 'relative h-full'}
        z-50 shrink-0 flex flex-col bg-neutral-50 dark:bg-zinc-900
        ${isDocked ? 'transition-none' : 'transform-gpu transition-transform duration-160 ease-out motion-reduce:transition-none'}
        ${isDocked ? '' : isOpen ? 'translate-x-0' : '-translate-x-full pointer-events-none'}
      `}
      >
        <div
          className={`h-12 flex items-center justify-start px-4 border-b-3 border-brutal-black bg-white dark:bg-zinc-800 sticky top-0 z-10 shrink-0 ${
            isDrawer ? 'border-r-3' : ''
          }`}
          onMouseDown={handleSidebarHeaderMouseDown}
          data-window-drag={canDragWindowFromSidebar ? '' : undefined}
        >
          {titlebarControls}

          {isMobileHome ? (
            <h1 className="flex-1 font-brutal text-lg font-bold tracking-tight uppercase text-brutal-black dark:text-white">
              SUZENT
            </h1>
          ) : (
            <button
              type="button"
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

        <div
          className={`relative flex-1 flex flex-col min-h-0 ${
            isMobileHome ? '' : 'border-r-3 border-brutal-black'
          }`}
        >
          {isDocked && isOpen && (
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
