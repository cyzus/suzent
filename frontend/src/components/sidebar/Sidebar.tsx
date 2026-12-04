import React from 'react';
import { AccountFooter, ComputerSwitcher, machineListVariant } from '../machines';
import { desktopWindow, isDesktop as isDesktopShell } from '../../lib/desktop';
import { useI18n } from '../../i18n';
import { detectDesktopPlatform } from '../../lib/titleBarPlatform';
import { PanelResizeHandle } from '../PanelResizeHandle';
import { LEFT_SIDEBAR_WIDTH_PX, MIN_LEFT_SIDEBAR_WIDTH_PX } from '../../lib/layout';
import { SidebarToggleIcon } from '../SidebarToggleIcon';
import { isWeb } from '../../lib/runtime';
import { HostStatus } from './HostStatus';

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

          {machineListVariant() === 'footer' && <ComputerSwitcher placement="footer" />}
          {showSettingsButton && machineListVariant().startsWith('avatar') && (
            <AccountFooter
              layout={machineListVariant() === 'avatarMenu' ? 'menu' : 'split'}
              onOpenSettings={onOpenSettings}
            />
          )}
          {/* User / Global Settings - Bottom Stick */}
          {showSettingsButton && !machineListVariant().startsWith('avatar') && (
            <button
              onClick={onOpenSettings}
              className="w-full flex items-center h-[52px] px-4 bg-white dark:bg-zinc-800 border-t border-neutral-200 dark:border-zinc-700 hover:bg-neutral-50 dark:hover:bg-zinc-700/80 transition-colors group shrink-0 relative z-20"
            >
              <svg
                xmlns="http://www.w3.org/2000/svg"
                className="h-[18px] w-[18px] shrink-0 text-neutral-500 dark:text-neutral-400 group-hover:text-brutal-black dark:group-hover:text-white transition-colors"
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path
                  fillRule="evenodd"
                  d="M11.49 3.17c-.38-1.56-2.6-1.56-2.98 0a1.532 1.532 0 01-2.286.948c-1.372-.836-2.942.734-2.106 2.106.54.886.061 2.042-.947 2.287-1.561.379-1.561 2.6 0 2.978a1.532 1.532 0 01.947 2.287c-.836 1.372.734 2.942 2.106 2.106a1.532 1.532 0 012.287.947c.379 1.561 2.6 1.561 2.978 0a1.533 1.533 0 012.287-.947c1.372.836 2.942-.734 2.106-2.106a1.533 1.533 0 01.947-2.287c1.561-.379 1.561-2.6 0-2.978a1.532 1.532 0 01-.947-2.287c.836-1.372-.734-2.942-2.106-2.106a1.532 1.532 0 01-2.287-.947zM10 13a3 3 0 100-6 3 3 0 000 6z"
                  clipRule="evenodd"
                />
              </svg>
              <span className="font-medium text-xs truncate text-neutral-600 dark:text-neutral-300 group-hover:text-brutal-black dark:group-hover:text-white transition-colors ml-2.5">
                {t('sidebar.settings')}
              </span>
              <svg
                xmlns="http://www.w3.org/2000/svg"
                className="h-4 w-4 ml-auto opacity-0 group-hover:opacity-100 text-neutral-400 group-hover:text-brutal-black dark:group-hover:text-white transition-all shrink-0"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={3}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
              </svg>
            </button>
          )}
          {isWeb() && <HostStatus />}
        </div>
      </aside>
    </>
  );
}
