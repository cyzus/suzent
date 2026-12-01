"use client";
import { useState, useEffect, useRef, type ReactNode } from "react";
import clsx from "clsx";
import Link from "next/link";
import { useLocale, useTranslator, localePath } from "../locale";
import { SiteNav } from "../site-nav";
import { HeroArt } from "./HeroArt";
import { DotCube, type DotFieldPointer } from "./DotSphere";
import { ProductPreview } from "./ProductPreview";
import { FeatureShowcase } from "./FeatureShowcase";
import styles from "./index.module.css";
import { GOOGLE_PLAY_URL, MS_STORE_URL, useDownloadSource } from "../../lib/download-source";
import { detectDownloadPlatform, type DownloadPlatform } from "../../lib/download-platform";

const UNIX_CMD = `curl -fsSL https://raw.githubusercontent.com/cyzus/suzent/main/scripts/setup.sh | bash`;
const WIN_CMD = `powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/cyzus/suzent/main/scripts/setup.ps1 | iex"`;
// raw.githubusercontent.com is often unreachable from mainland China.
const CN_UNIX_CMD = `curl -fsSL https://cdn.jsdelivr.net/gh/cyzus/suzent@main/scripts/setup.sh | bash`;
const CN_WIN_CMD = `powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://cdn.jsdelivr.net/gh/cyzus/suzent@main/scripts/setup.ps1 | iex"`;
const getFeatureCards = (translate: ReturnType<typeof useTranslator>) => [
  {
    key: "models",
    arcana: translate({
      id: "homepage.features.modelAgnostic.arcana",
      message: "I · SOVEREIGN MIND",
    }),
    sigil: "⊕",
    title: translate({
      id: "homepage.features.modelAgnostic.title",
      message: "Choose the Model. Keep the Self.",
    }),
    desc: translate({
      id: "homepage.features.modelAgnostic.desc",
      message:
        "Models are replaceable engines. Identity, memory, skills, and workspace remain yours when the provider changes.",
    }),
    formula: "model ≠ identity",
  },
  {
    key: "rules",
    arcana: translate({
      id: "homepage.features.private.arcana",
      message: "II · SOVEREIGN AUTHORITY",
    }),
    sigil: "□",
    title: translate({
      id: "homepage.features.private.title",
      message: "Your Agent, Under Your Law",
    }),
    desc: translate({
      id: "homepage.features.private.desc",
      message:
        "Permissions, scoped rules, sandbox boundaries, and an inspectable activity trail keep every action under your authority.",
    }),
    formula: "action ⊆ your law",
  },
  {
    key: "keys",
    arcana: translate({
      id: "homepage.features.automation.arcana",
      message: "III · SOVEREIGN VESSEL",
    }),
    sigil: "◇",
    title: translate({
      id: "homepage.features.automation.title",
      message: "Run Where You Hold the Keys",
    }),
    desc: translate({
      id: "homepage.features.automation.desc",
      message:
        "Control the runtime, isolate project workspaces, mount your own folders, and extend the agent only to approved devices.",
    }),
    formula: "runtime ∈ your domain",
  },
  {
    key: "surfaces",
    arcana: translate({
      id: "homepage.features.crossPlatform.arcana",
      message: "IV · SOVEREIGN CONTINUITY",
    }),
    sigil: "△",
    title: translate({
      id: "homepage.features.crossPlatform.title",
      message: "Outlive Any Platform",
    }),
    desc: translate({
      id: "homepage.features.crossPlatform.desc",
      message:
        "Move memory, skills, and configuration while credentials stay local. Models and machines can change; your agent remains.",
    }),
    formula: "self > platform",
  },
];

// ─── Utilities ────────────────────────────────────────────────────────────────

function CopyButton({ text }: { text: string }): ReactNode {
  const translate = useTranslator();
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
    },
    [],
  );
  const copy = async (): Promise<void> => {
    if (timeoutRef.current) clearTimeout(timeoutRef.current);
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setFailed(false);
    } catch {
      setFailed(true);
    }
    timeoutRef.current = setTimeout(() => {
      setCopied(false);
      setFailed(false);
    }, 2000);
  };
  return (
    <button
      className={clsx(styles.copyBtn, copied && styles.copyBtnDone)}
      onClick={copy}
    >
      {failed
        ? translate({ id: "homepage.copy.failed", message: "COPY FAILED" })
        : copied
          ? translate({ id: "homepage.copy.sealed", message: "SEALED" })
          : translate({ id: "homepage.copy.copy", message: "COPY" })}
    </button>
  );
}

