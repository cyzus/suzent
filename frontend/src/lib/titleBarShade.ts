import { useEffect, useSyncExternalStore } from 'react';

/**
 * Full-screen backdrops dim the page, but the native Windows caption buttons
 * are painted by the OS in a fixed color and stay bright above them. While a
 * backdrop is open the title bar overlay takes the backdrop's tint instead.
 */
interface Shade {
  light: number;
  dark: number;
}

let shades: Shade[] = [];
const listeners = new Set<() => void>();

function emit(): void {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Combined opacity of the open black backdrops stacked on the page, 0 when none. */
export function currentTitleBarShade(dark = false): number {
  const through = shades.reduce((kept, shade) => kept * (1 - (dark ? shade.dark : shade.light)), 1);
  return Math.round((1 - through) * 1000) / 1000;
}

export function pushTitleBarShade(opacity: number, darkOpacity: number = opacity): () => void {
  const shade: Shade = { light: opacity, dark: darkOpacity };
  shades = [...shades, shade];
  emit();
  return () => {
    shades = shades.filter((entry) => entry !== shade);
    emit();
  };
}

/** Darkens an opaque `#rrggbb` color as a black layer of `opacity` would. */
export function shadeHexColor(color: string, opacity: number): string {
  const keep = 1 - Math.min(Math.max(opacity, 0), 1);
  const channels = [1, 3, 5].map((start) =>
    Math.round(parseInt(color.slice(start, start + 2), 16) * keep)
      .toString(16)
      .padStart(2, '0')
  );
  return `#${channels.join('')}`;
}

/** Whether an opaque `#rrggbb` color needs light caption symbols to stay readable. */
export function isDarkHexColor(color: string): boolean {
  const [r, g, b] = [1, 3, 5].map((start) => parseInt(color.slice(start, start + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b < 140;
}

export function useTitleBarShadeValue(dark: boolean): number {
  return useSyncExternalStore(
    subscribe,
    () => currentTitleBarShade(dark),
    () => 0
  );
}

/**
 * Tints the native title bar like a black backdrop of `opacity` while `active`.
 * Pass `darkOpacity` when the backdrop is stronger in dark mode.
 */
export function useTitleBarShade(
  active: boolean,
  opacity: number,
  darkOpacity: number = opacity
): void {
  useEffect(() => {
    if (!active) return;
    return pushTitleBarShade(opacity, darkOpacity);
  }, [active, opacity, darkOpacity]);
}

/** Renders nothing; tints the title bar while mounted, for backdrops rendered inline. */
export function TitleBarShade({
  opacity,
  darkOpacity,
}: {
  opacity: number;
  darkOpacity?: number;
}): null {
  useTitleBarShade(true, opacity, darkOpacity);
  return null;
}
