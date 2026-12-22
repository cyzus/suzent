/**
 * Device-local typography, layout, and motion preferences for the Appearance tab.
 *
 * Like theme and notification preferences, these govern how this machine
 * renders the interface and conversation transcript, so they live in
 * localStorage and are applied directly to `document.documentElement`.
 */
import { useEffect, useState } from 'react';

export type UiFontPreset = 'system' | 'sans' | 'mono';
export type ReplyFontPreset = 'match-ui' | 'serif' | 'mono';
export type ReplySpacing = 'compact' | 'comfortable' | 'relaxed';
export type TextSizeScale = '100' | '108' | '116';
export type ChatWidth = 'narrow' | 'medium' | 'wide';
export type MotionMode = 'system' | 'reduced';

export interface AppearancePreferences {
  uiFont: UiFontPreset;
  /** Optional local font family chosen via `window.queryLocalFonts()`. */
  customUiFontFamily: string | null;
  replyFont: ReplyFontPreset;
  replySpacing: ReplySpacing;
  textScale: TextSizeScale;
  chatWidth: ChatWidth;
  motion: MotionMode;
}

export const UI_FONT_OPTIONS: readonly UiFontPreset[] = ['system', 'sans', 'mono'];
export const REPLY_FONT_OPTIONS: readonly ReplyFontPreset[] = ['match-ui', 'serif', 'mono'];
export const REPLY_SPACING_OPTIONS: readonly ReplySpacing[] = ['compact', 'comfortable', 'relaxed'];
export const TEXT_SIZE_SCALE_OPTIONS: readonly TextSizeScale[] = ['100', '108', '116'];
export const CHAT_WIDTH_OPTIONS: readonly ChatWidth[] = ['narrow', 'medium', 'wide'];
export const MOTION_OPTIONS: readonly MotionMode[] = ['system', 'reduced'];

export interface ReplySpacingMetrics {
  lineHeight: string;
  listLineHeight: string;
  blockGap: string;
  listGap: string;
  listOuterTop: string;
  headingTop: string;
  headingBottom: string;
  subHeadingTop: string;
  subHeadingBottom: string;
  codeLineHeight: string;
}

export const REPLY_SPACING_VALUES: Record<ReplySpacing, ReplySpacingMetrics> = {
  compact: {
    lineHeight: '1.5',
    listLineHeight: '1.48',
    blockGap: '8px',
    listGap: '2px',
    listOuterTop: '6px',
    headingTop: '18px',
    headingBottom: '8px',
    subHeadingTop: '12px',
    subHeadingBottom: '6px',
    codeLineHeight: '1.32',
  },
  comfortable: {
    lineHeight: '1.62',
    listLineHeight: '1.58',
    blockGap: '12px',
    listGap: '4px',
    listOuterTop: '8px',
    headingTop: '24px',
    headingBottom: '12px',
    subHeadingTop: '16px',
    subHeadingBottom: '8px',
    codeLineHeight: '1.4',
  },
  relaxed: {
    lineHeight: '1.72',
    listLineHeight: '1.68',
    blockGap: '16px',
    listGap: '8px',
    listOuterTop: '12px',
    headingTop: '28px',
    headingBottom: '14px',
    subHeadingTop: '20px',
    subHeadingBottom: '10px',
    codeLineHeight: '1.55',
  },
};

export const TEXT_SIZE_SCALE_FACTORS: Record<TextSizeScale, number> = {
  '100': 1,
  '108': 1.08,
  '116': 1.16,
};

export const DEFAULT_APPEARANCE_PREFERENCES: AppearancePreferences = {
  uiFont: 'system',
  customUiFontFamily: null,
  replyFont: 'match-ui',
  replySpacing: 'comfortable',
  textScale: '108',
  chatWidth: 'medium',
  motion: 'system',
};

export const APPEARANCE_STORAGE_KEY = 'suzent-appearance-preferences';

/**
 * Cross-platform fallback font stacks (no bundled CJK font binaries).
 */
export const UI_FONT_STACKS: Record<UiFontPreset, string> = {
  system:
    '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif',
  sans: 'Inter, "Helvetica Neue", Arial, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif',
  mono: 'Consolas, "JetBrains Mono", "Fira Code", "SFMono-Regular", Menlo, Monaco, "Liberation Mono", "Ubuntu Mono", "DejaVu Sans Mono", "PingFang SC", "Microsoft YaHei", monospace',
};