function ScrambleTitle({ text }: { text: string }): ReactNode {
  const [displayText, setDisplayText] = useState(text);
  const intervalRef = useRef<number | null>(null);
  const CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ◈⊕⊗◆▲✦—+*";

  useEffect(
    () => () => {
      if (intervalRef.current) window.clearInterval(intervalRef.current);
    },
    [],
  );

  const handleMouseEnter = (): void => {
    let frame = 0;
    const resolved = new Set<number>();
    if (intervalRef.current) window.clearInterval(intervalRef.current);

    intervalRef.current = window.setInterval(() => {
      if (frame > 10 && frame % 3 === 0) {
        const pool = text
          .split("")
          .map((_, i) => i)
          .filter((i) => !resolved.has(i));
        if (pool.length)
          resolved.add(pool[Math.floor(Math.random() * pool.length)]);
      }
      if (resolved.size >= text.length) {
        setDisplayText(text);
        window.clearInterval(intervalRef.current!);
      } else {
        setDisplayText(
          text
            .split("")
            .map((_, i) =>
              resolved.has(i)
                ? text[i]
                : CHARS[Math.floor(Math.random() * CHARS.length)],
            )
            .join(""),
        );
      }
      frame++;
    }, 30);
  };

  return (
    <span
      className={styles.heroTitleInner}
      data-text={text}
      aria-label={text}
      onMouseEnter={handleMouseEnter}
    >
      {text.split("").map((character, index) => (
        <span className={styles.titleCell} key={index} aria-hidden="true">
          <span className={styles.titleMeasure}>{character}</span>
          <span className={styles.titleGlyph}>{displayText[index]}</span>
        </span>
      ))}
    </span>
  );
}

type InstallerOS = DownloadPlatform | "linux-deb";

function OSIcon({ os }: { os: InstallerOS }): ReactNode {
  return (
    <svg
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="currentColor"
      aria-hidden="true"
    >
      {os === "windows" ? (
        <path d="M2 4l9-1.2v8.3H2zm10-1.4L22 1v10.1H12zM2 12h9v8.3L2 19zm10 0h10v11l-10-1.6z" />
      ) : os === "macos" || os === "ios" ? (
        <path d="M16.7 1c.2 1.5-.5 3-1.4 4-.9 1-2.4 1.6-3.8 1.5-.2-1.5.5-3 1.4-4C13.9 1.5 15.5 1 16.7 1zM20.8 17.2c-.5 1.2-.8 1.8-1.5 2.8-1 1.4-2.4 3-4.1 3-1.5 0-1.9-1-4-1s-2.5 1-4 1c-1.7 0-3-1.5-4-3C.4 15.8 1 9.7 5.3 7.5c1.5-.8 3.1-.8 4.6-.2 1.1.4 1.8.5 2.5.5s1.7-.4 3-.7c1.6-.3 3.4.3 4.6 1.7-4 2.2-3.4 6.9.8 8.4z" />
      ) : os === "android" ? (
        <path d="M11 3h2v11l4-4 1.4 1.4L12 18l-6.4-6.6L7 10l4 4zM4 20h16v2H4z" />
      ) : (
        <>
          <path d="M8 9c-1-6 1-8 4-8s5 2 4 8l3 8-3 4H8l-3-4z" />
          <ellipse cx="12" cy="15" rx="4" ry="5" fill="var(--h-bg)" />
          <circle cx="10" cy="7" r="1" fill="var(--h-bg)" />
          <circle cx="14" cy="7" r="1" fill="var(--h-bg)" />
          <path d="m10 9 2 2 2-2zM4 20l5-1v3H3zm11-1 5 1 1 2h-6z" />
        </>
      )}
    </svg>
  );
}

function ResolvingLabel({
  label,
  detecting,
}: {
  label: string;
  detecting: boolean;
}): ReactNode {
  const runes = ["◈", "⊕", "⟁", "⊗", "⌁", "◆"];
  return (
    <span className={styles.resolvingLabel} aria-label={label}>
      {Array.from(label).map((letter, index) => (
        <span className={styles.resolveCell} key={index} aria-hidden="true">
          <span className={styles.resolveMeasure}>
            {letter === " " ? "\u00a0" : letter}
          </span>
          <span
            className={styles.resolveTrack}
            data-resolving={detecting}
            style={{ animationDelay: `${index * 13}ms` }}
          >
            {[0, 1, 2].map((step) => (
              <span key={step}>
                {letter === " "
                  ? "\u00a0"
                  : runes[(index + step) % runes.length]}
              </span>
            ))}
            <span>{letter === " " ? "\u00a0" : letter}</span>
          </span>
        </span>
      ))}
    </span>
  );
}

