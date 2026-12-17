import { useEffect, useMemo, useState } from 'react';

/**
 * The native Windows caption buttons are painted by the OS in the title bar
 * overlay color and stay bright above any page backdrop. Rather than every
 * dialog, drawer and viewer registering itself, the app looks at what is
 * actually drawn under the caption buttons. While translucent fixed layers
 * cover the header there, the overlay turns transparent so the backdrop shows
 * through, and the layers decide whether the symbols need to be light.
 */

export const TRANSPARENT_TITLE_BAR = '#00000000';

/** A translucent layer, `[r, g, b, alpha]` with channels 0-255 and alpha 0-1. */
export type ShadeLayer = [number, number, number, number];

const RGB_PATTERN = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:[\s,/]+([\d.]+)(%?))?\s*\)$/;

let probeContext: CanvasRenderingContext2D | null | undefined;

function canvasColor(color: string): ShadeLayer | null {
  if (probeContext === undefined) {
    try {
      const canvas = document.createElement('canvas');
      canvas.width = 1;
      canvas.height = 1;
      probeContext = canvas.getContext('2d', { willReadFrequently: true });
    } catch {
      probeContext = null;
    }
  }
  if (!probeContext) return null;
  probeContext.clearRect(0, 0, 1, 1);
  probeContext.fillStyle = '#000000';
  probeContext.fillStyle = color;
  probeContext.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = probeContext.getImageData(0, 0, 1, 1).data;
  return [r, g, b, a / 255];
}

/** Parses a computed CSS color, including the oklab() forms Tailwind 4 resolves to. */
export function parseCssColor(color: string): ShadeLayer | null {
  const value = color.trim();
  if (!value || value === 'transparent') return [0, 0, 0, 0];
  const match = RGB_PATTERN.exec(value);
  if (match) {
    const alpha = match[4] === undefined ? 1 : Number(match[4]) / (match[5] ? 100 : 1);
    return [Number(match[1]), Number(match[2]), Number(match[3]), alpha];
  }
  return canvasColor(value);
}

/**
 * Translucent fixed layers drawn over the page at a viewport point, topmost
 * first. Stops at the first opaque surface, which is the header itself.
 */
export function readShadeLayers(x: number, y: number): ShadeLayer[] {
  if (typeof document.elementsFromPoint !== 'function') return [];
  const layers: ShadeLayer[] = [];
  for (const element of document.elementsFromPoint(x, y)) {
    const style = getComputedStyle(element);
    const color = parseCssColor(style.backgroundColor);
    if (!color || color[3] <= 0) continue;
    if (color[3] >= 1) break;
    if (style.position === 'fixed') layers.push(color);
  }
  return layers;
}

/** Composites `layers` (topmost first) over an opaque `#rrggbb` color. */
export function compositeOverHex(color: string, layers: readonly ShadeLayer[]): string {
  let channels = [1, 3, 5].map((start) => parseInt(color.slice(start, start + 2), 16));
  for (let index = layers.length - 1; index >= 0; index -= 1) {
    const [r, g, b, alpha] = layers[index];
    const a = Math.min(Math.max(alpha, 0), 1);
    channels = channels.map((channel, i) => [r, g, b][i] * a + channel * (1 - a));
  }
  return `#${channels.map((channel) => Math.round(channel).toString(16).padStart(2, '0')).join('')}`;
}

/** Whether an opaque `#rrggbb` color needs light caption symbols to stay readable. */
export function isDarkHexColor(color: string): boolean {
  const [r, g, b] = [1, 3, 5].map((start) => parseInt(color.slice(start, start + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b < 140;
}

function layersKey(layers: readonly ShadeLayer[]): string {
  return layers.map((layer) => layer.map((n) => Math.round(n * 1000) / 1000).join(',')).join(';');
}

function layersFromKey(key: string): ShadeLayer[] {
  if (!key) return [];
  return key.split(';').map((layer) => layer.split(',').map(Number) as ShadeLayer);
}

/** Where the caption buttons sit: right of the title bar area, inside the header. */
function captionPoint(): [number, number] {
  return [window.innerWidth - 24, 12];
}

/**
 * The translucent layers currently drawn under the caption buttons, topmost
 * first. Rechecked once per frame after DOM changes, only while `enabled`.
 */
export function useTitleBarShadeLayers(enabled: boolean): ShadeLayer[] {
  const [key, setKey] = useState('');

  useEffect(() => {
    if (!enabled) {
      setKey('');
      return;
    }
    let frame = 0;
    const check = () => {
      frame = 0;
      setKey(layersKey(readShadeLayers(...captionPoint())));
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(check);
    };
    const observer = new MutationObserver(schedule);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['class', 'style'],
    });
    window.addEventListener('resize', schedule);
    schedule();
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', schedule);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [enabled]);

  return useMemo(() => layersFromKey(key), [key]);
}
