import React, { useState, useEffect } from 'react';
import {
  ArrowLeftIcon,
  ClockIcon,
  GlobeAltIcon,
  MagnifyingGlassIcon,
  DocumentTextIcon,
} from '@heroicons/react/24/outline';
import { BrowserView } from './BrowserView';
import { WebSearchSidebarView } from './WebSearchSidebarView';
import { WebPageReaderView } from './WebPageReaderView';
import type { WebHistoryLog } from '../../hooks/useWebHistory';
import { DisclosureChevron } from '../DisclosureChevron';
import { useI18n } from '../../i18n';

interface WebActivitiesViewProps {
  visible?: boolean;
  history: WebHistoryLog[];
  isBrowserStreamActive: boolean;
  onBrowserStreamActive: (isActive: boolean) => void;
  // Allows parent to force an activity context
  forcedContextId?: string | null;
  onClearForcedContext?: () => void;
}

export const WebActivitiesView: React.FC<WebActivitiesViewProps> = ({
  visible = true,
  history,
  isBrowserStreamActive,
  onBrowserStreamActive,
  forcedContextId,
  onClearForcedContext,
}) => {
  const { t } = useI18n();
  const [activeViewId, setActiveViewId] = useState<string>('browser_active');
  const [isTimelineOpen, setIsTimelineOpen] = useState(false);

  // Auto-switch back to browser if it becomes active
  useEffect(() => {
    if (isBrowserStreamActive) {
      setActiveViewId('browser_active');
      setIsTimelineOpen(false);
    }
  }, [isBrowserStreamActive]);

  // Handle external forced navigation
  useEffect(() => {
    if (forcedContextId) {
      setActiveViewId(forcedContextId);
      setIsTimelineOpen(false);
      onClearForcedContext?.();
    }
  }, [forcedContextId, onClearForcedContext]);

  // Ensure active view is valid after history updates (e.g., switching chats)
  useEffect(() => {
    if (activeViewId !== 'browser_active' && !history.find((h) => h.id === activeViewId)) {
      setActiveViewId('browser_active');
    }
  }, [history, activeViewId]);

  const [lastHistoryCount, setLastHistoryCount] = useState(history.length);
  useEffect(() => {
    if (history.length > lastHistoryCount) {
      if (!isBrowserStreamActive) {
        setActiveViewId(history[history.length - 1].id);
        setIsTimelineOpen(false);
      }
    }
    setLastHistoryCount(history.length);
  }, [history, isBrowserStreamActive, lastHistoryCount]);

  const activeLog =
    activeViewId === 'browser_active'
      ? undefined
      : history.find((h) => h.id === activeViewId);

  const renderContent = () => {
    if (!activeLog) return null;

    if (activeLog.type === 'search') {
      return <WebSearchSidebarView output={activeLog.output} />;
    }
    if (activeLog.type === 'page') {
      let parsedArgs = { url: '' };
      try {
        parsedArgs = JSON.parse(activeLog.args || '{}');
      } catch {
        parsedArgs = { url: '' };
      }
      return (
        <WebPageReaderView
          key={activeLog.id}
          markdown={activeLog.output}
          title={activeLog.title}
          url={parsedArgs.url}
          visible={visible && !isTimelineOpen}
        />
      );
    }

    return null;
  };

  const hasHistory = history.length > 0;
  const isBrowserActiveView = activeViewId === 'browser_active';
  // Hide the context switcher bar when directly on the browser with no history
  // so the real browser tabs & address bar sit cleanly at the top.
  const showContextBar = hasHistory || !isBrowserActiveView;

  return (
    <div className="relative flex h-full min-h-0 w-full flex-col bg-white dark:bg-zinc-900">
      {showContextBar && (
        <div className="z-30 flex h-9 w-full min-w-0 shrink-0 items-center justify-between gap-2 border-b border-neutral-200 bg-neutral-50/80 px-2.5 dark:border-zinc-800 dark:bg-zinc-950/80">
          {isBrowserActiveView ? (
            <div className="flex min-w-0 items-center gap-1.5 text-xs font-medium text-zinc-800 dark:text-zinc-200">
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 shrink-0 ${
                  isBrowserStreamActive
                    ? 'bg-zinc-900 motion-safe:animate-pulse dark:bg-zinc-100'
                    : 'bg-neutral-300 dark:bg-zinc-600'
                }`}
              />
              <GlobeAltIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                aria-hidden="true"
              />
              <span className="truncate">{t('browser.title')}</span>
            </div>
          ) : (
            <div className="flex min-w-0 flex-1 items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setActiveViewId('browser_active');
                  setIsTimelineOpen(false);
                }}
                className="inline-flex shrink-0 items-center gap-1 border border-neutral-200 bg-white px-2 py-1 text-[11px] font-medium text-zinc-700 transition-colors hover:border-neutral-400 hover:bg-neutral-100 hover:text-zinc-900 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
              >
                <ArrowLeftIcon className="h-3 w-3 shrink-0" aria-hidden="true" />
                <span>{t('webActivities.returnToBrowser')}</span>
              </button>
              <span
                className="min-w-0 truncate text-xs text-neutral-500 dark:text-zinc-400"
                title={activeLog?.title}
              >
                {activeLog?.title}
              </span>
            </div>
          )}

          {hasHistory && (
            <button
              type="button"
              onClick={() => setIsTimelineOpen((prev) => !prev)}
              aria-expanded={isTimelineOpen}
              className={`inline-flex shrink-0 items-center gap-1.5 border px-2 py-1 text-[11px] font-medium transition-colors focus:outline-hidden ${
                isTimelineOpen
                  ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
                  : 'border-neutral-200 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800'
              }`}
            >
              <ClockIcon className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>{t('webActivities.history')}</span>
              <span className="font-mono text-[10.5px] tabular-nums opacity-75">
                {history.length}
              </span>
              <DisclosureChevron
                expanded={isTimelineOpen}
                className="h-3 w-3 transition-transform duration-150"
              />
            </button>
          )}
        </div>
      )}

      {/* Calm History Timeline Sheet */}
      {isTimelineOpen && hasHistory && (
        <div className="scrollbar-thin absolute top-9 right-0 left-0 z-20 max-h-[65%] origin-top overflow-y-auto border-b border-neutral-200 bg-white shadow-lg animate-fade-in dark:border-zinc-700 dark:bg-zinc-900">
          <div className="divide-y divide-neutral-100 dark:divide-zinc-800/80">
            {!isBrowserActiveView && (
              <button
                type="button"
                onClick={() => {
                  setActiveViewId('browser_active');
                  setIsTimelineOpen(false);
                }}
                className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-xs font-medium text-zinc-700 transition-colors hover:bg-neutral-50 dark:text-zinc-200 dark:hover:bg-zinc-800/70"
              >
                <GlobeAltIcon
                  className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                  aria-hidden="true"
                />
                <span>{t('webActivities.returnToBrowser')}</span>
              </button>
            )}
            <div className="px-4 py-3">
              <div className="relative ml-1.5 space-y-2 border-l border-neutral-200 pl-4 dark:border-zinc-700">
                {history.map((item) => {
                  const isActive = activeViewId === item.id;
                  const TypeIcon = item.type === 'search' ? MagnifyingGlassIcon : DocumentTextIcon;
                  return (
                    <button
                      type="button"
                      key={item.id}
                      onClick={() => {
                        setActiveViewId(item.id);
                        setIsTimelineOpen(false);
                      }}
                      className={`group relative flex w-full flex-col gap-1 px-2.5 py-2 text-left transition-colors focus:outline-hidden ${
                        isActive
                          ? 'bg-neutral-100 dark:bg-zinc-800'
                          : 'hover:bg-neutral-50 dark:hover:bg-zinc-800/60'
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className={`absolute top-3 -left-[20.5px] h-2 w-2 border transition-colors ${
                          isActive
                            ? 'border-zinc-900 bg-zinc-900 dark:border-zinc-100 dark:bg-zinc-100'
                            : 'border-neutral-300 bg-white group-hover:border-zinc-500 dark:border-zinc-600 dark:bg-zinc-900 dark:group-hover:border-zinc-400'
                        }`}
                      />
                      <span
                        className={`truncate text-xs leading-snug ${
                          isActive
                            ? 'font-semibold text-zinc-900 dark:text-white'
                            : 'font-medium text-neutral-700 group-hover:text-zinc-900 dark:text-zinc-300 dark:group-hover:text-white'
                        }`}
                      >
                        {item.title}
                      </span>
                      <div className="flex items-center gap-2 text-[10.5px] text-neutral-500 dark:text-zinc-400">
                        <span className="inline-flex items-center gap-1 border border-neutral-200 bg-white px-1.5 py-0.5 text-[10px] font-medium capitalize text-neutral-600 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300">
                          <TypeIcon className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
                          {item.type}
                        </span>
                        <span className="font-mono tabular-nums text-neutral-400 dark:text-zinc-500">
                          {new Date(item.timestamp).toLocaleTimeString([], {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Dynamic View Container */}
      <div className="relative min-h-0 min-w-0 flex-1 w-full">
        <div
          className={`absolute inset-0 h-full w-full ${
            isBrowserActiveView ? 'flex flex-col' : 'hidden'
          }`}
        >
          <BrowserView
            visible={visible && isBrowserActiveView && !isTimelineOpen}
            onStreamActive={onBrowserStreamActive}
          />
        </div>

        {!isBrowserActiveView && (
          <div className="animate-fade-in absolute inset-0 z-10 flex h-full w-full flex-col bg-white dark:bg-zinc-900">
            {renderContent()}
          </div>
        )}
      </div>
    </div>
  );
};
