export const GITHUB_REPO = "cyzus/suzent";
export const GITHUB_RELEASES_PAGE = `https://github.com/${GITHUB_REPO}/releases`;
export const GITHUB_RELEASES_LATEST_PAGE = `${GITHUB_RELEASES_PAGE}/latest`;
export const GITHUB_RELEASES_API = `https://api.github.com/repos/${GITHUB_REPO}/releases/latest`;
export const DESKTOP_RELEASE_CACHE_KEY = "suzent:latest-desktop-release:v1";

export const CACHE_TTL_MS = 30 * 60 * 1000;
export const ERROR_BACKOFF_MS = 60 * 1000;
export const MIN_RATE_LIMIT_BACKOFF_MS = 60 * 1000;
export const MAX_RATE_LIMIT_BACKOFF_MS = 15 * 60 * 1000;
export const FETCH_TIMEOUT_MS = 5000;

const RELEASE_TAG = /^v(\d+\.\d+\.\d+)$/;

export type DesktopDownloadTarget =
  | "windows"
  | "macos"
  | "linux-appimage"
  | "linux-deb";

export type DesktopReleaseUrls = Record<DesktopDownloadTarget, string>;

export interface DesktopRelease {
  tag: string | null;
  version: string | null;
  urls: DesktopReleaseUrls;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

export interface FetchResponseLike {
  ok: boolean;
  status: number;
  headers?: { get(name: string): string | null };
  json(): Promise<unknown>;
}

export type FetchLike = (
  input: string,
  init?: RequestInit,
) => Promise<FetchResponseLike>;

interface CachedDesktopRelease {
  release: DesktopRelease;
  expiresAt: number;
}

const TARGETS: readonly DesktopDownloadTarget[] = [
  "windows",
  "macos",
  "linux-appimage",
  "linux-deb",
];

export const FALLBACK_DESKTOP_RELEASE: DesktopRelease = {
  tag: null,
  version: null,
  urls: {
    windows: GITHUB_RELEASES_LATEST_PAGE,
    macos: GITHUB_RELEASES_LATEST_PAGE,
    "linux-appimage": GITHUB_RELEASES_LATEST_PAGE,
    "linux-deb": GITHUB_RELEASES_LATEST_PAGE,
  },
};

export function electronAssetName(
  target: DesktopDownloadTarget,
  version: string,
): string {
  switch (target) {
    case "windows":
      return `Suzent-Setup-${version}-win-x64.exe`;
    case "macos":
      return `Suzent-${version}-mac-arm64.dmg`;
    case "linux-appimage":
      return `Suzent-${version}-linux-x86_64.AppImage`;
    case "linux-deb":
      return `Suzent-${version}-linux-amd64.deb`;
  }
}

export function buildDesktopReleaseFromTag(
  tag: string,
  baseUrl: string,
  availableAssetNames?: ReadonlySet<string>,
): DesktopRelease {
  const match = RELEASE_TAG.exec(tag);
  if (!match) return FALLBACK_DESKTOP_RELEASE;
  const version = match[1];
  const prefix = baseUrl.replace(/\/+$/, "");
  const urls = { ...FALLBACK_DESKTOP_RELEASE.urls };
  for (const target of TARGETS) {
    const name = electronAssetName(target, version);
    if (!availableAssetNames || availableAssetNames.has(name)) {
      urls[target] = `${prefix}/${name}`;
    }
  }
  return { tag, version, urls };
}

export function parseMirrorDesktopManifest(
  payload: unknown,
  baseUrl: string,
): DesktopRelease | null {
  if (!payload || typeof payload !== "object") return null;
  const record = payload as { tag?: unknown; assets?: unknown };
  const tag = typeof record.tag === "string" ? record.tag.trim() : "";
  if (!RELEASE_TAG.test(tag)) return null;
  if (!Array.isArray(record.assets)) return null;
  const names = new Set<string>();
  for (const item of record.assets) {
    if (typeof item === "string" && item && !item.includes("/")) {
      names.add(item);
    }
  }
  if (names.size === 0) return null;
  const candidate = buildDesktopReleaseFromTag(tag, baseUrl, names);
  const hasAnyAsset = Object.values(candidate.urls).some(
    (url) => url !== GITHUB_RELEASES_LATEST_PAGE,
  );
  return hasAnyAsset ? candidate : null;
}

export function parseLatestDesktopRelease(payload: unknown): DesktopRelease {
  if (!payload || typeof payload !== "object") return FALLBACK_DESKTOP_RELEASE;
  const record = payload as {
    tag_name?: unknown;
    draft?: unknown;
    prerelease?: unknown;
    assets?: unknown;
  };
  if (record.draft === true || record.prerelease === true) {
    return FALLBACK_DESKTOP_RELEASE;
  }
  const tag = typeof record.tag_name === "string" ? record.tag_name.trim() : "";
  const match = RELEASE_TAG.exec(tag);
  if (!match) return FALLBACK_DESKTOP_RELEASE;

  const version = match[1];
  const expectedPrefix = `https://github.com/${GITHUB_REPO}/releases/download/${tag}/`;
  const urls = { ...FALLBACK_DESKTOP_RELEASE.urls };

  if (Array.isArray(record.assets)) {
    const byName = new Map<string, string>();
    for (const item of record.assets) {
      if (!item || typeof item !== "object") continue;
      const asset = item as {
        name?: unknown;
        state?: unknown;
        size?: unknown;
        browser_download_url?: unknown;
      };
      if (typeof asset.name !== "string") continue;
      if (asset.state !== undefined && asset.state !== "uploaded") continue;
      if (typeof asset.size === "number" && asset.size <= 0) continue;
      const url =
        typeof asset.browser_download_url === "string"
          ? asset.browser_download_url
          : `${expectedPrefix}${asset.name}`;
      if (!url.startsWith(expectedPrefix)) continue;
      byName.set(asset.name, url);
    }
    for (const target of TARGETS) {
      const name = electronAssetName(target, version);
      const found = byName.get(name);
      if (found) urls[target] = found;
    }
  } else {
    for (const target of TARGETS) {
      urls[target] = `${expectedPrefix}${electronAssetName(target, version)}`;
    }
  }

  return { tag, version, urls };
}

function isDesktopRelease(value: unknown): value is DesktopRelease {
  if (!value || typeof value !== "object") return false;
  const record = value as {
    tag?: unknown;
    version?: unknown;
    urls?: unknown;
  };
  if (record.tag !== null && typeof record.tag !== "string") return false;
  if (record.version !== null && typeof record.version !== "string") return false;
  if (!record.urls || typeof record.urls !== "object") return false;
  const urls = record.urls as Record<string, unknown>;
  return TARGETS.every(
    (target) =>
      typeof urls[target] === "string" &&
      urls[target].startsWith("https://"),
  );
}

function defaultSessionStorage(): StorageLike | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function readCachedDesktopReleaseEntry(
  storage: StorageLike | null = defaultSessionStorage(),
  now: number = Date.now(),
): CachedDesktopRelease | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(DESKTOP_RELEASE_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<CachedDesktopRelease>;
    if (
      typeof parsed.expiresAt !== "number" ||
      parsed.expiresAt <= now ||
      !isDesktopRelease(parsed.release)
    ) {
      return null;
    }
    return { release: parsed.release, expiresAt: parsed.expiresAt };
  } catch {
    return null;
  }
}