export const REPLY_SERIF_FONT_STACK =
  'Georgia, "Songti SC", "SimSun", "Source Han Serif SC", "Noto Serif CJK SC", "Times New Roman", serif';

export const CHAT_WIDTH_VALUES: Record<ChatWidth, { assistant: string; user: string }> = {
  narrow: {
    assistant: 'min(100%, 42rem)',
    user: 'min(100%, 38rem)',
  },
  medium: {
    assistant: 'min(100%, 56rem)',
    user: 'min(100%, 48rem)',
  },
  wide: {
    assistant: 'min(100%, 72rem)',
    user: 'min(100%, 64rem)',
  },
};

const SYSTEM_REDUCED_MOTION = '(prefers-reduced-motion: reduce)';

function isUiFont(value: unknown): value is UiFontPreset {
  return typeof value === 'string' && (UI_FONT_OPTIONS as readonly string[]).includes(value);
}

function isReplyFont(value: unknown): value is ReplyFontPreset {
  return typeof value === 'string' && (REPLY_FONT_OPTIONS as readonly string[]).includes(value);
}

function isReplySpacing(value: unknown): value is ReplySpacing {
  return typeof value === 'string' && (REPLY_SPACING_OPTIONS as readonly string[]).includes(value);
}

function isTextSizeScale(value: unknown): value is TextSizeScale {
  return (
    typeof value === 'string' && (TEXT_SIZE_SCALE_OPTIONS as readonly string[]).includes(value)
  );
}

const LEGACY_CHAT_FONT_SIZE_TO_SCALE: Record<string, TextSizeScale> = {
  small: '100',
  medium: '108',
  large: '116',
};

function resolveTextScale(textScale: unknown, legacyChatFontSize: unknown): TextSizeScale {
  if (isTextSizeScale(textScale)) return textScale;
  if (
    typeof legacyChatFontSize === 'string' &&
    Object.prototype.hasOwnProperty.call(LEGACY_CHAT_FONT_SIZE_TO_SCALE, legacyChatFontSize)
  ) {
    return LEGACY_CHAT_FONT_SIZE_TO_SCALE[legacyChatFontSize];
  }
  return DEFAULT_APPEARANCE_PREFERENCES.textScale;
}

function isChatWidth(value: unknown): value is ChatWidth {
  return typeof value === 'string' && (CHAT_WIDTH_OPTIONS as readonly string[]).includes(value);
}

function isMotionMode(value: unknown): value is MotionMode {
  return typeof value === 'string' && (MOTION_OPTIONS as readonly string[]).includes(value);
}

