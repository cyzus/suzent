"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import Link from "next/link";
import { useLocale, localePath } from "../locale";
import { getProductPreviewCopy, type MobileBridgeCopy } from "./landing-copy";
import styles from "./ProductPreview.module.css";

function useResolvedDark(): boolean | null {
  const [isDark, setIsDark] = useState<boolean | null>(null);

  useEffect(() => {
    const read = (): boolean =>
      document.documentElement.classList.contains("dark") ||
      document.documentElement.getAttribute("data-theme") === "dark";
    setIsDark(read());
    const observer = new MutationObserver(() => setIsDark(read()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme"],
    });
    return () => observer.disconnect();
  }, []);

  return isDark;
}

function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = (): void => setReduced(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  return reduced;
}

function MobileSyncStage({ copy }: { copy: MobileBridgeCopy }): ReactNode {
  const [phoneTabId, setPhoneTabId] = useState<"home" | "chat" | "regent">(
    copy.phoneTabs[0].id,
  );
  const currentPhone =
    copy.phoneTabs.find((tab) => tab.id === phoneTabId) ?? copy.phoneTabs[0];

  return (
    <div className={styles.bridgeStage}>
      <div className={styles.bridgeDesktopCol}>
        <div className={styles.bridgeDesktopFrame}>
          <img
            src="/img/landing/preview-regent-light.webp"
            alt="Suzent desktop workspace"
            width={2560}
            height={1440}
            className={styles.bridgeDesktopLight}
          />
          <img
            src="/img/landing/preview-regent-dark.webp"
            alt="Suzent desktop workspace"
            width={2560}
            height={1440}
            className={styles.bridgeDesktopDark}
          />
        </div>
        <div className={styles.bridgeNodeCaption}>
          <span className={styles.bridgeLiveDot} aria-hidden="true" />
          <span>{copy.desktopLabel}</span>
        </div>
      </div>

      <div className={styles.bridgeConduit} aria-hidden="true">
        <svg
          className={styles.bridgeSvg}
          viewBox="0 0 180 120"
          fill="none"
          preserveAspectRatio="none"
        >
          <line x1="0" y1="38" x2="180" y2="38" className={styles.bridgeTrack} />
          <line
            x1="0"
            y1="38"
            x2="180"
            y2="38"
            className={styles.bridgePulseForward}
          />
          <line x1="0" y1="82" x2="180" y2="82" className={styles.bridgeTrack} />
          <line
            x1="0"
            y1="82"
            x2="180"
            y2="82"
            className={styles.bridgePulseReverse}
          />
          <circle cx="4" cy="38" r="2.5" className={styles.bridgeAnchor} />
          <circle cx="176" cy="38" r="2.5" className={styles.bridgeAnchor} />
          <circle cx="4" cy="82" r="2.5" className={styles.bridgeAnchor} />
          <circle cx="176" cy="82" r="2.5" className={styles.bridgeAnchor} />
        </svg>

        <div className={styles.bridgeBadge}>
          <span className={styles.bridgeBadgeTitle}>{copy.protocolLabel}</span>
          <span className={styles.bridgeBadgeSub}>{copy.protocolSub}</span>
        </div>
      </div>

      <div className={styles.bridgePhoneCol}>
        <div className={styles.bridgePhoneBezel}>
          <div className={styles.bridgePhoneScreen}>
            <img
              src={currentPhone.srcLight}
              alt={currentPhone.alt}
              width={810}
              height={1800}
              className={styles.bridgePhoneLight}
            />
            <img
              src={currentPhone.srcDark}
              alt={currentPhone.alt}
              width={810}
              height={1800}
              className={styles.bridgePhoneDark}
            />
          </div>
        </div>
        <div
          className={styles.bridgePhoneTabs}
          role="group"
          aria-label="Mobile screens"
        >
          {copy.phoneTabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={styles.bridgePhoneTab}
              data-active={tab.id === currentPhone.id}
              onClick={() => setPhoneTabId(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export function ProductPreview(): ReactNode {
  const locale = useLocale();
  const copy = getProductPreviewCopy(locale);
  const [activeId, setActiveId] = useState(copy.screens[0].id);
  const reducedMotion = useReducedMotion();
  const isDark = useResolvedDark();
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (reducedMotion || isDark === null) return;
    const root = viewportRef.current;
    if (!root) return;
    root.querySelectorAll("video").forEach((video) => {
      video.play().catch(() => {});
    });
  }, [activeId, reducedMotion, isDark]);

  const activeScreen =
    copy.screens.find((screen) => screen.id === activeId) ?? copy.screens[0];

  const handleTabKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ): void => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next =
      copy.screens[(index + step + copy.screens.length) % copy.screens.length];
    setActiveId(next.id);
    tabRefs.current[next.id]?.focus();
  };

  return (
    <section
      id="workspace"
      className={styles.section}
      aria-labelledby="workspace-heading"
    >
      <div className={styles.container}>
        <div className={styles.header}>
          <div className={styles.headerText}>
            <span className={styles.eyebrow}>{copy.eyebrow}</span>
            <h2 id="workspace-heading" className={styles.heading}>
              {copy.heading}
            </h2>
          </div>
          <span className={styles.meta}>{copy.meta}</span>
        </div>

        <figure
          className={styles.windowFigure}
          role="tabpanel"
          id={`preview-panel-${activeScreen.id}`}
          aria-labelledby={`preview-tab-${activeScreen.id}`}
        >
          <div className={styles.viewport} ref={viewportRef}>
            {copy.screens.map((screen) => {
              const active = screen.id === activeScreen.id;
              return (
                <div
                  key={screen.id}
                  className={styles.slideLayer}
                  data-active={active}
                  aria-hidden={!active}
                >
                  {screen.kind === "mobile-bridge" ? (
                    active ? <MobileSyncStage copy={copy.mobileBridge} /> : null
                  ) : (
                    <>
                      <img
                        src={screen.imageLight}
                        alt={screen.imageAlt}
                        width={2560}
                        height={1440}
                        loading={active ? "eager" : "lazy"}
                        decoding={active ? "sync" : "async"}
                        className={styles.imgLight}
                      />
                      <img
                        src={screen.imageDark}
                        alt={screen.imageAlt}
                        width={2560}
                        height={1440}
                        loading={active ? "eager" : "lazy"}
                        decoding={active ? "sync" : "async"}
                        className={styles.imgDark}
                      />
                      {active &&
                        !reducedMotion &&
                        isDark !== null &&
                        screen.videoLight &&
                        screen.videoDark && (
                          <video
                            key={`${screen.id}-${isDark ? "dark" : "light"}`}
                            className={
                              isDark ? styles.videoDark : styles.videoLight
                            }
                            src={isDark ? screen.videoDark : screen.videoLight}
                            poster={
                              isDark ? screen.imageDark : screen.imageLight
                            }
                            autoPlay
                            muted
                            loop
                            playsInline
                            preload="auto"
                            aria-label={screen.imageAlt}
                          />
                        )}
                    </>
                  )}
                </div>
              );
            })}
          </div>
        </figure>

        <div
          className={styles.rail}
          role="tablist"
          aria-label={copy.eyebrow}
        >
          {copy.screens.map((screen, index) => {
            const active = screen.id === activeScreen.id;
            return (
              <div
                key={screen.id}
                className={styles.railItem}
                data-active={active}
              >
                <button
                  ref={(el) => {
                    tabRefs.current[screen.id] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`preview-tab-${screen.id}`}
                  aria-selected={active}
                  aria-controls={`preview-panel-${screen.id}`}
                  tabIndex={active ? 0 : -1}
                  className={styles.railTrigger}
                  onClick={() => setActiveId(screen.id)}
                  onKeyDown={(event) => handleTabKeyDown(event, index)}
                >
                  <span className={styles.railIndex}>{screen.index}</span>
                  <span className={styles.railTitle}>{screen.title}</span>
                  <span className={styles.railDesc}>{screen.description}</span>
                </button>
                <Link
                  href={localePath(screen.href, locale)}
                  className={styles.railLink}
                >
                  <span>{screen.linkLabel}</span>
                  <span aria-hidden="true">↗</span>
                </Link>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