export function readCachedDesktopRelease(
  storage: StorageLike | null = defaultSessionStorage(),
  now: number = Date.now(),
): DesktopRelease | null {
  return readCachedDesktopReleaseEntry(storage, now)?.release ?? null;
}

export function writeCachedDesktopRelease(
  release: DesktopRelease,
  expiresAt: number,
  storage: StorageLike | null = defaultSessionStorage(),
): void {
  if (!storage) return;
  try {
    const entry: CachedDesktopRelease = { release, expiresAt };
    storage.setItem(DESKTOP_RELEASE_CACHE_KEY, JSON.stringify(entry));
  } catch {
    // Ignore storage quota or private-mode errors.
  }
}

function rateLimitBackoffMs(
  response: FetchResponseLike,
  now: number,
): number {
  const resetHeader = response.headers?.get("x-ratelimit-reset");
  if (resetHeader) {
    const resetSeconds = Number.parseInt(resetHeader, 10);
    if (Number.isFinite(resetSeconds)) {
      const waitMs = resetSeconds * 1000 - now;
      if (waitMs > 0) {
        return Math.min(
          MAX_RATE_LIMIT_BACKOFF_MS,
          Math.max(MIN_RATE_LIMIT_BACKOFF_MS, waitMs),
        );
      }
    }
  }
  return MAX_RATE_LIMIT_BACKOFF_MS;
}