function InstallerDownloads(): ReactNode {
  const t = useTranslator();
  const locale = useLocale();
  const [os, setOS] = useState<InstallerOS | null>(null);
  const [detecting, setDetecting] = useState(true);
  const [terminalOS, setTerminalOS] = useState<"unix" | "windows" | null>(null);
  const { china, desktopRelease } = useDownloadSource();
  useEffect(() => {
    const revealTerminal = (): void => {
      if (window.location.hash === "#terminal") {
        document.querySelector<HTMLDetailsElement>("#terminal")?.setAttribute("open", "");
      }
    };
    revealTerminal();
    window.addEventListener("hashchange", revealTerminal);
    return () => window.removeEventListener("hashchange", revealTerminal);
  }, []);
  useEffect(() => {
    setOS(detectDownloadPlatform(
      navigator.userAgent,
      navigator.platform,
      navigator.maxTouchPoints,
    ));
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setDetecting(false);
      return;
    }
    // Keep the action disabled until the glyphs have settled into its label.
    let timer: number | undefined;
    const frame = window.requestAnimationFrame(() => {
      timer = window.setTimeout(() => setDetecting(false), 1400);
    });
    return () => {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, []);
  const activeTerminal = terminalOS ?? (os === "windows" ? "windows" : "unix");
  const cmd =
    activeTerminal === "windows"
      ? china
        ? CN_WIN_CMD
        : WIN_CMD
      : china
        ? CN_UNIX_CMD
        : UNIX_CMD;
  const primaryUrl = os === "ios"
    ? "/download/ios/"
    : os === "android"
      ? (china ? "/download/android/" : GOOGLE_PLAY_URL)
      : os === "windows"
        ? MS_STORE_URL
        : os === "macos"
          ? desktopRelease.urls.macos
          : os === "linux-deb"
            ? desktopRelease.urls["linux-deb"]
            : desktopRelease.urls["linux-appimage"];
  const primaryLabel = os === "ios"
    ? t({ id: "homepage.download.appStore", message: "Download on the App Store" })
    : os === "android"
      ? china
        ? t({ id: "homepage.download.androidPrimary", message: "Download Android APK" })
        : t({ id: "homepage.download.googlePlay", message: "Get it on Google Play" })
      : os === "windows"
        ? t({ id: "homepage.download.microsoftStore", message: "Microsoft Store" })
        : os === "macos"
          ? t({ id: "homepage.download.for.macos", message: "Download for macOS" })
          : os === "linux-deb"
            ? t({ id: "homepage.download.for.linux-deb", message: "Download Linux .deb" })
            : t({ id: "homepage.download.for.linux", message: "Download Linux AppImage" });
  return (
    <section
      id="download"
      className={styles.installCompact}
      aria-label={t({
        id: "homepage.download.button",
        message: "Download installer",
      })}
    >
      <div
        className={styles.downloadBand}
        aria-busy={detecting}
        data-loading={detecting}
        data-platform={os ?? "unknown"}
      >
        <div className={styles.downloadControls}>
          {os ? (
            <a
              className={styles.downloadPrimary}
              href={detecting ? undefined : primaryUrl}
              aria-disabled={detecting}
              tabIndex={detecting ? -1 : undefined}
            >
              <OSIcon os={os} />
              <ResolvingLabel
                detecting={detecting}
                label={primaryLabel}
              />
            </a>
          ) : (
            <span className={styles.platformPrompt}>
              {t({
                id: "homepage.download.desktop",
                message: "Choose your desktop platform",
              })}
            </span>
          )}
          <select
            className={styles.systemSelect}
            aria-label={t({
              id: "homepage.download.system",
              message: "Operating system",
            })}
            value={os ?? ""}
            onChange={(e) => {
              setOS(e.target.value as InstallerOS);
            }}
          >
            <option value="" disabled>
              {t({
                id: "homepage.download.choose",
                message: "CHOOSE YOUR SYSTEM",
              })}
            </option>
            <option value="ios">iOS · App Store</option>
            <option value="android">Android · Google Play</option>
            <option value="macos">macOS · Apple Silicon (M1+)</option>
            <option value="windows">Windows · x86_64</option>
            <option value="linux">Linux · AppImage (x86_64)</option>
            <option value="linux-deb">Linux · .deb (x86_64)</option>
          </select>
        </div>
      </div>
      <div className={styles.mobileDownloads}>
        <Link href={localePath("/downloads", locale)}>
          {t({ id: "homepage.download.all", message: "All downloads & installation options" })} ↗
        </Link>
      </div>
      <details id="terminal" className={styles.terminalAlternative}>
        <summary>
          {t({ id: "homepage.download.commandLine", message: "Install with the command line" })}
        </summary>
        <div className={styles.terminalHeader}>
          <p className={styles.terminalLabel}>
            {t({
              id: "homepage.download.terminalLabel",
              message: "Terminal",
            })}
          </p>
          <div
            className={styles.terminalSwitch}
            data-system={activeTerminal}
            role="group"
            aria-label={t({
              id: "homepage.download.system",
              message: "Operating system",
            })}
          >
            <button
              type="button"
              aria-pressed={activeTerminal === "unix"}
              onClick={() => setTerminalOS("unix")}
            >
              macOS / Linux
            </button>
            <button
              type="button"
              aria-pressed={activeTerminal === "windows"}
              onClick={() => setTerminalOS("windows")}
            >
              Windows
            </button>
          </div>
        </div>
        <div className={styles.cmdRow}>
          <pre className={styles.cmdText}>{cmd}</pre>
          <CopyButton text={cmd} />
        </div>
        <div className={styles.cmdRow}>
          <pre className={styles.cmdText}>suzent start</pre>
          <CopyButton text="suzent start" />
        </div>
      </details>
    </section>
  );
}

// ─── Hero ─────────────────────────────────────────────────────────────────────

function HomepageHeader(): ReactNode {
  const locale = useLocale();
  const translate = useTranslator();
  const [orbPointer, setOrbPointer] = useState<DotFieldPointer>({
    x: 0,
    y: 0,
    active: false,
  });
  const heroOrbRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function updateOrbPointer(
      clientX: number,
      clientY: number,
      active: boolean,
    ) {
      if (!heroOrbRef.current) return;

      const rect = heroOrbRef.current.getBoundingClientRect();
      const centerX = rect.left + rect.width / 2;
      const centerY = rect.top + rect.height / 2;
      const maxDistance = Math.max(rect.width, rect.height) * 0.95;
      const x = (clientX - centerX) / maxDistance;
      const y = (clientY - centerY) / maxDistance;

      setOrbPointer({
        x: Math.max(-1, Math.min(1, x)),
        y: Math.max(-1, Math.min(1, y)),
        active,
      });
    }

    function handlePointerMove(event: PointerEvent) {
      updateOrbPointer(event.clientX, event.clientY, true);
    }

    function handlePointerLeave(event: PointerEvent) {
      updateOrbPointer(event.clientX, event.clientY, false);
    }

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerleave", handlePointerLeave);

    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerleave", handlePointerLeave);
    };
  }, []);

  return (
    <header className={styles.heroBanner}>
      <div className={styles.heroInner}>
        <div className={styles.heroCopy}>
          <div className={styles.heroTitleArea}>
            <h1 className={styles.heroTitleBox}>
              <ScrambleTitle text={"SUZENT"} />
            </h1>
            <p className={styles.heroSubtitle}>
              {translate({
                id: "homepage.hero.kicker",
                message: "THE SOVEREIGN AI AGENT",
              })}
            </p>
          </div>

          <p className={styles.heroTagline}>
            {translate({
              id: "homepage.hero.description",
              message: "Your agent. Beyond any model.",
            })}
          </p>
          <InstallerDownloads />
        </div>
        <div className={styles.heroOrb} ref={heroOrbRef}>
          <DotCube pointer={orbPointer} />
          <HeroArt pointer={orbPointer} />
        </div>
      </div>
    </header>
  );
}

