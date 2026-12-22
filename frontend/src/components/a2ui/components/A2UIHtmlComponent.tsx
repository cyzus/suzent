/**
 * A2UIHtmlComponent — renders free-form agent HTML in a sandboxed iframe.
 *
 * The HTML runs with `sandbox="allow-scripts"` (NO allow-same-origin) plus a
 * strict Content-Security-Policy injected by `buildHtmlDocument` that blocks
 * network exfiltration (`connect-src 'none'`, `default-src 'none'`).
 * Two-way feedback to the agent works via postMessage — the HTML posts
 * {type:'a2ui:action', action, context} to window.parent and we forward it
 * to onAction (the same path button/form interactions use).
 *
 * Host dark/light theme changes are pushed into the iframe via
 * `{type:'a2ui:theme', theme}` without reloading `srcDoc`, preserving local
 * interactive state inside the frame.
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { buildHtmlDocument, htmlContentHeight, type HtmlSurfaceTheme } from '../../../lib/a2uiHtml';
import type { A2UIHtml } from '../../../types/a2ui';

interface Props {
  component: A2UIHtml;
  framed?: boolean;
  onAction: (action: string, context: Record<string, unknown>) => void;
}

function getHostTheme(): HtmlSurfaceTheme {
  if (typeof document !== 'undefined' && document.documentElement?.classList?.contains('dark')) {
    return 'dark';
  }
  return 'light';
}

export const A2UIHtmlComponent: React.FC<Props> = ({ component, onAction, framed = false }) => {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [autoHeight, setAutoHeight] = useState<number>(160);
  const fixedHeight = htmlContentHeight(component.height);
  const autoSize = fixedHeight === null;

  // Memoize srcDoc on html + autoSize only so toggling host dark mode updates
  // `data-theme` over postMessage instead of reloading the iframe and losing state.
  const srcDoc = useMemo(
    () => buildHtmlDocument(component.html, autoSize, getHostTheme()),
    [component.html, autoSize]
  );

  useEffect(() => {
    const handleMessage = (event: MessageEvent) => {
      // Only trust messages from our own iframe's content window.
      if (!iframeRef.current || event.source !== iframeRef.current.contentWindow) {
        return;
      }
      const data = event.data;
      if (!data || typeof data !== 'object') return;

      if (data.type === 'a2ui:resize') {
        const height = htmlContentHeight(data.height);
        if (fixedHeight === null && height !== null) {
          setAutoHeight(height);
        }
        return;
      }

      if (data.type === 'a2ui:action' && typeof data.action === 'string') {
        const ctx =
          data.context && typeof data.context === 'object' && !Array.isArray(data.context)
            ? (data.context as Record<string, unknown>)
            : {};
        onAction(data.action, ctx);
      }
    };

    window.addEventListener('message', handleMessage);
    return () => window.removeEventListener('message', handleMessage);
  }, [onAction, fixedHeight]);

  useEffect(() => {
    if (typeof document === 'undefined' || !document.documentElement) return;

    const pushTheme = () => {
      const theme = getHostTheme();
      if (iframeRef.current) {
        iframeRef.current.style.colorScheme = theme;
      }
      iframeRef.current?.contentWindow?.postMessage({ type: 'a2ui:theme', theme }, '*');
    };

    if (typeof MutationObserver === 'undefined') return;
    const observer = new MutationObserver(pushTheme);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class'],
    });
    return () => observer.disconnect();
  }, []);

  const handleLoad = () => {
    const theme = getHostTheme();
    if (iframeRef.current) {
      iframeRef.current.style.colorScheme = theme;
    }
    iframeRef.current?.contentWindow?.postMessage({ type: 'a2ui:theme', theme }, '*');
  };

  return (
    <iframe
      ref={iframeRef}
      title="agent-html"
      // allow-scripts WITHOUT allow-same-origin: scripts run but are sandboxed
      // away from the host origin (no cookies/storage/parent DOM access).
      sandbox="allow-scripts"
      srcDoc={srcDoc}
      onLoad={handleLoad}
      className={`block w-full bg-transparent ${framed ? 'max-h-[75vh] border border-neutral-300 dark:border-zinc-700' : `${fixedHeight !== null ? 'max-h-full ' : ''}border-0`}`}
      style={{
        height: fixedHeight ?? autoHeight + (framed ? 4 : 0),
        colorScheme: getHostTheme(),
      }}
    />
  );
};