let memoryCache: CachedDesktopRelease | null = null;
let inFlight: Promise<DesktopRelease> | null = null;

export function resetDesktopReleaseCache(): void {
  memoryCache = null;
  inFlight = null;
}

export interface ResolveDesktopReleaseOptions {
  fetcher?: FetchLike;
  storage?: StorageLike | null;
  now?: () => number;
  timeoutMs?: number;
  useMemoryCache?: boolean;
}

export async function resolveLatestDesktopRelease(
  options: ResolveDesktopReleaseOptions = {},
): Promise<DesktopRelease> {
  const nowFn = options.now ?? Date.now;
  const now = nowFn();
  const storage =
    options.storage !== undefined ? options.storage : defaultSessionStorage();
  const useMemoryCache = options.useMemoryCache ?? !options.fetcher;

  if (useMemoryCache && memoryCache && memoryCache.expiresAt > now) {
    return memoryCache.release;
  }

  const cached = readCachedDesktopReleaseEntry(storage, now);
  if (cached) {
    if (useMemoryCache) {
      memoryCache = cached;
    }
    return cached.release;
  }

  if (useMemoryCache && inFlight) {
    return inFlight;
  }

  const fetcher: FetchLike =
    options.fetcher ?? ((input, init) => fetch(input, init));
  const timeoutMs = options.timeoutMs ?? FETCH_TIMEOUT_MS;

  const task = (async (): Promise<DesktopRelease> => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetcher(GITHUB_RELEASES_API, {
        headers: { Accept: "application/vnd.github+json" },
        signal: controller.signal,
      });
      const current = nowFn();
      if (!response.ok) {
        const ttl =
          response.status === 403 || response.status === 429
            ? rateLimitBackoffMs(response, current)
            : ERROR_BACKOFF_MS;
        const expiresAt = current + ttl;
        writeCachedDesktopRelease(FALLBACK_DESKTOP_RELEASE, expiresAt, storage);
        if (useMemoryCache) {
          memoryCache = { release: FALLBACK_DESKTOP_RELEASE, expiresAt };
        }
        return FALLBACK_DESKTOP_RELEASE;
      }

      const release = parseLatestDesktopRelease(await response.json());
      const ttl = release.tag ? CACHE_TTL_MS : ERROR_BACKOFF_MS;
      const expiresAt = current + ttl;
      writeCachedDesktopRelease(release, expiresAt, storage);
      if (useMemoryCache) {
        memoryCache = { release, expiresAt };
      }
      return release;
    } catch {
      const expiresAt = nowFn() + ERROR_BACKOFF_MS;
      writeCachedDesktopRelease(FALLBACK_DESKTOP_RELEASE, expiresAt, storage);
      if (useMemoryCache) {
        memoryCache = { release: FALLBACK_DESKTOP_RELEASE, expiresAt };
      }
      return FALLBACK_DESKTOP_RELEASE;
    } finally {
      clearTimeout(timer);
    }
  })();

  if (useMemoryCache) {
    inFlight = task;
    try {
      return await task;
    } finally {
      if (inFlight === task) inFlight = null;
    }
  }
  return task;
}
