// The 48px app header reserves its bottom 3px for the divider.
export const WINDOWS_TITLE_BAR_HEIGHT = 45;
export const LIGHT_HEADER_COLOR = '#ffffff';
export const DARK_HEADER_COLOR = '#27272a';
const OPAQUE_HEX_COLOR = /^#[0-9a-fA-F]{6}$/;
export const TRANSPARENT_OVERLAY_COLOR = '#00000000';

export type NativeThemeSource = 'system' | 'light' | 'dark';

export interface WindowsTitleBarOverlayOptions {
  height: number;
  color: string;
  symbolColor: string;
}

/**
 * Resolves Electron's `nativeTheme.themeSource` for the app's active theme.
 *
 * On Windows, Electron's `WinCaptionButton::OnPaintBackground` paints the
 * minimize and maximize/restore hover/pressed highlight using Chromium's
 * `kColorCaptionButtonForegroundActive` color from `ColorProvider` rather than
 * deriving contrast from `titleBarOverlay.color`. If the OS is in dark mode
 * while Suzent renders in light mode and `nativeTheme.themeSource` stays
 * `'system'`, `ColorProvider` supplies white hover tint on a white header,
 * making hover feedback invisible.
 */
export function resolveNativeThemeSource(dark: boolean, mode?: unknown): NativeThemeSource {
  if (mode === 'system' || mode === 'light' || mode === 'dark') {
    return mode;
  }
  return dark ? 'dark' : 'light';
}

/**
 * Returns Window Controls Overlay colors for Windows.
 *
 * Keeping `color` opaque and matched to the header surface keeps the overlay
 * layer opaque (`theme_alpha > 0` so Chromium applies its 1.3x hover alpha
 * scale) without altering the header appearance or covering its bottom border.
 * Fully transparent is accepted only while a page backdrop is open: no solid
 * color can match a blurred backdrop, and losing hover tint there is the
 * smaller cost.
 */
export function windowsTitleBarOverlay(
  dark: boolean,
  color?: string
): WindowsTitleBarOverlayOptions {
  const fallbackColor = dark ? DARK_HEADER_COLOR : LIGHT_HEADER_COLOR;
  const resolvedColor =
    typeof color === 'string' &&
    (OPAQUE_HEX_COLOR.test(color) || color.toLowerCase() === TRANSPARENT_OVERLAY_COLOR)
      ? color.toLowerCase()
      : fallbackColor;
  return {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: resolvedColor,
    symbolColor: dark ? '#ffffff' : '#18181b',
  };
}
