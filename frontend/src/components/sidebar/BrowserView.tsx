import React, { useCallback, useEffect, useRef, useState } from 'react';
import { getApiBase, getWebSocketUrl } from '../../lib/api';
import {
  connectBrowserPreview,
  isBrowserActionEvent,
  type BrowserActionEvent,
} from '../../lib/browserPreview';
import { desktopShell } from '../../lib/desktop';
import { AgentBrowserPane } from './AgentBrowserPane';
import { BrowserActionStatusBar } from './BrowserActionStatusBar';

import { useI18n } from '../../i18n';
import { BrutalButton } from '../BrutalButton';
import {
  ArrowTopRightOnSquareIcon,
  CursorArrowRaysIcon,
  PlayIcon,
  StopIcon,
} from '@heroicons/react/24/outline';

export interface BrowserViewProps {
  visible?: boolean;
  onStreamActive?: (isActive: boolean) => void;
}

export function BrowserView({ onStreamActive, visible = true }: BrowserViewProps) {
  const { t } = useI18n();
  const [status, setStatus] = useState<'connected' | 'disconnected' | 'connecting'>('disconnected');
  const [imageSrc, setImageSrc] = useState<string | null>(null);
  const [isControlling, setIsControlling] = useState(false);
  const [details, setDetails] = useState<{
    mode: 'desktop' | 'managed' | 'existing' | 'extension';
    browser: string;
    connected: boolean;
    selected: boolean;
    title: string | null;
  } | null>(null);
  const [previewChoice, setPreviewChoice] = useState<{ mode: string; enabled: boolean } | null>(
    null
  );
  const [documentVisible, setDocumentVisible] = useState(document.visibilityState === 'visible');
  const [actionError, setActionError] = useState(false);
  const [previewError, setPreviewError] = useState(false);
  const [lastAction, setLastAction] = useState<BrowserActionEvent | null>(null);
  const [agentActing, setAgentActing] = useState(false);
  const [nativeHasTab, setNativeHasTab] = useState(false);
  const actingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const recordAction = useCallback((action: BrowserActionEvent): void => {
    setLastAction(action);
    setAgentActing(true);
    if (actingTimerRef.current) clearTimeout(actingTimerRef.current);
    actingTimerRef.current = setTimeout(() => {
      actingTimerRef.current = null;
      setAgentActing(false);
    }, 2400);
  }, []);

  useEffect(
    () => () => {
      if (actingTimerRef.current) clearTimeout(actingTimerRef.current);
    },
    []
  );
  const previewEnabled =
    previewChoice?.mode === details?.mode
      ? previewChoice?.enabled === true
      : details?.mode === 'managed';
  const watching = visible && documentVisible;
  // The desktop app draws the agent's real page here instead of a preview.
  const native = desktopShell() === 'electron' && details?.mode === 'desktop';
  const streaming = watching && !!details && previewEnabled && !native;
  const supportsControl = details?.mode === 'managed';
  const controlActive = supportsControl && isControlling;

  useEffect(() => {
    const update = (): void => setDocumentVisible(document.visibilityState === 'visible');
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);

  useEffect(() => {
    if (!watching) {
      setDetails(null);
      return;
    }
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async (): Promise<void> => {
      try {
        const response = await fetch(`${getApiBase()}/browser/status`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error();
        const next = await response.json();
        if (!controller.signal.aborted) setDetails(next);
      } catch {
        if (!controller.signal.aborted) setDetails(null);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(() => void refresh(), 5000);
      }
    };
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [watching]);

  const showTab = async (): Promise<void> => {
    setActionError(false);
    try {
      const response = await fetch(`${getApiBase()}/browser/status`, {
        method: 'POST',
        headers: { 'X-Suzent-Browser-Setup': '1' },
      });
      if (!response.ok) throw new Error();
    } catch {
      setActionError(true);
    }
  };

  const togglePreview = async (): Promise<void> => {
    if (!details) return;
    setPreviewError(false);
    if (previewEnabled) {
      setPreviewChoice({ mode: details.mode, enabled: false });
      return;
    }
    if (details.mode === 'extension') {
      try {
        const response = await fetch(`${getApiBase()}/browser/preview-tab`, {
          method: 'POST',
          headers: { 'X-Suzent-Browser-Setup': '1' },
        });
        if (!response.ok) throw new Error();
        setDetails(await response.json());
      } catch {
        setPreviewError(true);
        return;
      }
    }
    setPreviewChoice({ mode: details.mode, enabled: true });
  };

  const wsRef = useRef<WebSocket | null>(null);
  const frameSize = useRef<{ width: number; height: number } | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => () => onStreamActive?.(false), [onStreamActive]);

  // Notify parent about live browser status (including native desktop WebContentsView)
  const isLive = native
    ? nativeHasTab || Boolean(details?.selected) || agentActing
    : (streaming && !!imageSrc) || agentActing;

  useEffect(() => {
    onStreamActive?.(isLive);
  }, [isLive, onStreamActive]);

  useEffect(() => {
    setImageSrc(null);
    setIsControlling(false);
    frameSize.current = null;
    setStatus('disconnected');
    if (!streaming) return;
    const url = getWebSocketUrl('/ws/browser');
    url.searchParams.set('mode', details!.mode);
    return connectBrowserPreview(
      url.toString(),
      (socket) => {
        wsRef.current = socket;
      },
      (next) => {
        setStatus(next);
        if (next === 'disconnected') {
          setImageSrc(null);
          setIsControlling(false);
        }
      },
      (event) => {
        const msg = JSON.parse(event.data);
        if (isBrowserActionEvent(msg)) {
          recordAction(msg);
          return;
        }
        if (msg.type === 'frame' && msg.data) {
          frameSize.current =
            Number.isFinite(msg.width) &&
            Number.isFinite(msg.height) &&
            msg.width > 0 &&
            msg.height > 0
              ? { width: msg.width, height: msg.height }
              : null;
          setImageSrc(`data:image/jpeg;base64,${msg.data}`);
        }
        if (msg.type === 'reset') {
          frameSize.current = null;
          setImageSrc(null);
          setIsControlling(false);
          setAgentActing(false);
        }
      }
    );
  }, [streaming, details?.mode, recordAction]);

  // Lightweight events-only subscription when live JPEG streaming is not active
  // (e.g. Electron native built-in browser or extension mode with preview off).
  const currentMode = details?.mode;
  const eventsOnly = watching && !!currentMode && !streaming;
  useEffect(() => {
    if (!eventsOnly || !currentMode) return;
    const url = getWebSocketUrl('/ws/browser');
    url.searchParams.set('mode', currentMode);
    url.searchParams.set('stream', '0');
    return connectBrowserPreview(
      url.toString(),
      () => undefined,
      () => undefined,
      (event) => {
        const msg = JSON.parse(event.data);
        if (isBrowserActionEvent(msg)) {
          recordAction(msg);
        } else if (msg.type === 'reset') {
          setAgentActing(false);
        }
      }
    );
  }, [eventsOnly, currentMode, recordAction]);

  const toggleControl = () => {
    if (!supportsControl) return;
    const newState = !isControlling;
    setIsControlling(newState);
    if (newState) {
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  };

  // Helper to check if control actions are allowed
  const canControl = () => wsRef.current && status === 'connected' && controlActive;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!canControl()) return;

    // Exit on Escape
    if (e.key === 'Escape') {
      setIsControlling(false);
      return;
    }

    e.preventDefault();

    // Handle special keys vs typing
    if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
      wsRef.current!.send(
        JSON.stringify({
          type: 'type',
          text: e.key,
        })
      );
    } else {
      wsRef.current!.send(
        JSON.stringify({
          type: 'key',
          key: e.key,
        })
      );
    }
  };

  const handleWheel = (e: React.WheelEvent) => {
    if (!canControl()) return;
    wsRef.current!.send(
      JSON.stringify({
        type: 'scroll',
        dx: e.deltaX,
        dy: e.deltaY,
      })
    );
  };

  const mouseRef = useRef<{ isDown: boolean; lastMove: number }>({ isDown: false, lastMove: 0 });

  const getCoords = (e: React.MouseEvent<HTMLImageElement>) => {
    const img = e.currentTarget;
    const rect = img.getBoundingClientRect();
    const scaleX = (frameSize.current?.width ?? img.naturalWidth) / rect.width;
    const scaleY = (frameSize.current?.height ?? img.naturalHeight) / rect.height;
    return {
      x: (e.clientX - rect.left) * scaleX,
      y: (e.clientY - rect.top) * scaleY,
    };
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLImageElement>) => {
    if (!canControl()) return;
    mouseRef.current.isDown = true;
    const { x, y } = getCoords(e);
    wsRef.current!.send(JSON.stringify({ type: 'mousedown', x, y }));
    inputRef.current?.focus();
  };

  const handleMouseUp = (e: React.MouseEvent<HTMLImageElement>) => {
    if (!canControl()) return;
    mouseRef.current.isDown = false;
    const { x, y } = getCoords(e);
    wsRef.current!.send(JSON.stringify({ type: 'mouseup', x, y }));
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLImageElement>) => {
    if (!canControl()) return;
    const now = Date.now();
    if (now - mouseRef.current.lastMove < 50) return; // 20fps cap
    mouseRef.current.lastMove = now;
    const { x, y } = getCoords(e);
    wsRef.current!.send(JSON.stringify({ type: 'mousemove', x, y }));
  };

  const browserName =
    details?.mode === 'desktop'
      ? t('browser.builtIn')
      : details?.browser === 'msedge'
        ? 'Edge'
        : details?.browser === 'chromium'
          ? 'Chromium'
          : details?.browser === 'chrome'
            ? 'Chrome'
            : (details?.browser ?? t('browser.title'));

  // Native Electron built-in browser: chrome is owned cleanly by AgentBrowserPane
  // without a redundant status card stacked above the tabs.
  if (native) {
    return (
      <div
        className="flex h-full min-h-0 min-w-0 flex-col bg-white dark:bg-zinc-900"
        ref={containerRef}
      >
        <AgentBrowserPane
          visible={watching}
          action={lastAction}
          acting={agentActing}
          connected={Boolean(details?.connected)}
          statusLabel={browserName}
          onHasTabChange={setNativeHasTab}
        />
      </div>
    );
  }

  const canStartPreview =
    Boolean(details) && !(details?.mode === 'extension' && !details.connected);

  return (
    <div
      className="flex h-full min-h-0 min-w-0 flex-col bg-neutral-50 dark:bg-zinc-950"
      ref={containerRef}
    >
      {/* Unified Compact Stream Toolbar */}
      <div className="shrink-0 border-b border-neutral-200 bg-white px-3 py-2 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span
              aria-hidden="true"
              className={`h-2 w-2 shrink-0 ${
                details?.connected
                  ? 'bg-emerald-600/80 dark:bg-emerald-400/80'
                  : 'bg-neutral-300 dark:bg-zinc-600'
              }`}
            />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5 text-xs">
                <span className="font-semibold text-zinc-900 dark:text-zinc-100">
                  {browserName}
                </span>
                <span className="text-neutral-300 dark:text-zinc-600">·</span>
                <span className="text-[11px] text-neutral-500 dark:text-zinc-400">
                  {t(`browser.status.${details?.connected ? 'connected' : 'disconnected'}`)}
                </span>
              </div>
              {details?.title && (
                <p
                  className="mt-0.5 truncate text-[11px] text-neutral-500 dark:text-zinc-400"
                  title={details.title}
                >
                  {details.title}
                </p>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <BrutalButton
              size="xs"
              surface="flat"
              variant="default"
              aria-pressed={previewEnabled}
              disabled={!canStartPreview}
              onClick={() => void togglePreview()}
            >
              {previewEnabled ? (
                <StopIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <PlayIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              {t(previewEnabled ? 'browser.stopPreview' : 'browser.livePreview')}
            </BrutalButton>

            {supportsControl && status === 'connected' && imageSrc && (
              <BrutalButton
                onClick={toggleControl}
                size="xs"
                surface="flat"
                variant={isControlling ? 'danger' : 'default'}
                aria-pressed={isControlling}
              >
                <CursorArrowRaysIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {t(isControlling ? 'browser.exitControl' : 'browser.takeControl')}
              </BrutalButton>
            )}

            <button
              type="button"
              disabled={!details?.selected}
              onClick={() => void showTab()}
              title={t('browser.showTab')}
              aria-label={t('browser.showTab')}
              className="flex h-6 w-6 items-center justify-center border border-neutral-200 bg-white text-neutral-500 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-zinc-900 disabled:opacity-35 disabled:hover:border-neutral-200 disabled:hover:bg-white focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            >
              <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      {actionError && (
        <p
          role="alert"
          className="shrink-0 border-b border-brutal-red/30 bg-red-50/70 px-3 py-1.5 text-xs text-brutal-red dark:bg-red-950/20"
        >
          {t('browser.showTabError')}
        </p>
      )}
      {previewError && (
        <p
          role="alert"
          className="shrink-0 border-b border-brutal-red/30 bg-red-50/70 px-3 py-1.5 text-xs text-brutal-red dark:bg-red-950/20"
        >
          {t('browser.previewTabError')}
        </p>
      )}

      {/* Stream Viewport */}
      <div
        className={`relative flex min-h-0 min-w-0 flex-1 items-center justify-center overflow-hidden bg-neutral-100/70 dark:bg-zinc-950 ${
          controlActive ? 'ring-2 ring-inset ring-zinc-900/75 dark:ring-zinc-100/75' : ''
        }`}
      >
        {/* Hidden input for keyboard capture */}
        {supportsControl && (
          <input
            ref={inputRef}
            type="text"
            className="absolute h-0 w-0 opacity-0"
            onKeyDown={handleKeyDown}
            autoFocus={controlActive}
          />
        )}

        {imageSrc ? (
          <div
            className="group relative flex h-full min-h-0 w-full items-start justify-center p-1"
            onWheel={handleWheel}
          >
            <img
              src={imageSrc}
              className="block max-h-full max-w-full w-auto h-auto border border-neutral-200 bg-white shadow-xs cursor-default dark:border-zinc-800"
              onMouseDown={handleMouseDown}
              onMouseUp={handleMouseUp}
              onMouseMove={handleMouseMove}
              alt={t('browser.streamAlt')}
              draggable={false}
            />

            {/* Calm hover overlay when connected and not controlling */}
            {supportsControl && !isControlling && status === 'connected' && (
              <div className="absolute inset-0 flex items-center justify-center bg-zinc-950/15 opacity-0 backdrop-blur-[1px] transition-opacity group-hover:opacity-100 dark:bg-black/30">
                <BrutalButton onClick={toggleControl} variant="primary" size="sm">
                  <CursorArrowRaysIcon className="h-4 w-4" aria-hidden="true" />
                  {t('browser.takeControl')}
                </BrutalButton>
              </div>
            )}

            {/* Calm monochrome indicator for active control */}
            {controlActive && (
              <div className="pointer-events-none absolute top-3 right-3 flex items-center gap-1.5 border border-zinc-800 bg-zinc-900/90 px-2.5 py-1 text-[11px] font-medium text-white shadow-md dark:border-zinc-200 dark:bg-zinc-100/95 dark:text-zinc-900">
                <span
                  aria-hidden="true"
                  className="h-1.5 w-1.5 bg-emerald-400 motion-safe:animate-pulse dark:bg-emerald-600"
                />
                <span>{t('browser.liveControlActive')}</span>
              </div>
            )}
          </div>
        ) : (
          <div className="mx-auto flex max-w-[260px] flex-col items-center px-6 text-center">
            <p className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
              {t(previewEnabled ? 'browser.waitingForStream' : 'browser.previewOff')}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-neutral-400 dark:text-zinc-500">
              {status === 'connected'
                ? t('browser.executeHint')
                : (details?.title ?? t('browser.noSelectedTab'))}
            </p>
          </div>
        )}
      </div>

      {/* Bottom Telemetry Status Strip */}
      <BrowserActionStatusBar
        action={lastAction}
        acting={agentActing}
        idleLabel={t('browser.agentReady')}
      />
    </div>
  );
}