// ─── Page ─────────────────────────────────────────────────────────────────────

export default function Home(): ReactNode {
  const locale = useLocale();
  const translate = useTranslator();
  const FEATURE_CARDS = getFeatureCards(translate);
  return (
    <div className="landing">
      <SiteNav />
      <HomepageHeader />

      <main>
        <ProductPreview />
        <FeatureShowcase />
        <section
          id="sovereignty"
          className={styles.featuresSection}
          aria-labelledby="sovereignty-heading"
        >
          <div className={styles.sectionContainer}>
            <div className={styles.sovereigntyHeader}>
              <div className={styles.sovereigntyHeaderText}>
                <span className={styles.sovereigntyEyebrow}>
                  {locale === "zh-Hans" ? "主权原则" : "SOVEREIGNTY PROTOCOL"}
                </span>
                <h2
                  id="sovereignty-heading"
                  className={styles.sovereigntyHeading}
                >
                  {translate({
                    id: "homepage.features.label",
                    message: "What makes an agent sovereign?",
                  })}
                </h2>
              </div>
              <Link
                href={localePath("/sovereign", locale)}
                className={styles.sovereigntyLink}
              >
                {translate({
                  id: "homepage.explore.sovereign",
                  message: "Read the sovereignty protocol ↗",
                })}
              </Link>
            </div>
            <div className={styles.grid}>
              {FEATURE_CARDS.map(({ key, arcana, sigil, title, desc, formula }) => (
                <article key={key} className={styles.featureCard}>
                  <div className={styles.featureCardTop}>
                    <div className={styles.featureArcana}>{arcana}</div>
                    <div className={styles.featureSigil} aria-hidden="true">
                      {sigil}
                    </div>
                  </div>
                  <div className={styles.featurePlate} aria-hidden="true">
                    <img
                      src={`/img/landing/sovereignty-${key}-light.webp`}
                      alt=""
                      width={960}
                      height={480}
                      loading="lazy"
                      decoding="async"
                      className={styles.featurePlateLight}
                    />
                    <img
                      src={`/img/landing/sovereignty-${key}-dark.webp`}
                      alt=""
                      width={960}
                      height={480}
                      loading="lazy"
                      decoding="async"
                      className={styles.featurePlateDark}
                    />
                  </div>
                  <h3 className={styles.featureTitle}>{title}</h3>
                  <p className={styles.featureDesc}>{desc}</p>
                  <div className={styles.featureFormula}>{formula}</div>
                </article>
              ))}
            </div>
          </div>
        </section>
        <section
          className={styles.openSourceSection}
          aria-labelledby="open-source-title"
        >
          <div className={styles.openSourceBlock}>
            <div className={styles.openSourceContent}>
              <span className={styles.openSourceEyebrow}>Apache 2.0</span>
              <h2 id="open-source-title">
                <span>
                  {translate({
                    id: "homepage.openSource.free",
                    message: "100% free.",
                  })}
                </span>
                <span>
                  {translate({
                    id: "homepage.openSource.open",
                    message: "Fully open source.",
                  })}
                </span>
              </h2>
              <p>
                {translate({
                  id: "homepage.openSource.description",
                  message:
                    "Sovereignty starts with ownership. Your agent, your data, your choice of model—on your terms.",
                })}
              </p>
              <div className={styles.openSourceActions}>
                <a
                  href="https://github.com/cyzus/suzent"
                  className={styles.openSourcePrimary}
                >
                  {translate({
                    id: "homepage.openSource.action",
                    message: "Explore the source",
                  })}
                  <span aria-hidden="true">↗</span>
                </a>
                <Link
                  href={localePath("/docs/getting-started/intro", locale)}
                  className={styles.openSourceLink}
                >
                  {translate({
                    id: "homepage.explore.docs",
                    message: "Explore the documentation ↗",
                  })}
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className={styles.homeFooter}>
        <div className={styles.homeFooterInner}>
          <span className={styles.homeFooterBrand}>
            © 2026 SUZENT · APACHE 2.0
          </span>
          <div className={styles.homeFooterLinks}>
            <Link href={localePath("/docs/getting-started/intro", locale)}>
              {locale === "zh-Hans" ? "文档" : "Docs"}
            </Link>
            <Link href={localePath("/blog", locale)}>
              {locale === "zh-Hans" ? "博客" : "Blog"}
            </Link>
            <Link href={localePath("/sovereign", locale)}>
              {locale === "zh-Hans" ? "主权宣言" : "Manifesto"}
            </Link>
            <Link href={localePath("/downloads", locale)}>
              {locale === "zh-Hans" ? "下载" : "Downloads"}
            </Link>
            <Link href={localePath("/privacy", locale)}>
              {translate({ id: "home.privacy", message: "Privacy" })}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
