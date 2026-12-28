"use client";

import { useEffect, useRef, useState } from "react";
import { PAGES, sealedDocument } from "./pages";
import "./demo.css";

const theme = (): string =>
  document.documentElement.classList.contains("dark") ? "dark" : "light";

export function IntelligentUISandboxDemo() {
  const frame = useRef<HTMLIFrameElement>(null);
  const [index, setIndex] = useState(0);
  const [height, setHeight] = useState(330);
  const [message, setMessage] = useState<string | null>(null);

  const pushTheme = () =>
    frame.current?.contentWindow?.postMessage({ type: "a2ui:theme", theme: theme() }, "*");

  useEffect(() => {
    const observer = new MutationObserver(pushTheme);
    observer.observe(document.documentElement, { attributeFilter: ["class"] });
    const listen = (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow) return;
      if (event.data?.type === "a2ui:resize" && Number.isFinite(event.data.height)) {
        setHeight(Math.min(900, Math.max(120, event.data.height)));
      }
      if (event.data?.type === "a2ui:action") {
        setMessage(`[canvas: ${event.data.action}] ${JSON.stringify(event.data.context)}`);
      }
    };
    window.addEventListener("message", listen);
    return () => {
      observer.disconnect();
      window.removeEventListener("message", listen);
    };
  }, []);

  return (
    <figure className="iui not-prose">
      <div className="iui-tabs" role="group" aria-label="Choose a page">
        {PAGES.map((page, i) => (
          <button
            key={page.name}
            type="button"
            aria-pressed={i === index}
            onClick={() => {
              setIndex(i);
              setMessage(null);
            }}
          >
            {page.name}
          </button>
        ))}
      </div>
      <iframe
        key={index}
        ref={frame}
        title={PAGES[index].name}
        sandbox="allow-scripts"
        srcDoc={sealedDocument(PAGES[index].html)}
        style={{ height }}
        onLoad={pushTheme}
      />
      <figcaption aria-live="polite">
        {message ? (
          <span className="iui-heard iui-in" key={message}>
            The chat received <code>{message}</code>
          </span>
        ) : (
          <span>
            Running in a sealed frame, under the content policy Suzent uses. Switch this site between
            light and dark and the page follows.
          </span>
        )}
      </figcaption>
    </figure>
  );
}