export function sanitizeFontFamilyName(name: string | null | undefined): string | null {
  if (typeof name !== 'string') return null;
  const cleaned = name.replace(/["'\\;\n\r]/g, '').trim();
  if (!cleaned || cleaned.startsWith('@')) return null;
  return cleaned;
}

export function resolveUiFontStack(preset: UiFontPreset, customFamily?: string | null): string {
  const baseStack = UI_FONT_STACKS[preset] ?? UI_FONT_STACKS.system;
  const safeCustom = sanitizeFontFamilyName(customFamily);
  if (!safeCustom) return baseStack;
  return `"${safeCustom}", ${baseStack}`;
}

export function resolveReplyFontStack(replyPreset: ReplyFontPreset, uiFontStack: string): string {
  if (replyPreset === 'serif') return REPLY_SERIF_FONT_STACK;
  if (replyPreset === 'mono') return UI_FONT_STACKS.mono;
  return uiFontStack;
}

export function readAppearancePreferences(): AppearancePreferences {
  try {
    const raw = localStorage.getItem(APPEARANCE_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as unknown;
      if (parsed && typeof parsed === 'object') {
        const obj = parsed as Partial<AppearancePreferences> & { chatFontSize?: unknown };
        return {
          uiFont: isUiFont(obj.uiFont) ? obj.uiFont : DEFAULT_APPEARANCE_PREFERENCES.uiFont,
          customUiFontFamily: sanitizeFontFamilyName(obj.customUiFontFamily),
          replyFont: isReplyFont(obj.replyFont)
            ? obj.replyFont
            : DEFAULT_APPEARANCE_PREFERENCES.replyFont,
          replySpacing: isReplySpacing(obj.replySpacing)
            ? obj.replySpacing
            : DEFAULT_APPEARANCE_PREFERENCES.replySpacing,
          textScale: resolveTextScale(obj.textScale, obj.chatFontSize),
          chatWidth: isChatWidth(obj.chatWidth)
            ? obj.chatWidth
            : DEFAULT_APPEARANCE_PREFERENCES.chatWidth,
          motion: isMotionMode(obj.motion) ? obj.motion : DEFAULT_APPEARANCE_PREFERENCES.motion,
        };
      }
    }
  } catch {
    /* storage blocked or malformed */
  }
  return { ...DEFAULT_APPEARANCE_PREFERENCES };
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function emitChange(): void {
  for (const listener of listeners) listener();
}

export function systemPrefersReducedMotion(): boolean {
  try {
    return (
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia(SYSTEM_REDUCED_MOTION).matches
    );
  } catch {
    return false;
  }
}

export function isReducedMotionActive(
  preferences: Pick<AppearancePreferences, 'motion'> = readAppearancePreferences()
): boolean {
  if (preferences.motion === 'reduced') return true;
  return systemPrefersReducedMotion();
}

export function applyAppearancePreferencesToDocument(
  preferences: AppearancePreferences,
  root: HTMLElement | null = typeof document !== 'undefined' ? document.documentElement : null
): void {
  if (!root) return;

  const uiStack = resolveUiFontStack(preferences.uiFont, preferences.customUiFontFamily);
  const replyStack = resolveReplyFontStack(preferences.replyFont, uiStack);
  const textScaleFactor =
    TEXT_SIZE_SCALE_FACTORS[preferences.textScale] ??
    TEXT_SIZE_SCALE_FACTORS[DEFAULT_APPEARANCE_PREFERENCES.textScale];
  const widthMetrics = CHAT_WIDTH_VALUES[preferences.chatWidth] ?? CHAT_WIDTH_VALUES.medium;
  const spacingMetrics =
    REPLY_SPACING_VALUES[preferences.replySpacing] ??
    REPLY_SPACING_VALUES[DEFAULT_APPEARANCE_PREFERENCES.replySpacing];
  const effectiveMotion: MotionMode = isReducedMotionActive(preferences) ? 'reduced' : 'system';

  root.dataset.uiFont = preferences.uiFont;
  if (preferences.customUiFontFamily) {
    root.dataset.customUiFont = preferences.customUiFontFamily;
  } else {
    delete root.dataset.customUiFont;
  }
  root.dataset.replyFont = preferences.replyFont;
  root.dataset.replySpacing = preferences.replySpacing;
  root.dataset.textScale = preferences.textScale;
  root.dataset.chatWidth = preferences.chatWidth;
  root.dataset.motionPreference = preferences.motion;
  root.dataset.motion = effectiveMotion;

  root.style.setProperty('--suzent-font-ui', uiStack);
  root.style.setProperty('--suzent-font-reply', replyStack);
  root.style.setProperty('--suzent-text-scale', String(textScaleFactor));
  root.style.setProperty('--suzent-chat-max-width', widthMetrics.assistant);
  root.style.setProperty('--suzent-chat-user-max-width', widthMetrics.user);
  root.style.setProperty('--suzent-reply-line-height', spacingMetrics.lineHeight);
  root.style.setProperty('--suzent-reply-list-line-height', spacingMetrics.listLineHeight);
  root.style.setProperty('--suzent-reply-block-gap', spacingMetrics.blockGap);
  root.style.setProperty('--suzent-reply-list-gap', spacingMetrics.listGap);
  root.style.setProperty('--suzent-reply-list-outer-top', spacingMetrics.listOuterTop);
  root.style.setProperty('--suzent-reply-heading-top', spacingMetrics.headingTop);
  root.style.setProperty('--suzent-reply-heading-bottom', spacingMetrics.headingBottom);
  root.style.setProperty('--suzent-reply-subheading-top', spacingMetrics.subHeadingTop);
  root.style.setProperty('--suzent-reply-subheading-bottom', spacingMetrics.subHeadingBottom);
  root.style.setProperty('--suzent-reply-code-line-height', spacingMetrics.codeLineHeight);
}

export function writeAppearancePreferences(preferences: AppearancePreferences): void {
  try {
    localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(preferences));
  } catch {
    /* storage blocked */
  }
  applyAppearancePreferencesToDocument(preferences);
  emitChange();
}

export function updateAppearancePreferences(
  patch: Partial<AppearancePreferences>
): AppearancePreferences {
  const next: AppearancePreferences = {
    ...readAppearancePreferences(),
    ...patch,
  };
  writeAppearancePreferences(next);
  return next;
}

interface LocalFontData {
  family?: string;
}

type QueryLocalFontsWindow = Window & {
  queryLocalFonts?: () => Promise<LocalFontData[]>;
};

const MACOS_WEBKIT_UA_RE = /Macintosh.*AppleWebKit/i;
const CHROMIUM_UA_RE = /Chrome|Chromium|Edg\//i;

/**
 * Whether the current browser/WebView supports enumerating local fonts via
 * `window.queryLocalFonts()`. Automatically hidden on environments without the
 * API (such as macOS WKWebView, Firefox, or mobile WebViews).
 */
export function isLocalFontPickerSupported(
  win: QueryLocalFontsWindow | undefined = typeof window !== 'undefined'
    ? (window as QueryLocalFontsWindow)
    : undefined
): boolean {
  if (!win || typeof win.queryLocalFonts !== 'function') return false;
  try {
    const ua = win.navigator?.userAgent ?? '';
    if (MACOS_WEBKIT_UA_RE.test(ua) && !CHROMIUM_UA_RE.test(ua)) {
      return false;
    }
  } catch {
    /* ignore navigator access errors */
  }
  return true;
}

/**
 * Filter `@`-prefixed vertical CJK font variants, deduplicate, and sort local
 * font families alphabetically.
 */
export function normalizeLocalFontFamilies(fonts: Iterable<LocalFontData | string>): string[] {
  const unique = new Set<string>();
  for (const item of fonts) {
    const raw = typeof item === 'string' ? item : item?.family;
    const sanitized = sanitizeFontFamilyName(raw);
    if (sanitized) {
      unique.add(sanitized);
    }
  }
  return Array.from(unique).sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
}

export async function queryAvailableLocalFonts(
  win: QueryLocalFontsWindow | undefined = typeof window !== 'undefined'
    ? (window as QueryLocalFontsWindow)
    : undefined
): Promise<string[]> {
  if (!isLocalFontPickerSupported(win) || !win?.queryLocalFonts) return [];
  const fonts = await win.queryLocalFonts();
  return normalizeLocalFontFamilies(fonts);
}

export interface AppearancePreferencesApi {
  preferences: AppearancePreferences;
  reducedMotion: boolean;
  setUiFont: (uiFont: UiFontPreset, customUiFontFamily?: string | null) => void;
  setReplyFont: (replyFont: ReplyFontPreset) => void;
  setReplySpacing: (replySpacing: ReplySpacing) => void;
  setTextScale: (textScale: TextSizeScale) => void;
  setChatWidth: (chatWidth: ChatWidth) => void;
  setMotion: (motion: MotionMode) => void;
}

export function useAppearancePreferences(): AppearancePreferencesApi {
  const [preferences, setPreferences] = useState<AppearancePreferences>(readAppearancePreferences);
  const [systemReduced, setSystemReduced] = useState<boolean>(systemPrefersReducedMotion);

  useEffect(() => {
    applyAppearancePreferencesToDocument(readAppearancePreferences());
    return subscribe(() => setPreferences(readAppearancePreferences()));
  }, []);

  useEffect(() => {
    let query: MediaQueryList;
    try {
      query = window.matchMedia(SYSTEM_REDUCED_MOTION);
    } catch {
      return;
    }
    const onChange = (event: MediaQueryListEvent) => {
      setSystemReduced(event.matches);
      applyAppearancePreferencesToDocument(readAppearancePreferences());
    };
    setSystemReduced(query.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  const reducedMotion = preferences.motion === 'reduced' || systemReduced;

  return {
    preferences,
    reducedMotion,
    setUiFont: (uiFont, customUiFontFamily = null) =>
      updateAppearancePreferences({
        uiFont,
        customUiFontFamily: sanitizeFontFamilyName(customUiFontFamily),
      }),
    setReplyFont: (replyFont) => updateAppearancePreferences({ replyFont }),
    setReplySpacing: (replySpacing) => updateAppearancePreferences({ replySpacing }),
    setTextScale: (textScale) => updateAppearancePreferences({ textScale }),
    setChatWidth: (chatWidth) => updateAppearancePreferences({ chatWidth }),
    setMotion: (motion) => updateAppearancePreferences({ motion }),
  };
}
