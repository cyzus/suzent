import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowLeftIcon,
  ArrowPathIcon,
  ArrowRightIcon,
  GlobeAltIcon,
  LockClosedIcon,
  PlusIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import type { BrowserActionEvent } from '../../lib/browserPreview';
import { invoke, listen } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { BrowserActionStatusBar } from './BrowserActionStatusBar';

interface AgentBrowserPaneProps {
  visible: boolean;
  action?: BrowserActionEvent | null;
  acting?: boolean;
  connected?: boolean;
  statusLabel?: string;
  onHasTabChange?: (hasTab: boolean) => void;
}

export interface AgentTab {
  id: string;
  title: string;
  url: string;
  loading: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
}

export interface AgentBrowserState {
  tabs: AgentTab[];
  selected: string | null;
}

/** The address bar shows nothing for a blank tab, ready to type into. */
export function displayUrl(url: string | undefined): string {
  return !url || url === 'about:blank' ? '' : url;
}

const command = (action: string, args: { id?: string; url?: string } = {}): void => {
  void invoke('agent_browser_command', { action, ...args }).catch(() => undefined);
};

const NAV_ICON_BUTTON =
  'flex h-7 w-7 shrink-0 items-center justify-center text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-zinc-900 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-neutral-500 focus:outline-hidden dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100 dark:disabled:hover:text-zinc-400';

/**
 * Tabs, an address bar and the place of the agent's real browser page, which
 * the desktop app draws over this element. The page is live: the user can
 * scroll, click and type in it while the agent works, and the agent acts on
 * whichever tab the user picks here.
 */
