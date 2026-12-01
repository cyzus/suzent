"use client";
import { useEffect, useState } from "react";
import downloads from "../../content/downloads.json";
import {
  buildDesktopReleaseFromTag,
  FALLBACK_DESKTOP_RELEASE,
  GITHUB_RELEASES_API,
  GITHUB_RELEASES_LATEST_PAGE,
  GITHUB_RELEASES_PAGE,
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
export const MIRROR_RELEASES = "https://registry.npmmirror.com/-/binary/suzent";
const RELEASE_TAG = /^v(\d+)\.(\d+)\.(\d+)$/;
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

function newestMirroredTag(entries: unknown): string | null {
  if (!Array.isArray(entries)) return null;
  const versions = entries
    .map((entry) =>
      String((entry as { name?: unknown })?.name ?? "").replace(/\/$/, ""),
    )
    .filter((tag) => RELEASE_TAG.test(tag))
    .map((tag) => ({ tag, parts: tag.slice(1).split(".").map(Number) }));
  versions.sort(
    (a, b) =>
      b.parts[0] - a.parts[0] ||
      b.parts[1] - a.parts[1] ||
      b.parts[2] - a.parts[2],
  );
  return versions[0]?.tag ?? null;
}

function mirroredAssetNames(entries: unknown): ReadonlySet<string> | null {
  if (!Array.isArray(entries)) return null;
  const names = new Set<string>();
  for (const entry of entries) {
    const name = String((entry as { name?: unknown })?.name ?? "");
    if (name && !name.endsWith("/")) names.add(name);
  }
  return names.size > 0 ? names : null;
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
 * mainland China networks for mirror selection.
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
      if (!(await reachable(`${MIRROR_RELEASES}/`, 4000))) return;
      let mirrorTag: string | null = null;
      let mirroredRelease: DesktopRelease | null = null;
      try {
        const response = await fetch(`${MIRROR_RELEASES}/`, {
          cache: "no-store",
        });
        if (response.ok) mirrorTag = newestMirroredTag(await response.json());
        if (mirrorTag) {
          const listing = await fetch(`${MIRROR_RELEASES}/${mirrorTag}/`, {
            cache: "no-store",
          });
          if (listing.ok) {
            const names = mirroredAssetNames(await listing.json());
            if (names) {
              const candidate = buildDesktopReleaseFromTag(
                mirrorTag,
                `${MIRROR_RELEASES}/${mirrorTag}`,
                names,
              );
              const hasAnyElectronAsset = Object.values(candidate.urls).some(
                (url) => url !== GITHUB_RELEASES_LATEST_PAGE,
              );
              if (hasAnyElectronAsset) mirroredRelease = candidate;
            }
          }
        }
      } catch {
        // Not mirrored yet, or the listing is not readable cross-origin.
      }
      if (!cancelled) {
        if (mirroredRelease) appliedMirror = true;
        setState((prev) => ({
          china: true,
          mirrorTag,
          desktopRelease: mirroredRelease ?? prev.desktopRelease,
        }));
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  return state;
}
