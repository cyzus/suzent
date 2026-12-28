const SVG_DATA_URI = 'data:image/svg+xml;base64,';
const PAINT = /\b(?:fill|stroke|stop-color)\s*[=:]\s*["']?\s*([^"';}>]+)/gi;
/** Luminance, out of 255, under which a mark is lost on the dark surfaces. */
const DARK_LUMINANCE = 60;

function isDarkPaint(paint: string): boolean {
  // Inside an <img>, currentColor has no page text colour to inherit and is black.
  if (paint === 'black' || paint === 'currentcolor') return true;
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/.exec(paint)?.[1];
  if (!hex) return false;
  const full = hex.length === 3 ? hex.replace(/./g, '$&$&') : hex;
  const [r, g, b] = [0, 2, 4].map((at) => parseInt(full.slice(at, at + 2), 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < DARK_LUMINANCE;
}

/** Whether an icon is an SVG drawn only in near-black, such as GitHub's or Notion's mark. */
export function isDarkMonochromeIcon(icon: string): boolean {
  if (!icon.startsWith(SVG_DATA_URI)) return false;
  let svg: string;
  try {
    svg = atob(icon.slice(SVG_DATA_URI.length));
  } catch {
    return false;
  }
  if (/<image\b/i.test(svg)) return false;
  return [...svg.matchAll(PAINT)]
    .map((match) => match[1].trim().toLowerCase())
    .filter((paint) => paint !== 'none' && paint !== 'transparent')
    .every(isDarkPaint);
}
