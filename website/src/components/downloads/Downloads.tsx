"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { SiteNav } from "../site-nav";
import { useLocale, localePath } from "../locale";
import {
  GITHUB_RELEASES_PAGE,
  useDownloadSource,
} from "../../lib/download-source";
import downloads from "../../../content/downloads.json";
import styles from "./downloads.module.css";

const COPY = {
  en: {
    title: "One agent. Every device.",
    eyebrow: "DOWNLOAD SUZENT",
    intro:
      "Choose your platform. Official stores, standalone desktop packages, and beta releases—all in one place.",
    stable: "Stable release",
    recommended: "Recommended",
    standalone: "Desktop package",
    ios: "Get the stable app, or try upcoming features in the TestFlight beta.",
    windows: "Install from Microsoft Store, or download the standalone x64 installer.",
    mac: "Download the desktop app for Apple Silicon (M1+) Macs. Using an Intel Mac? Install from source via the terminal below.",
    linux: "Download the desktop app for x86_64 Linux as a portable AppImage or a Debian/Ubuntu .deb package.",
    android: "Get the app on Google Play, or install the APK directly.",
    appStore: "Download on the App Store",
    beta: "Join TestFlight · Beta",
    store: "Get from Microsoft Store",
    windowsInstaller: "Download Windows installer · x64 (.exe)",
    macInstaller: "Download for macOS · Apple Silicon (M1+) (.dmg)",
    linuxAppImage: "Download Linux AppImage · x86_64 (.AppImage)",
    linuxDeb: "Download Linux .deb · x86_64 (.deb)",
    googlePlay: "Get it on Google Play",
    apk: "Download Android APK",
    terminal: "Terminal, source & all releases",
    terminalBody:
      "Install from the command line on macOS, Linux, and Windows—including Intel Macs, ARM Linux, servers, and developer checkouts—or browse all releases on GitHub.",
    terminalLink: "Command-line installation",
    guide: "Read the setup guide",
    allReleases: "All releases on GitHub",
  },
  "zh-Hans": {
    title: "一个智能体，随你到每台设备。",
    eyebrow: "下载 SUZENT",
    intro: "选择你的平台。官方商店、独立桌面安装包和测试版，都在这里。",
    stable: "正式版",
    recommended: "推荐",
    standalone: "桌面安装包",
    ios: "下载正式版，或通过 TestFlight 测试版体验新功能。",
    windows: "通过 Microsoft Store 安装，也可以下载独立 x64 安装包。",
    mac: "下载适用于 Apple Silicon (M1+) Mac 的桌面应用。Intel Mac 请通过下方终端命令从源码安装。",
    linux: "下载适用于 x86_64 Linux 的桌面应用，提供便携版 AppImage 与 Debian/Ubuntu 的 .deb 安装包。",
    android: "从 Google Play 安装，或直接下载 APK。",
    appStore: "从 App Store 下载",
    beta: "加入 TestFlight · 测试版",
    store: "从 Microsoft Store 获取",
    windowsInstaller: "下载 Windows 安装包 · x64 (.exe)",
    macInstaller: "下载 macOS 安装包 · Apple Silicon (M1+) (.dmg)",
    linuxAppImage: "下载 Linux AppImage · x86_64 (.AppImage)",
    linuxDeb: "下载 Linux .deb 安装包 · x86_64 (.deb)",
    googlePlay: "从 Google Play 下载",
    apk: "下载 Android APK",
    terminal: "终端、源码安装与历史版本",
    terminalBody:
      "在 macOS、Linux 和 Windows 上通过命令行安装（包括 Intel Mac、ARM Linux、无桌面服务器和源码开发），或在 GitHub 查看全部发布版本。",
    terminalLink: "命令行安装",
    guide: "阅读安装指南",
    allReleases: "查看 GitHub 全部版本",
  },
};

export default function Downloads(): ReactNode {
  const locale = useLocale();
  const copy = COPY[locale];
  const { desktopRelease } = useDownloadSource();
  const platforms = [
    {
      title: "iOS / iPadOS",
      tag: copy.stable,
      description: copy.ios,
      links: [
        { key: "ios-store", label: copy.appStore, href: downloads.appStore },
        { key: "ios-beta", label: copy.beta, href: downloads.testflight },
      ],
    },
    {
      title: "Windows",
      tag: copy.recommended,
      description: copy.windows,
      links: [
        { key: "win-store", label: copy.store, href: downloads.microsoftStore },
        {
          key: "win-setup",
          label: copy.windowsInstaller,
          href: desktopRelease.urls.windows,
        },
      ],
    },
    {
      title: "macOS",
      tag: copy.standalone,
      description: copy.mac,
      links: [
        {
          key: "mac-arm64",
          label: copy.macInstaller,
          href: desktopRelease.urls.macos,
        },
      ],
    },
    {
      title: "Linux",
      tag: copy.standalone,
      description: copy.linux,
      links: [
        {
          key: "linux-appimage",
          label: copy.linuxAppImage,
          href: desktopRelease.urls["linux-appimage"],
        },
        {
          key: "linux-deb",
          label: copy.linuxDeb,
          href: desktopRelease.urls["linux-deb"],
        },
      ],
    },
    {
      title: "Android",
      tag: copy.stable,
      description: copy.android,
      links: [
        { key: "android-play", label: copy.googlePlay, href: downloads.googlePlay },
        { key: "android-apk", label: copy.apk, href: "/download/android/" },
      ],
    },
  ];
  return (
    <>
      <SiteNav />
      <main className={styles.page}>
        <header className={styles.header}>
          <p className={styles.eyebrow}>{copy.eyebrow}</p>
          <h1>{copy.title}</h1>
          <p>{copy.intro}</p>
        </header>
        <div className={styles.grid}>
          {platforms.map((platform) => (
            <section key={platform.title} className={styles.card}>
              <div className={styles.cardHeading}>
                <h2>{platform.title}</h2>
                <span>{platform.tag}</span>
              </div>
              <p>{platform.description}</p>
              <div className={styles.actions}>
                {platform.links.map((link, index) => (
                  <a
                    key={link.key}
                    href={link.href}
                    className={index === 0 ? styles.primary : styles.secondary}
                  >
                    {link.label}
                    <span aria-hidden="true"> ↗</span>
                  </a>
                ))}
              </div>
            </section>
          ))}
          <section className={styles.card}>
            <h2>{copy.terminal}</h2>
            <p>{copy.terminalBody}</p>
            <div className={styles.actions}>
              <Link
                className={styles.secondary}
                href={localePath("/#terminal", locale)}
              >
                {copy.terminalLink} ↗
              </Link>
              <Link
                className={styles.secondary}
                href={localePath("/docs/getting-started/quickstart", locale)}
              >
                {copy.guide} ↗
              </Link>
              <a className={styles.secondary} href={GITHUB_RELEASES_PAGE}>
                {copy.allReleases}
                <span aria-hidden="true"> ↗</span>
              </a>
            </div>
          </section>
        </div>
      </main>
    </>
  );
}
