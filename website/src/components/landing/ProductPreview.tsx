"use client";

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import Link from "next/link";
import { useLocale, localePath } from "../locale";
import { getProductPreviewCopy, type MobileBridgeCopy } from "./landing-copy";
import { EngravedPlate } from "./EngravedPlate";
import styles from "./ProductPreview.module.css";

type Theme = "light" | "dark";

/** Recordings are too heavy for git; see website/README.md. */
const RECORDINGS = "https://dl.suzent.com/site/preview/2026-12";

const stillOf = (id: string, theme: Theme): string =>
  `/img/landing/preview-${id}-${theme}.webp`;
const recordingOf = (id: string, theme: Theme): string =>
  `${RECORDINGS}/${id}-${theme}.mp4`;
/** Phones get their own crop: the wide recordings zoom and pan, which a cropped window would cut off. */
const phoneCropOf = (id: string, theme: Theme): string =>
  `${RECORDINGS}/${id}-${theme}-phone.mp4`;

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

/** Null until the browser has answered. */
function useMediaQuery(query: string): boolean | null {
  const [matches, setMatches] = useState<boolean | null>(null);

  useEffect(() => {
    const mq = window.matchMedia(query);
    const sync = (): void => setMatches(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, [query]);

  return matches;
}

/** Plays over the still. If it cannot load, the still simply stays. */
function Recording({
  src,
  onFail,
}: {
  src: string;
  onFail?: (src: string) => void;
}): ReactNode {
  const [playing, setPlaying] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  // A blocked autoplay fires no event; only play() tells.
  useEffect(() => {
    videoRef.current?.play().catch((error: DOMException) => {
      if (error.name !== "AbortError") onFail?.(src);
    });
  }, [src, onFail]);

  return (
    <video
      ref={videoRef}
      className={styles.recording}
      data-playing={playing}
      src={src}
      autoPlay
      muted
      loop
      playsInline
      preload="auto"
      aria-hidden="true"
      onPlaying={() => setPlaying(true)}
    />
  );
}

/** True once the element has come near the screen. */
function useSeen(ref: RefObject<HTMLElement | null>): boolean {
  const [seen, setSeen] = useState(false);

  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        setSeen(true);
        observer.disconnect();
      },
      { rootMargin: "200px" },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);

  return seen;
}

/** Every phone recording opens on the home screen, so that still leads into all of them. */
function MobileSyncStage({
  copy,
  recordingTheme,
}: {
  copy: MobileBridgeCopy;
  /** Null when only the stills should show. */
  recordingTheme: Theme | null;
}): ReactNode {
  const [phoneTabId, setPhoneTabId] = useState<"home" | "chat" | "regent">(
    copy.phoneTabs[0].id,
  );
  const currentPhone =
    copy.phoneTabs.find((tab) => tab.id === phoneTabId) ?? copy.phoneTabs[0];
  const recording =
    recordingTheme && recordingOf(`mobile-${currentPhone.id}`, recordingTheme);
  const [failedRecording, setFailedRecording] = useState<string | null>(null);
  const still =
    recording && recording !== failedRecording
      ? copy.phoneTabs[0]
      : currentPhone;

  return (
    <div className={styles.bridgeStage}>
      <div className={styles.bridgeDesktopCol}>
        <div className={styles.bridgeDesktopFrame}>
          <img
            src={stillOf("regent", "light")}
            alt="Suzent desktop workspace"
            width={2560}
            height={1440}
            className={styles.bridgeDesktopLight}
          />
          <img
            src={stillOf("regent", "dark")}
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

      <div className={styles.bridgeCourier}>
        <EngravedPlate name="courier" className={styles.bridgePlate} />
        <div className={styles.bridgeBadge}>
          <span className={styles.bridgeBadgeTitle}>{copy.protocolLabel}</span>
          <span className={styles.bridgeBadgeSub}>{copy.protocolSub}</span>
        </div>
      </div>

      <div className={styles.bridgePhoneCol}>
        <div className={styles.bridgePhoneBezel}>
          <div className={styles.bridgePhoneScreen}>
            <img
              src={still.srcLight}
              alt={currentPhone.alt}
              width={810}
              height={1800}
              className={styles.bridgePhoneLight}
            />
            <img
              src={still.srcDark}
              alt={currentPhone.alt}
              width={810}
              height={1800}
              className={styles.bridgePhoneDark}
            />
            {recording && (
              <Recording
                key={recording}
                src={recording}
                onFail={setFailedRecording}
              />
            )}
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
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const isPhone = useMediaQuery("(max-width: 620px)");
  const isDark = useResolvedDark();
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const seen = useSeen(viewportRef);

  const recordingTheme: Theme | null =
    !seen || reducedMotion || isDark === null
      ? null
      : isDark
        ? "dark"
        : "light";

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

        <div className={styles.stage}>
          <figure
            className={styles.windowFigure}
            role="tabpanel"
            id="preview-panel"
            aria-labelledby={`preview-tab-${activeScreen.id}`}
          >
            <div
              className={styles.viewport}
              ref={viewportRef}
              data-screen={activeScreen.id}
            >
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
                      active ? (
                        <MobileSyncStage
                          copy={copy.mobileBridge}
                          recordingTheme={recordingTheme}
                        />
                      ) : null
                    ) : (
                      <>
                        <img
                          src={stillOf(screen.id, "light")}
                          alt={screen.imageAlt}
                          width={2560}
                          height={1440}
                          loading={active ? "eager" : "lazy"}
                          decoding={active ? "sync" : "async"}
                          className={styles.imgLight}
                        />
                        <img
                          src={stillOf(screen.id, "dark")}
                          alt={screen.imageAlt}
                          width={2560}
                          height={1440}
                          loading={active ? "eager" : "lazy"}
                          decoding={active ? "sync" : "async"}
                          className={styles.imgDark}
                        />
                        {active && recordingTheme && isPhone !== null && (
                          <Recording
                            key={`${recordingTheme}-${isPhone}`}
                            src={(isPhone ? phoneCropOf : recordingOf)(
                              screen.id,
                              recordingTheme,
                            )}
                          />
                        )}
                      </>
                    )}
                  </div>
                );
              })}
            </div>
          </figure>
        </div>

        <div className={styles.rail} role="tablist" aria-label={copy.eyebrow}>
          {copy.screens.map((screen, index) => {
            const active = screen.id === activeScreen.id;
            return (
              <button
                key={screen.id}
                ref={(el) => {
                  tabRefs.current[screen.id] = el;
                }}
                type="button"
                role="tab"
                id={`preview-tab-${screen.id}`}
                aria-selected={active}
                aria-controls="preview-panel"
                tabIndex={active ? 0 : -1}
                className={styles.railTab}
                data-active={active}
                onClick={() => setActiveId(screen.id)}
                onKeyDown={(event) => handleTabKeyDown(event, index)}
              >
                <span className={styles.railIndex}>{screen.index}</span>
                <span className={styles.railTitle}>{screen.title}</span>
              </button>
            );
          })}
        </div>

        <div className={styles.caption} key={activeScreen.id}>
          <p className={styles.captionText}>{activeScreen.description}</p>
          <Link
            href={localePath(activeScreen.href, locale)}
            className={styles.captionLink}
          >
            <span>{activeScreen.linkLabel}</span>
            <span aria-hidden="true">↗</span>
          </Link>
        </div>
      </div>
    </section>
  );
}
