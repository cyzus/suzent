import test from "node:test";
import assert from "node:assert/strict";
import {
  CACHE_TTL_MS,
  DESKTOP_RELEASE_CACHE_KEY,
  ERROR_BACKOFF_MS,
  FALLBACK_DESKTOP_RELEASE,
  GITHUB_RELEASES_LATEST_PAGE,
  MAX_RATE_LIMIT_BACKOFF_MS,
  electronAssetName,
  parseLatestDesktopRelease,
  parseMirrorDesktopManifest,
  readCachedDesktopRelease,
  resetDesktopReleaseCache,
  resolveLatestDesktopRelease,
} from "../src/lib/desktop-release.ts";

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => {
      map.set(key, String(value));
    },
    removeItem: (key) => {
      map.delete(key);
    },
  };
}

function makeReleasePayload(version, overrides = {}) {
  const tag = `v${version}`;
  const prefix = `https://github.com/cyzus/suzent/releases/download/${tag}/`;
  const names = [
    `Suzent-Setup-${version}-win-x64.exe`,
    `Suzent-${version}-mac-arm64.dmg`,
    `Suzent-${version}-linux-x86_64.AppImage`,
    `Suzent-${version}-linux-amd64.deb`,
  ];
  return {
    tag_name: tag,
    draft: false,
    prerelease: false,
    assets: names.map((name) => ({
      name,
      state: "uploaded",
      size: 1024,
      browser_download_url: `${prefix}${name}`,
    })),
    ...overrides,
  };
}

test("electronAssetName formats versioned Electron installer names", () => {
  assert.equal(electronAssetName("windows", "0.29.0"), "Suzent-Setup-0.29.0-win-x64.exe");
  assert.equal(electronAssetName("macos", "0.29.0"), "Suzent-0.29.0-mac-arm64.dmg");
  assert.equal(
    electronAssetName("linux-appimage", "0.29.0"),
    "Suzent-0.29.0-linux-x86_64.AppImage",
  );
  assert.equal(electronAssetName("linux-deb", "0.29.0"), "Suzent-0.29.0-linux-amd64.deb");
});

test("parseLatestDesktopRelease resolves all Electron assets and falls back per missing asset", () => {
  const full = parseLatestDesktopRelease(makeReleasePayload("0.29.0"));
  assert.equal(full.tag, "v0.29.0");
  assert.equal(full.version, "0.29.0");
  assert.equal(
    full.urls.windows,
    "https://github.com/cyzus/suzent/releases/download/v0.29.0/Suzent-Setup-0.29.0-win-x64.exe",
  );
  assert.equal(
    full.urls.macos,
    "https://github.com/cyzus/suzent/releases/download/v0.29.0/Suzent-0.29.0-mac-arm64.dmg",
  );
  assert.equal(
    full.urls["linux-appimage"],
    "https://github.com/cyzus/suzent/releases/download/v0.29.0/Suzent-0.29.0-linux-x86_64.AppImage",
  );
  assert.equal(
    full.urls["linux-deb"],
    "https://github.com/cyzus/suzent/releases/download/v0.29.0/Suzent-0.29.0-linux-amd64.deb",
  );

  const partial = parseLatestDesktopRelease(
    makeReleasePayload("0.30.0", {
      assets: [
        {
          name: "Suzent-0.30.0-mac-arm64.dmg",
          state: "uploaded",
          size: 500,
          browser_download_url:
            "https://github.com/cyzus/suzent/releases/download/v0.30.0/Suzent-0.30.0-mac-arm64.dmg",
        },
        {
          name: "Suzent-0.30.0-linux-amd64.deb",
          state: "uploaded",
          size: 500,
          browser_download_url: "https://evil.example.com/Suzent-0.30.0-linux-amd64.deb",
        },
      ],
    }),
  );
  assert.equal(
    partial.urls.macos,
    "https://github.com/cyzus/suzent/releases/download/v0.30.0/Suzent-0.30.0-mac-arm64.dmg",
  );
  assert.equal(partial.urls.windows, GITHUB_RELEASES_LATEST_PAGE);
  assert.equal(partial.urls["linux-deb"], GITHUB_RELEASES_LATEST_PAGE);
  assert.equal(partial.urls["linux-appimage"], GITHUB_RELEASES_LATEST_PAGE);
});

test("parseLatestDesktopRelease rejects draft, prerelease, or non-semver tags", () => {
  assert.deepEqual(
    parseLatestDesktopRelease(makeReleasePayload("0.29.0", { draft: true })),
    FALLBACK_DESKTOP_RELEASE,
  );
  assert.deepEqual(
    parseLatestDesktopRelease(makeReleasePayload("0.29.0", { prerelease: true })),
    FALLBACK_DESKTOP_RELEASE,
  );
  assert.deepEqual(
    parseLatestDesktopRelease(makeReleasePayload("0.29.0", { tag_name: "mobile-v0.29.0" })),
    FALLBACK_DESKTOP_RELEASE,
  );
});

test("resolveLatestDesktopRelease caches in sessionStorage and respects TTL", async () => {
  const storage = createMemoryStorage();
  let now = 1_700_000_000_000;
  let calls = 0;
  const fetcher = async () => {
    calls += 1;
    return {
      ok: true,
      status: 200,
      json: async () => makeReleasePayload("0.29.0"),
    };
  };

  const first = await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.equal(calls, 1);
  assert.equal(first.version, "0.29.0");
  assert.deepEqual(readCachedDesktopRelease(storage, now), first);

  // Within TTL: served from sessionStorage without another API call.
  now += CACHE_TTL_MS - 1000;
  const second = await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.equal(calls, 1);
  assert.deepEqual(second, first);

  // After TTL: refreshes cleanly.
  now += 2000;
  const third = await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.equal(calls, 2);
  assert.equal(third.version, "0.29.0");
});