export function AgentBrowserPane({
  visible,
  action = null,
  acting = false,
  connected = false,
  statusLabel,
  onHasTabChange,
}: AgentBrowserPaneProps): React.ReactElement {
  const { t } = useI18n();
  const containerRef = useRef<HTMLDivElement>(null);
  const [browser, setBrowser] = useState<AgentBrowserState>({ tabs: [], selected: null });
  const [address, setAddress] = useState('');
  const editing = useRef(false);

  const current = browser.tabs.find((tab) => tab.id === browser.selected);
  const hasTab = Boolean(current);
  const isSecure = Boolean(current?.url?.startsWith('https://'));

  useEffect(() => {
    onHasTabChange?.(hasTab);
  }, [hasTab, onHasTabChange]);

  useEffect(() => () => onHasTabChange?.(false), [onHasTabChange]);

  useEffect(() => {
    let unlisten: (() => void) | undefined;
    let disposed = false;
    void invoke<AgentBrowserState>('agent_browser_state')
      .then((state) => {
        if (!disposed) setBrowser(state);
      })
      .catch(() => undefined);
    void listen<AgentBrowserState>('agent-browser:state', setBrowser).then((stop) => {
      if (disposed) stop();
      else unlisten = stop;
    });
    return () => {
      disposed = true;
      unlisten?.();
    };
  }, []);

  // Typing is never overwritten; a new page or another tab replaces it.
  useEffect(() => {
    if (!editing.current) setAddress(displayUrl(current?.url));
  }, [current?.url, current?.id]);

  useEffect(() => {
    const container = containerRef.current;
    if (!visible || !container) return;
    let lastBounds = '';
    const sync = (): void => {
      const rect = container.getBoundingClientRect();
      // A panel hidden by CSS (e.g. Settings open) has no size: take the page
      // away rather than shrink it to nothing.
      if (rect.width < 2 || rect.height < 2) {
        if (lastBounds !== 'hidden') void invoke('agent_browser_hide').catch(() => undefined);
        lastBounds = 'hidden';
        return;
      }
      const bounds = {
        x: Math.round(rect.left),
        y: Math.round(rect.top),
        width: Math.max(1, Math.round(rect.width)),
        height: Math.max(1, Math.round(rect.height)),
      };
      const key = `${bounds.x},${bounds.y},${bounds.width},${bounds.height}`;
      if (key === lastBounds) return;
      lastBounds = key;
      void invoke('agent_browser_show', { bounds }).catch(() => undefined);
    };
    // The agent may open its first page while the panel is open.
    const poll = window.setInterval(() => {
      if (lastBounds !== 'hidden') lastBounds = '';
      sync();
    }, 2000);
    // Layout moves the panel without resizing it (sidebar slides), which a
    // ResizeObserver alone would miss.
    const observer = new ResizeObserver(sync);
    observer.observe(container);
    let frame = requestAnimationFrame(function tick() {
      sync();
      frame = requestAnimationFrame(tick);
    });
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.clearInterval(poll);
      void invoke('agent_browser_hide').catch(() => undefined);
    };
  }, [visible]);

  const submit = (event: React.KeyboardEvent<HTMLInputElement>): void => {
    if (isImeComposing(event)) return;
    if (event.key === 'Escape') {
      setAddress(displayUrl(current?.url));
      event.currentTarget.blur();
      return;
    }
    if (event.key !== 'Enter' || !address.trim()) return;
    command('navigate', { id: current?.id, url: address });
    editing.current = false;
    event.currentTarget.blur();
  };

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-white dark:bg-zinc-900">
      {/* Unified Browser Chrome: Tab Strip + Omnibox */}
      <div className="shrink-0 bg-white dark:bg-zinc-900">
        {/* Tab Strip */}
        <div className="flex h-9 min-w-0 items-stretch justify-between border-b border-neutral-200 bg-neutral-100/80 dark:border-zinc-800 dark:bg-zinc-950">
          <div
            role="tablist"
            className="flex min-w-0 flex-1 items-stretch overflow-x-auto scrollbar-none"
          >
            {browser.tabs.map((tab) => {
              const selected = tab.id === browser.selected;
              const label = tab.title || displayUrl(tab.url) || t('browser.newTab');
              return (
                <div
                  key={tab.id}
                  className={`group relative flex min-w-[96px] max-w-[184px] shrink-0 items-center border-r border-neutral-200 transition-colors dark:border-zinc-800 ${
                    selected
                      ? 'bg-white font-medium text-zinc-900 dark:bg-zinc-900 dark:text-zinc-100'
                      : 'bg-transparent text-neutral-500 hover:bg-neutral-200/60 hover:text-zinc-800 dark:text-zinc-400 dark:hover:bg-zinc-900/70 dark:hover:text-zinc-200'
                  }`}
                >
                  {selected && (
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-x-0 top-0 h-[2px] bg-zinc-900 dark:bg-zinc-100"
                    />
                  )}
                  <button
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    title={label}
                    className="flex min-w-0 flex-1 items-center gap-1.5 py-1.5 pl-2.5 pr-1 text-left text-[11.5px] focus:outline-hidden"
                    onClick={() => command('select', { id: tab.id })}
                  >
                    {tab.loading ? (
                      <ArrowPathIcon
                        className="h-3 w-3 shrink-0 animate-spin text-neutral-400 dark:text-zinc-500"
                        aria-hidden="true"
                      />
                    ) : selected && acting ? (
                      <span
                        aria-hidden="true"
                        className="h-1.5 w-1.5 shrink-0 bg-zinc-900 motion-safe:animate-pulse dark:bg-zinc-100"
                      />
                    ) : (
                      <GlobeAltIcon
                        className={`h-3 w-3 shrink-0 ${
                          selected
                            ? 'text-neutral-500 dark:text-zinc-400'
                            : 'text-neutral-400 dark:text-zinc-600'
                        }`}
                        aria-hidden="true"
                      />
                    )}
                    <span className="truncate">{label}</span>
                  </button>
                  <button
                    type="button"
                    aria-label={t('browser.closeTab')}
                    title={t('browser.closeTab')}
                    className={`mr-1 flex h-5 w-5 shrink-0 items-center justify-center text-neutral-400 transition-opacity hover:bg-neutral-200/80 hover:text-zinc-800 focus:opacity-100 focus:outline-hidden dark:text-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-zinc-100 ${
                      selected ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                    }`}
                    onClick={() => command('close', { id: tab.id })}
                  >
                    <XMarkIcon className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>
              );
            })}
            <button
              type="button"
              aria-label={t('browser.newTab')}
              title={t('browser.newTab')}
              className="flex h-full w-9 shrink-0 items-center justify-center text-neutral-500 transition-colors hover:bg-neutral-200/60 hover:text-zinc-900 focus:outline-hidden dark:text-zinc-400 dark:hover:bg-zinc-900 dark:hover:text-zinc-100"
              onClick={() => command('new')}
            >
              <PlusIcon className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          {statusLabel && (
            <div className="hidden shrink-0 items-center gap-1.5 border-l border-neutral-200/80 px-2.5 text-[10.5px] text-neutral-500 sm:flex dark:border-zinc-800 dark:text-zinc-400">
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 shrink-0 ${
                  connected
                    ? 'bg-emerald-600/80 dark:bg-emerald-400/80'
                    : 'bg-neutral-300 dark:bg-zinc-600'
                }`}
              />
              <span className="truncate max-w-[110px]">{statusLabel}</span>
            </div>
          )}
        </div>

        {/* Navigation + Omnibox */}
        <div className="flex h-10 items-center gap-1 border-b border-neutral-200 bg-white px-2 dark:border-zinc-800 dark:bg-zinc-900">
          <button
            type="button"
            aria-label={t('browser.back')}
            title={t('browser.back')}
            className={NAV_ICON_BUTTON}
            disabled={!current?.canGoBack}
            onClick={() => command('back')}
          >
            <ArrowLeftIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={t('browser.forward')}
            title={t('browser.forward')}
            className={NAV_ICON_BUTTON}
            disabled={!current?.canGoForward}
            onClick={() => command('forward')}
          >
            <ArrowRightIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={t(current?.loading ? 'browser.stop' : 'browser.reload')}
            title={t(current?.loading ? 'browser.stop' : 'browser.reload')}
            className={NAV_ICON_BUTTON}
            disabled={!current}
            onClick={() => command(current?.loading ? 'stop' : 'reload')}
          >
            {current?.loading ? (
              <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ArrowPathIcon className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </button>

          <div className="ml-1 flex h-7 min-w-0 flex-1 items-center gap-1.5 border border-neutral-200 bg-neutral-50/80 px-2 transition-colors focus-within:border-neutral-400 focus-within:bg-white dark:border-zinc-700 dark:bg-zinc-950/70 dark:focus-within:border-zinc-500 dark:focus-within:bg-zinc-900">
            {current?.loading ? (
              <ArrowPathIcon
                className="h-3 w-3 shrink-0 animate-spin text-neutral-400 dark:text-zinc-500"
                aria-hidden="true"
              />
            ) : isSecure ? (
              <LockClosedIcon
                className="h-3 w-3 shrink-0 text-neutral-400 dark:text-zinc-500"
                aria-hidden="true"
              />
            ) : (
              <GlobeAltIcon
                className="h-3 w-3 shrink-0 text-neutral-400 dark:text-zinc-500"
                aria-hidden="true"
              />
            )}
            <input
              type="text"
              aria-label={t('browser.address')}
              placeholder={t('browser.addressPlaceholder')}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              className="min-w-0 flex-1 bg-transparent font-mono text-[11.5px] text-zinc-900 placeholder:font-sans placeholder:text-neutral-400 focus:outline-hidden dark:text-zinc-100 dark:placeholder:text-zinc-500"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              onFocus={(event) => {
                editing.current = true;
                event.currentTarget.select();
              }}
              onBlur={() => {
                editing.current = false;
              }}
              onKeyDown={submit}
            />
          </div>
        </div>
      </div>

      {/* Live WebContents Viewport */}
      <div
        ref={containerRef}
        className="relative flex min-h-0 min-w-0 flex-1 items-center justify-center bg-neutral-50/40 dark:bg-zinc-950/40"
      >
        {!current && (
          <div className="mx-auto flex max-w-[260px] flex-col items-center px-6 text-center">
            <p className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
              {t('browser.builtIn')}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-neutral-400 dark:text-zinc-500">
              {t('browser.desktopEmpty')}
            </p>
            <div className="mt-3.5">
              <BrutalButton
                size="xs"
                surface="flat"
                variant="primary"
                onClick={() => command('new')}
              >
                <PlusIcon className="h-3.5 w-3.5" aria-hidden="true" />
                {t('browser.newTab')}
              </BrutalButton>
            </div>
          </div>
        )}
      </div>

      {/* Bottom Telemetry Status Strip */}
      <BrowserActionStatusBar
        action={action}
        acting={acting}
        idleLabel={t('browser.agentReady')}
        hint={t('browser.followsTab')}
      />
    </div>
  );
}
