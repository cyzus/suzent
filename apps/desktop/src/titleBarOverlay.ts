// The 48px app header reserves its bottom 3px for the divider.
export const WINDOWS_TITLE_BAR_HEIGHT = 45;
export const LIGHT_HEADER_COLOR = '#ffffff';
export const DARK_HEADER_COLOR = '#27272a';
const OPAQUE_HEX_COLOR = /^#[0-9a-fA-F]{6}$/;

export interface WindowsTitleBarOverlayOptions {
  height: number;
  color: string;
  symbolColor: string;
}

/**
 * Returns opaque Window Controls Overlay colors for Windows.
 *
 * Chromium derives the hover/pressed fill of the native minimize and
 * maximize/restore buttons by blending against `color`; passing a transparent
 * color (`#00000000`) makes those hover states invisible. Keeping `color`
 * opaque and matched to the header surface preserves native hover feedback
 * without altering the header appearance or covering its bottom border.
 */
export function windowsTitleBarOverlay(
  dark: boolean,
  color?: string
): WindowsTitleBarOverlayOptions {
  const fallbackColor = dark ? DARK_HEADER_COLOR : LIGHT_HEADER_COLOR;
  const resolvedColor =
    typeof color === 'string' && OPAQUE_HEX_COLOR.test(color) ? color.toLowerCase() : fallbackColor;
  return {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: resolvedColor,
    symbolColor: dark ? '#ffffff' : '#18181b',
  };
}
