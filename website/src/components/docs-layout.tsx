import type { ReactNode } from "react";
import Link from "next/link";
import { DocsLayout } from "fumadocs-ui/layouts/docs";
import type { Node } from "fumadocs-core/page-tree";
import { pages } from "@/lib/content";
import { localePath, type Locale } from "@/lib/locales";
import { messages } from "@/lib/messages";
import { Search } from "./search";

function GitHubIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" />
    </svg>
  );
}

function DiscordIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z" />
    </svg>
  );
}

function DownloadIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}

function ManifestoIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M15 12h-5" />
      <path d="M15 8h-5" />
      <path d="M19 17V5a2 2 0 0 0-2-2H4" />
      <path d="M8 21h12a2 2 0 0 0 2-2v-1a1 1 0 0 0-1-1H11a1 1 0 0 0-1 1v1a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v2a1 1 0 0 0 1 1h3" />
    </svg>
  );
}

export function DocumentationLayout({
  children,
  locale,
  currentUrl,
}: {
  children: ReactNode;
  locale: Locale;
  currentUrl: string;
}) {
  const text = messages(locale);
  const docs = pages.filter((p) => p.locale === locale && p.kind === "doc");
  const categories = pages.filter(
    (p) => p.locale === locale && p.kind === "category",
  );
  function childrenOf(directory: string): Node[] {
    const folderNodes = categories
      .filter(
        (p) => p.directory?.split("/").slice(0, -1).join("/") === directory,
      )
      .map((category) => ({
        position: category.position ?? 999,
        node: {
          type: "folder" as const,
          name: category.title,
          ...(category.collapsed ? { defaultOpen: false } : {}),
          index: {
            type: "page" as const,
            name: category.title,
            url: category.url,
          },
          children: childrenOf(category.directory!),
        },
      }));
    const docNodes = docs
      .filter(
        (p) => p.relative?.split("/").slice(0, -1).join("/") === directory,
      )
      .map((page) => ({
        position: page.position ?? 999,
        node: { type: "page" as const, name: page.title, url: page.url },
      }));
    return [...folderNodes, ...docNodes]
      .sort(
        (a, b) =>
          a.position - b.position ||
          String(a.node.name).localeCompare(String(b.node.name)),
      )
      .map((item) => item.node);
  }
  return (
    <DocsLayout
      tree={{ name: text.docs, children: childrenOf("") }}
      nav={{
        title: (
          <span className="brand">
            <img src="/img/logo.svg" width={26} height={26} alt="" />
            SUZENT <small>/ {text.docs}</small>
          </span>
        ),
        url: localePath("/", locale),
      }}
      links={[
        {
          type: "icon",
          label: "GitHub",
          text: "GitHub",
          url: "https://github.com/cyzus/suzent",
          external: true,
          icon: (
            <span className="sidebar-icon-btn" title="GitHub">
              <GitHubIcon />
            </span>
          ),
        },
        {
          type: "icon",
          label: "Discord",
          text: "Discord",
          url: "https://discord.gg/MkBDDbwPBK",
          external: true,
          icon: (
            <span className="sidebar-icon-btn" title="Discord">
              <DiscordIcon />
            </span>
          ),
        },
        {
          type: "icon",
          label: text.downloads,
          text: text.downloads,
          url: localePath("/downloads", locale),
          icon: (
            <span className="sidebar-icon-btn" title={text.downloads}>
              <DownloadIcon />
            </span>
          ),
        },
        {
          type: "icon",
          label: text.manifesto,
          text: text.manifesto,
          url: localePath("/sovereign", locale),
          icon: (
            <span className="sidebar-icon-btn" title={text.manifesto}>
              <ManifestoIcon />
            </span>
          ),
        },
        {
          type: "icon",
          label: text.language,
          text: locale === "en" ? "中文" : "EN",
          url: localePath(currentUrl, locale === "en" ? "zh-Hans" : "en"),
          active: "none",
          icon: (
            <span className="sidebar-lang-icon" title={text.language}>
              {locale === "en" ? "中文" : "EN"}
            </span>
          ),
        },
      ]}
      searchToggle={{ enabled: false }}
      sidebar={{
        defaultOpenLevel: 1,
        banner: <Search />,
        footer: (
          <div className="sidebar-note">
            <span className="sidebar-tagline">
              <span className="status-dot" />
              {text.tagline}
            </span>
            <span className="sidebar-footer-links">
              <Link href={localePath("/", locale)}>{text.home}</Link>
              <Link href={localePath("/blog", locale)}>{text.blog}</Link>
            </span>
          </div>
        ),
      }}
    >
      {children}
    </DocsLayout>
  );
}