test("resolveLatestDesktopRelease handles 403 rate limit with backoff and Releases fallback", async () => {
  const storage = createMemoryStorage();
  let now = 1_700_000_000_000;
  let calls = 0;
  const resetAtSeconds = Math.floor((now + 5 * 60 * 1000) / 1000);
  const fetcher = async () => {
    calls += 1;
    return {
      ok: false,
      status: 403,
      headers: new Headers({ "x-ratelimit-reset": String(resetAtSeconds) }),
      json: async () => ({ message: "API rate limit exceeded" }),
    };
  };

  const first = await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.deepEqual(first, FALLBACK_DESKTOP_RELEASE);
  assert.equal(calls, 1);

  // Still inside backoff window: does not hammer GitHub API.
  now += 60 * 1000;
  const second = await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.deepEqual(second, FALLBACK_DESKTOP_RELEASE);
  assert.equal(calls, 1);

  // After reset window: retries.
  now += MAX_RATE_LIMIT_BACKOFF_MS;
  await resolveLatestDesktopRelease({ fetcher, storage, now: () => now });
  assert.equal(calls, 2);
});

test("resolveLatestDesktopRelease falls back on network failure and tolerates broken storage", async () => {
  const brokenStorage = {
    getItem() {
      throw new Error("SecurityError");
    },
    setItem() {
      throw new Error("QuotaExceededError");
    },
  };
  let now = 1_700_000_000_000;
  const release = await resolveLatestDesktopRelease({
    fetcher: async () => {
      throw new Error("offline");
    },
    storage: brokenStorage,
    now: () => now,
  });
  assert.deepEqual(release, FALLBACK_DESKTOP_RELEASE);

  const storage = createMemoryStorage();
  storage.setItem(DESKTOP_RELEASE_CACHE_KEY, "{not-valid-json");
  assert.equal(readCachedDesktopRelease(storage, now), null);

  let calls = 0;
  const recovered = await resolveLatestDesktopRelease({
    fetcher: async () => {
      calls += 1;
      if (calls === 1) throw new Error("timeout");
      return { ok: true, status: 200, json: async () => makeReleasePayload("0.29.0") };
    },
    storage,
    now: () => now,
  });
  assert.deepEqual(recovered, FALLBACK_DESKTOP_RELEASE);
  now += ERROR_BACKOFF_MS + 1;
  const afterBackoff = await resolveLatestDesktopRelease({
    fetcher: async () => {
      calls += 1;
      return { ok: true, status: 200, json: async () => makeReleasePayload("0.29.0") };
    },
    storage,
    now: () => now,
  });
  assert.equal(afterBackoff.version, "0.29.0");
});

test("resolveLatestDesktopRelease deduplicates concurrent in-flight requests", async () => {
  resetDesktopReleaseCache();
  const storage = createMemoryStorage();
  let calls = 0;
  const fetcher = async () => {
    calls += 1;
    await new Promise((resolve) => setTimeout(resolve, 10));
    return { ok: true, status: 200, json: async () => makeReleasePayload("0.29.0") };
  };

  const [a, b] = await Promise.all([
    resolveLatestDesktopRelease({ fetcher, storage, useMemoryCache: true }),
    resolveLatestDesktopRelease({ fetcher, storage, useMemoryCache: true }),
  ]);
  assert.equal(calls, 1);
  assert.equal(a.version, "0.29.0");
  assert.deepEqual(a, b);
  resetDesktopReleaseCache();
});

test("parseMirrorDesktopManifest builds direct R2 URLs and rejects invalid payloads", () => {
  const base = "https://dl.suzent.com/desktop";
  const parsed = parseMirrorDesktopManifest(
    {
      tag: "v0.29.1",
      version: "0.29.1",
      assets: [
        "Suzent-Setup-0.29.1-win-x64.exe",
        "Suzent-0.29.1-mac-arm64.dmg",
        "Suzent-0.29.1-linux-x86_64.AppImage",
        "Suzent-0.29.1-linux-amd64.deb",
      ],
    },
    base,
  );
  assert.ok(parsed);
  assert.equal(parsed.tag, "v0.29.1");
  assert.equal(parsed.version, "0.29.1");
  assert.equal(parsed.urls.windows, `${base}/Suzent-Setup-0.29.1-win-x64.exe`);
  assert.equal(parsed.urls.macos, `${base}/Suzent-0.29.1-mac-arm64.dmg`);
  assert.equal(
    parsed.urls["linux-appimage"],
    `${base}/Suzent-0.29.1-linux-x86_64.AppImage`,
  );
  assert.equal(parsed.urls["linux-deb"], `${base}/Suzent-0.29.1-linux-amd64.deb`);

  assert.equal(parseMirrorDesktopManifest({ tag: "bad", assets: ["a"] }, base), null);
  assert.equal(parseMirrorDesktopManifest({ tag: "v0.29.1", assets: [] }, base), null);
  assert.equal(
    parseMirrorDesktopManifest(
      { tag: "v0.29.1", assets: ["../Suzent-0.29.1-mac-arm64.dmg"] },
      base,
    ),
    null,
  );
});
