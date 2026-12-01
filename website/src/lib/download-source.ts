"use client";
import { useEffect, useState } from "react";
import downloads from "../../content/downloads.json";
import {
  FALLBACK_DESKTOP_RELEASE,
  GITHUB_RELEASES_API,
  GITHUB_RELEASES_LATEST_PAGE,
  GITHUB_RELEASES_PAGE,
  parseMirrorDesktopManifest,
  readCachedDesktopRelease,
  resolveLatestDesktopRelease,
  type DesktopDownloadTarget,
  type DesktopRelease,
  type DesktopReleaseUrls,
} from "./desktop-release";

export {
  FALLBACK_DESKTOP_RELEASE,
  GITHUB_RELEASES_API,
  GITHUB_RELEASES_LATEST_PAGE,
  GITHUB_RELEASES_PAGE,
  resolveLatestDesktopRelease,
  type DesktopDownloadTarget,
  type DesktopRelease,
  type DesktopReleaseUrls,
};

export const GITHUB_LATEST =
  "https://github.com/cyzus/suzent/releases/latest/download";
export const MIRROR_RELEASES = "https://dl.suzent.com/desktop";
export const MS_STORE_URL = downloads.microsoftStore;
export const GOOGLE_PLAY_URL = downloads.googlePlay;

async function reachable(url: string, ms: number): Promise<boolean> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), ms);
  try {
    // An opaque response still proves the host answered.
    await fetch(url, {
      mode: "no-cors",
      cache: "no-store",
      signal: controller.signal,
    });
    return true;
  } catch {
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

async function fetchMirrorManifest(ms: number): Promise<DesktopRelease | null> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), ms);
  try {
    const response = await fetch(`${MIRROR_RELEASES}/latest.json`, {
      cache: "no-store",
      signal: controller.signal,
    });
    if (!response.ok) return null;
    return parseMirrorDesktopManifest(await response.json(), MIRROR_RELEASES);
  } catch {
    return null;
  } finally {
    window.clearTimeout(timer);
  }
}

export interface DownloadSourceState {
  china: boolean;
  mirrorTag: string | null;
  desktopRelease: DesktopRelease;
}

/**
 * Resolves the latest Electron desktop release at runtime (cached in
 * sessionStorage to stay well within GitHub's 60 req/hr unauthenticated limit,
 * with automatic fallback to the GitHub Releases page on failure) and detects
 * mainland China networks for Cloudflare R2 mirror selection.
 *
 * Initial render always uses FALLBACK_DESKTOP_RELEASE so static-export HTML
 * and client hydration match cleanly with no SSR errors or layout flicker.
 */
export function useDownloadSource(): DownloadSourceState {
  const [state, setState] = useState<DownloadSourceState>({
    china: false,
    mirrorTag: null,
    desktopRelease: FALLBACK_DESKTOP_RELEASE,
  });

  useEffect(() => {
    let cancelled = false;
    let appliedMirror = false;

    const cached = readCachedDesktopRelease();
    if (cached) {
      setState((prev) => ({ ...prev, desktopRelease: cached }));
    } else {
      void resolveLatestDesktopRelease().then((release) => {
        if (!cancelled && !appliedMirror) {
          setState((prev) => ({ ...prev, desktopRelease: release }));
        }
      });
    }

    void (async () => {
      if (await reachable("https://www.google.com/generate_204", 4000)) return;
      const mirroredRelease = await fetchMirrorManifest(5000);
      const mirrorReachable =
        mirroredRelease !== null ||
        (await reachable("https://registry.npmmirror.com/", 4000));
      if (!mirrorReachable || cancelled) return;
      if (mirroredRelease) appliedMirror = true;
      setState((prev) => ({
        china: true,
        mirrorTag: mirroredRelease?.tag ?? null,
        desktopRelease: mirroredRelease ?? prev.desktopRelease,
      }));
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  return state;
}
