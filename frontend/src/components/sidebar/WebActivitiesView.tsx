import React, { useState, useEffect } from 'react';
import { ArrowLeftIcon, GlobeAltIcon } from '@heroicons/react/24/outline';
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

  const renderContent = () => {
    if (activeViewId === 'browser_active') {
      return (
        <BrowserView
          visible={visible && activeViewId === 'browser_active'}
          onStreamActive={onBrowserStreamActive}
        />
      );
    }

    const log = history.find((h) => h.id === activeViewId);
    if (!log) {
      // Fallback: silently render BrowserView (it will handle dead states itself)
      return (
        <BrowserView
          visible={visible && activeViewId === 'browser_active'}
          onStreamActive={onBrowserStreamActive}
        />
      );
    }

    if (log.type === 'search') {
      return <WebSearchSidebarView output={log.output} />;
    } else if (log.type === 'page') {
      let parsedArgs = { url: '' };
      try {
        parsedArgs = JSON.parse(log.args || '{}');
      } catch {
        parsedArgs = { url: '' };
      }
      return (
        <WebPageReaderView
          key={log.id}
          markdown={log.output}
          title={log.title}
          url={parsedArgs.url}
          visible={visible && !isTimelineOpen}
        />
      );
    }

    return null;
  };

  const hasHistory = history.length > 0;
  const isBrowserActiveView = activeViewId === 'browser_active';

  const getActiveTitle = () => {
    if (isBrowserActiveView) {
      return isBrowserStreamActive ? 'LIVE BROWSER' : 'IDLE BROWSER';
    }
    const log = history.find((h) => h.id === activeViewId);
    return log ? log.title : 'IDLE BROWSER';
  };

  return (
    <div className="flex flex-col h-full bg-white dark:bg-zinc-900 w-full min-h-0 relative">
      {/* Structural Shell Header Bar */}
      <div className="shrink-0 flex items-stretch justify-between bg-white dark:bg-zinc-900 border-b-3 border-brutal-black dark:border-black w-full min-w-0 z-30">
        {/* Left Side: Current Context Button (Switches to Browser if clicked) */}
        <button
          onClick={() => {
            setActiveViewId('browser_active');
            setIsTimelineOpen(false);
          }}
          className={`group flex-1 min-w-0 px-3.5 py-2 relative text-left transition-colors ${isBrowserActiveView ? 'bg-white dark:bg-zinc-900 cursor-default' : 'cursor-pointer hover:bg-neutral-50 dark:hover:bg-zinc-800'}`}
          disabled={isBrowserActiveView}
        >
          <div
            className={`transition-opacity duration-150 ${!isBrowserActiveView ? 'group-hover:opacity-0' : ''}`}
          >
            <div className="text-[10px] font-bold uppercase text-neutral-400 dark:text-zinc-500 mb-0.5 tracking-wider">
              Current View
            </div>
            <div className="flex items-center gap-1.5 text-xs font-mono font-semibold text-zinc-900 dark:text-neutral-200 uppercase min-w-0">
              {isBrowserActiveView ? (
                <>
                  <span
                    aria-hidden="true"
                    className={`h-1.5 w-1.5 shrink-0 ${isBrowserStreamActive ? 'bg-zinc-900 motion-safe:animate-pulse dark:bg-zinc-100' : 'bg-neutral-300 dark:bg-zinc-600'}`}
                  />
                  <GlobeAltIcon
                    className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                    aria-hidden="true"
                  />
                </>
              ) : null}
              <span className="truncate">{getActiveTitle()}</span>
            </div>
          </div>

          {/* Return to browser hover state */}
          {!isBrowserActiveView && (
            <div className="absolute inset-0 flex items-center gap-2 px-3.5 opacity-0 group-hover:opacity-100 transition-opacity duration-150 text-brutal-black dark:text-white bg-neutral-100 dark:bg-zinc-800">
              <ArrowLeftIcon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="text-xs font-bold uppercase tracking-wider font-mono">
                {t('webActivities.returnToBrowser')}
              </span>
            </div>
          )}
        </button>

        {/* Right Side: Timeline Toggle */}
        <button
          onClick={() => setIsTimelineOpen(!isTimelineOpen)}
          className={`shrink-0 px-3.5 flex flex-col justify-center items-center font-mono font-bold transition-colors border-l border-neutral-200 dark:border-zinc-700 disabled:opacity-45 disabled:cursor-default ${isTimelineOpen ? 'bg-brutal-black text-white hover:bg-neutral-800 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-200' : 'bg-neutral-50 text-brutal-black hover:bg-neutral-100 dark:bg-zinc-800/60 dark:text-zinc-200 dark:hover:bg-zinc-800'}`}
          disabled={!hasHistory}
        >
          <div className="text-[10px] uppercase tracking-widest opacity-80 mb-0.5">
            {t('webActivities.history')}
          </div>
          <div className="text-sm flex items-center gap-1">
            <span>{history.length}</span>
            <DisclosureChevron
              expanded={isTimelineOpen}
              className="w-3.5 h-3.5 transition-transform duration-200"
            />
          </div>
        </button>
      </div>

      {/* Timeline Overlay */}
      {isTimelineOpen && hasHistory && (
        <div className="absolute top-[52px] left-0 right-0 max-h-[65%] bg-white dark:bg-zinc-900 z-20 border-b-2 border-brutal-black dark:border-black overflow-y-auto animate-fade-in origin-top scrollbar-thin">
          <div className="p-4 py-6">
            <div className="relative pl-6 ml-2 border-l-2 border-brutal-black dark:border-zinc-700 space-y-5">
              {history.map((item) => {
                const isActive = activeViewId === item.id;

                return (
                  <div
                    key={item.id}
                    className="relative group cursor-pointer"
                    onClick={() => {
                      setActiveViewId(item.id);
                      setIsTimelineOpen(false);
                    }}
                  >
                    {/* Node Mark */}
                    <div
                      className={`absolute left-[-31px] top-1.5 w-3.5 h-3.5 transition-all border-2
                      ${isActive ? 'border-brutal-black bg-brutal-black dark:border-white dark:bg-white scale-[1.2]' : 'border-brutal-black bg-white dark:border-zinc-500 dark:bg-zinc-900 group-hover:bg-brutal-yellow dark:group-hover:bg-brutal-yellow dark:group-hover:border-brutal-black'}`}
                    />

                    {/* Minimalist Event Content */}
                    <div
                      className={`flex flex-col gap-1 -mt-1 p-2 -ml-2 rounded-xs transition-all
                        ${
                          isActive
                            ? 'bg-neutral-100 dark:bg-zinc-800'
                            : 'hover:bg-neutral-50 dark:hover:bg-zinc-800/80 group-hover:-translate-y-0.5 group-hover:translate-x-1'
                        }`}
                    >
                      <span
                        className={`text-sm md:text-xs font-bold leading-tight font-mono tracking-tight truncate 
                        ${isActive ? 'text-brutal-blue dark:text-blue-400' : 'text-brutal-black dark:text-neutral-300'}`}
                      >
                        {item.title}
                      </span>
                      <div className="flex items-center gap-2 mt-1">
                        <span
                          className={`text-[10px] font-black uppercase tracking-wider px-1.5 py-0.5 border
                          ${item.type === 'search' ? 'border-neutral-800 dark:border-neutral-400 border-dashed text-neutral-800 dark:text-neutral-400' : 'border-neutral-800 dark:border-neutral-400 border-solid text-neutral-800 dark:text-neutral-400'}`}
                        >
                          {item.type}
                        </span>
                        <span className="text-[10px] font-mono font-bold text-neutral-500 dark:text-zinc-500">
                          {new Date(item.timestamp).toLocaleTimeString([], {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Dynamic View Container */}
      <div className="flex-1 w-full min-h-0 min-w-0 relative">
        <div
          className={`absolute inset-0 w-full h-full ${activeViewId === 'browser_active' ? 'flex flex-col' : 'hidden'}`}
        >
          <BrowserView
            visible={visible && activeViewId === 'browser_active'}
            onStreamActive={onBrowserStreamActive}
          />
        </div>

        {activeViewId !== 'browser_active' && (
          <div className="absolute inset-0 w-full h-full flex flex-col bg-white dark:bg-zinc-900 z-10 animate-fade-in">
            {renderContent()}
          </div>
        )}
      </div>
    </div>
  );
};
