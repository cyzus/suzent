import { useEffect, useSyncExternalStore } from 'react';

/**
 * Full-screen backdrops dim the page, but the native Windows caption buttons
 * are painted by the OS in a fixed color and stay bright above them. While a
 * backdrop is open the title bar overlay takes the backdrop's tint instead.
 */
const shades: number[] = [];
const listeners = new Set<() => void>();

function emit(): void {
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Opacity of the strongest open black backdrop, or 0 when none is open. */
export function currentTitleBarShade(): number {
  return shades.length ? Math.max(...shades) : 0;
}

export function pushTitleBarShade(opacity: number): () => void {
  shades.push(opacity);
  emit();
  return () => {
    const index = shades.indexOf(opacity);
    if (index >= 0) shades.splice(index, 1);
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

export function useTitleBarShadeValue(): number {
  return useSyncExternalStore(subscribe, currentTitleBarShade, () => 0);
}

/** Tints the native title bar like a black backdrop of `opacity` while `active`. */
export function useTitleBarShade(active: boolean, opacity: number): void {
  useEffect(() => {
    if (!active) return;
    return pushTitleBarShade(opacity);
  }, [active, opacity]);
}
