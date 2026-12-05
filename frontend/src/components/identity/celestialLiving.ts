/**
 * Inline animated companion to `celestialAvatar.ts` (v1) for the star-chart
 * orrery stage.
 *
 * Uses the exact same digest bytes, palette, and celestial geometry as
 * `celestialAvatar.ts` so every user's living IdentityStarChart centerpiece
 * matches their pinned v1 avatar, rendered frameless directly in the star
 * chart sky with theme-adaptive ink (`currentColor`) and canvas knockouts
 * (`var(--identity-chart-bg)`).
 *
 * `celestialAvatar.ts` itself remains untouched (with its circular medallion
 * frame) for small avatar/badge contexts and v1 byte determinism.
 */

const K = '#111111';
const INK = 'currentColor';
const BG = 'var(--identity-chart-bg)';
const ACCENTS = ['#FFE666', '#0066FF', '#A8E6A3', '#FF6B6B', '#C9B8FF'] as const;

export type CelestialKindName =
  | 'planet'
  | 'moon'
  | 'sun'
  | 'galaxy'
  | 'comet'
  | 'constellation'
  | 'eclipse'
  | 'binary';

export const CELESTIAL_KIND_NAMES: readonly CelestialKindName[] = [
  'planet',
  'moon',
  'sun',
  'galaxy',
  'comet',
  'constellation',
  'eclipse',
  'binary',
];

type Bytes = Uint8Array;

const f = (n: number): string => (Math.round(n * 10) / 10).toString();

interface IdFactory {
  next: (prefix: string) => string;
}

function createIds(scope: string): IdFactory {
  let seq = 0;
  return {
    next: (prefix: string) => {
      seq += 1;
      return `${scope}-${prefix}${seq}`;
    },
  };
}

function hatch(
  ids: IdFactory,
  angle: number,
  color = K,
  gap = 3.2,
  width = 1.2
): [string, string] {
  const id = ids.next('ht');
  return [
    id,
    `<pattern id="${id}" width="${gap}" height="${gap}" patternUnits="userSpaceOnUse" patternTransform="rotate(${angle})"><line x1="0" y1="0" x2="0" y2="${gap}" stroke="${color}" stroke-width="${width}"/></pattern>`,
  ];
}

function spark(x: number, y: number, s = 6, animated = true, color = INK): string {
  const a = s * 0.22;
  const path = `<path d="M0 ${f(-s)} L${f(a)} ${f(-a)} L${f(s)} 0 L${f(a)} ${f(a)} L0 ${f(s)} L${f(-a)} ${f(a)} L${f(-s)} 0 L${f(-a)} ${f(-a)} Z" fill="${color}"/>`;
  const inner = animated ? `<g class="suzent-cel-spark">${path}</g>` : path;
  return `<g transform="translate(${f(x)} ${f(y)})">${inner}</g>`;
}

function shaded(
  ids: IdFactory,
  cx: number,
  cy: number,
  r: number,
  acc: string,
  angle: number
): string {
  const [hid, pattern] = hatch(ids, angle, K);
  const clip = ids.next('c');
  return (
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${f(r + 2.8)}" fill="${BG}"/>` +
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${f(cx)}" cy="${f(cy)}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})"><circle cx="${f(cx + r * 0.6)}" cy="${f(cy + r * 0.5)}" r="${f(r * 1.05)}" fill="url(#${hid})"/></g>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="none" stroke="${INK}" stroke-width="2.2"/>`
  );
}

/** Wraps content so CSS animations rotate/scale cleanly about (cx, cy) across all engines. */
function pivot(cx: number, cy: number, cls: string, inner: string): string {
  return `<g transform="translate(${f(cx)} ${f(cy)})"><g class="${cls}"><g transform="translate(${f(-cx)} ${f(-cy)})">${inner}</g></g></g>`;
}

function drawPlanet(ids: IdFactory, d: Bytes, acc: string): string {
  const [px, py] = [64, 64];
  const pr = 17 + (d[1] % 6);
  const tilt = -35 + (d[2] % 70);
  const rx = pr + 20;
  const ry = rx * 0.3;
  const rot = `transform="rotate(${tilt} ${px} ${py})"`;
  const backRing = pivot(
    px,
    py,
    'suzent-cel-sway',
    `<path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 1 ${px + rx} ${py}" fill="none" stroke="${INK}" stroke-width="3" ${rot}/>`
  );
  const frontRing = pivot(
    px,
    py,
    'suzent-cel-sway',
    `<path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 0 ${px + rx} ${py}" fill="none" stroke="${BG}" stroke-width="5.6" ${rot}/>` +
      `<path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 0 ${px + rx} ${py}" fill="none" stroke="${INK}" stroke-width="3" ${rot}/>`
  );
  let s = backRing + shaded(ids, px, py, pr, acc, [0, 45, 90, 135][d[3] % 4]) + frontRing;
  if (d[4] % 2) {
    const mx = 98 - (d[5] % 10);
    const my = 30 + (d[6] % 10);
    s += `<g transform="translate(${mx} ${my})"><g class="suzent-cel-drift"><circle cx="0" cy="0" r="4" fill="${BG}" stroke="${INK}" stroke-width="1.6"/></g></g>`;
  }
  return s + spark(26 + (d[7] % 10), 30 + (d[8] % 8));
}

function drawMoon(ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 30];
  const phase = 10 + (d[1] % 26);
  const side = d[2] % 2 ? 1 : -1;
  const [hid, pattern] = hatch(ids, 45, INK, 3.0, 1.0);
  const clip = ids.next('m');
  let craters = '';
  for (let i = 0; i < 3; i++) {
    craters += `<circle cx="${cx + ((d[3 + i] % 30) - 15)}" cy="${cy + ((d[6 + i] % 30) - 15)}" r="${2 + (d[9 + i] % 4)}" fill="none" stroke="${K}" stroke-width="1.3"/>`;
  }
  const sx = side < 0 ? 100 - (d[20] % 14) : 28 + (d[20] % 14);
  const body =
    `<circle cx="${cx}" cy="${cy}" r="${r + 2.8}" fill="${BG}"/>` +
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${cx}" cy="${cy}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})">${craters}` +
    `<g class="suzent-cel-librate"><circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="${BG}"/><circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="url(#${hid})" opacity="0.45"/></g>` +
    `</g>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${INK}" stroke-width="2.2"/>`;
  return pivot(cx, cy, 'suzent-cel-rock', body) + spark(sx, 28 + (d[21] % 12), 7);
}

function drawSun(ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 17];
  const n = 8 + 2 * (d[1] % 5);
  const length = 13 + (d[2] % 6);
  let rays = '';
  for (let i = 0; i < n; i++) {
    const a = (2 * Math.PI * i) / n + (d[3] % 10) / 10;
    const l = i % 2 === 0 ? length : length * 0.6;
    rays += `<line x1="${f(cx + (r + 5) * Math.cos(a))}" y1="${f(cy + (r + 5) * Math.sin(a))}" x2="${f(cx + (r + 5 + l) * Math.cos(a))}" y2="${f(cy + (r + 5 + l) * Math.sin(a))}" stroke="${INK}" stroke-width="${i % 2 === 0 ? 2.6 : 1.6}" stroke-linecap="round"/>`;
  }
  const face =
    d[4] % 3 === 0
      ? pivot(
          cx,
          cy - 2.5,
          'suzent-cel-blink',
          `<rect x="${cx - 8}" y="${cy - 5}" width="5" height="5" rx="1.5" fill="${K}"/><rect x="${cx + 3}" y="${cy - 5}" width="5" height="5" rx="1.5" fill="${K}"/>`
        )
      : '';
  return (
    pivot(
      cx,
      cy,
      'suzent-cel-spin-ccw',
      `<circle cx="${cx}" cy="${cy}" r="${r + length + 10}" fill="none" stroke="${INK}" stroke-width="1" stroke-dasharray="1.5 3" opacity="0.6"/>`
    ) +
    pivot(cx, cy, 'suzent-cel-spin-slow', rays) +
    shaded(ids, cx, cy, r, acc, [0, 90][d[5] % 2]) +
    face
  );
}

function drawGalaxy(_ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy] = [64, 64];
  const arms = 2 + (d[1] % 2);
  const twist = 2.2 + (d[2] % 10) / 10;
  const rot = (d[3] * Math.PI) / 180;
  let s = '';
  for (let a = 0; a < arms; a++) {
    const points: string[] = [];
    for (let i = 0; i < 40; i++) {
      const t = i / 39;
      const ang = rot + (a * 2 * Math.PI) / arms + t * twist * Math.PI;
      const rr = 6 + t * 42;
      points.push(`${f(cx + rr * Math.cos(ang))},${f(cy + rr * Math.sin(ang) * 0.62)}`);
    }
    const pts = points.join(' ');
    s += `<polyline points="${pts}" fill="none" stroke="${BG}" stroke-width="${f(5.8 - a * 0.3)}" stroke-linecap="round" opacity="0.85"/>`;
    s += `<polyline points="${pts}" fill="none" stroke="${INK}" stroke-width="${f(3.2 - a * 0.3)}" stroke-linecap="round"/>`;
    for (let i = 0; i < 5; i++) {
      const t = ((d[5 + i + a * 5] % 90) + 5) / 100;
      const ang = rot + (a * 2 * Math.PI) / arms + t * twist * Math.PI + 0.25;
      const rr = 6 + t * 42;
      s += `<circle cx="${f(cx + rr * Math.cos(ang))}" cy="${f(cy + rr * Math.sin(ang) * 0.62)}" r="1.3" fill="${INK}"/>`;
    }
  }
  s += `<ellipse cx="${cx}" cy="${cy}" rx="11" ry="8" fill="${acc}" stroke="${INK}" stroke-width="2"/>`;
  s += spark(cx, cy, 5, false, acc === '#0066FF' ? '#FFFDF8' : K);
  return `<g transform="rotate(${-20 + (d[4] % 40)} 64 64)">${pivot(cx, cy, 'suzent-cel-spin-slow', s)}</g>`;
}

function drawComet(ids: IdFactory, d: Bytes, acc: string): string {
  const a = ((200 + (d[1] % 50)) * Math.PI) / 180;
  const hx = 64 + 16 * Math.cos(a + Math.PI);
  const hy = 64 + 16 * Math.sin(a + Math.PI);
  const strands: [number, number][] = [
    [4.5, 0],
    [2.4, -9],
    [2.4, 9],
    [1.4, -17],
    [1.4, 17],
  ];
  let tail = '';
  strands.forEach(([width, off], i) => {
    const length = 56 - i * 6;
    const ox = -Math.sin(a) * off;
    const oy = Math.cos(a) * off;
    const dash = i < 3 ? '' : ' stroke-dasharray="2 3" class="suzent-cel-stream"';
    tail += `<line x1="${f(hx + ox * 0.25)}" y1="${f(hy + oy * 0.25)}" x2="${f(hx + length * Math.cos(a) + ox)}" y2="${f(hy + length * Math.sin(a) + oy)}" stroke="${INK}" stroke-width="${width}" stroke-linecap="round"${dash}/>`;
  });
  return (
    `<g class="suzent-cel-drift">${tail}${shaded(ids, hx, hy, 17, acc, 45)}</g>` +
    spark(hx - 26 * Math.cos(a), hy - 26 * Math.sin(a), 6)
  );
}

function drawConstellation(_ids: IdFactory, d: Bytes, acc: string): string {
  const n = 5 + (d[1] % 3);
  const points: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    points.push([30 + ((d[2 + i] * 5) % 68), 30 + ((d[10 + i] * 7) % 68)]);
  }
  points.sort((p, q) => p[0] + p[1] * 0.3 - (q[0] + q[1] * 0.3));
  const bright = d[20] % n;
  const polyPoints = points.map(([x, y]) => `${x},${y}`).join(' ');
  const innerSparkColor = acc === '#0066FF' ? '#FFFDF8' : K;
  let s =
    `<polyline points="${polyPoints}" fill="none" stroke="${INK}" stroke-width="2.2" stroke-dasharray="4 3" stroke-linecap="round"/>` +
    `<polyline points="${polyPoints}" fill="none" stroke="${acc}" stroke-width="2.6" stroke-dasharray="14 140" stroke-linecap="round" class="suzent-cel-constellation-pulse"/>`;
  points.forEach(([x, y], i) => {
    if (i === bright) {
      s +=
        `<circle cx="${x}" cy="${y}" r="13.5" fill="${BG}"/>` +
        `<circle cx="${x}" cy="${y}" r="11" fill="${acc}" stroke="${INK}" stroke-width="2.2"/>` +
        spark(x, y, 6, true, innerSparkColor);
    } else if (i % 2) {
      s += spark(x, y, 7 + (d[25 + i] % 3));
    } else {
      s += `<circle cx="${x}" cy="${y}" r="${3.8 + (d[25 + i] % 2)}" fill="${INK}"/>`;
    }
  });
  return s;
}

function drawEclipse(_ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 24];
  const offset = 7 + (d[1] % 6);
  const a = (d[2] * 1.4 * Math.PI) / 180;
  const classes = ['suzent-cel-spin-slow', 'suzent-cel-spin-ccw', 'suzent-cel-spin-glacial'];
  let corona = '';
  for (let i = 0; i < 3; i++) {
    corona += pivot(
      cx,
      cy,
      classes[i],
      `<circle cx="${cx}" cy="${cy}" r="${r + 4 + i * 5}" fill="none" stroke="${INK}" stroke-width="${f(1.4 - i * 0.3)}" stroke-dasharray="${1 + i} ${3 + i}"/>`
    );
  }
  return (
    corona +
    `<circle cx="${cx}" cy="${cy}" r="${r + 2.5}" fill="${BG}"/>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}" stroke="${INK}" stroke-width="2"/>` +
    `<g class="suzent-cel-librate-subtle"><circle cx="${f(cx + offset * Math.cos(a))}" cy="${f(cy + offset * Math.sin(a))}" r="${r - 1}" fill="${BG}" stroke="${INK}" stroke-width="1.6"/></g>` +
    spark(24 + (d[3] % 10), 26 + (d[4] % 10), 6)
  );
}

function drawBinary(ids: IdFactory, d: Bytes, acc: string): string {
  const tilt = d[1] * 1.4;
  const t = (tilt * Math.PI) / 180;
  const second =
    ACCENTS[(ACCENTS.indexOf(acc as (typeof ACCENTS)[number]) + 1 + (d[2] % 3)) % ACCENTS.length];
  const pair =
    shaded(ids, 64 - 18 * Math.cos(t), 64 - 18 * Math.sin(t), 14, acc, 45) +
    shaded(ids, 64 + 24 * Math.cos(t), 64 + 24 * Math.sin(t), 9, second, 135);
  return (
    `<g transform="rotate(${f(tilt)} 64 64)"><ellipse cx="64" cy="64" rx="42" ry="16" fill="none" stroke="${INK}" stroke-width="1.4" stroke-dasharray="3 3"/>` +
    `<ellipse cx="64" cy="64" rx="22" ry="8" fill="none" stroke="${INK}" stroke-width="1"/></g>` +
    pivot(64, 64, 'suzent-cel-spin-slow', pair)
  );
}

const DRAWERS = [
  drawPlanet,
  drawMoon,
  drawSun,
  drawGalaxy,
  drawComet,
  drawConstellation,
  drawEclipse,
  drawBinary,
] as const;

export interface CelestialLivingResult {
  kindName: CelestialKindName;
  /** Frameless inner SVG markup designed for a `0 0 128 128` coordinate box. */
  innerMarkup: string;
}

/**
 * Produces frameless inline `<g>` markup for the 128x128 living celestial body
 * with scoped defs IDs so it floats directly inside `IdentityStarChart`'s sky.
 */
export function celestialLivingMarkup(
  digest: Bytes,
  scopeId: string,
  kind?: number
): CelestialLivingResult {
  const acc = ACCENTS[digest[0] % ACCENTS.length];
  const idx = kind ?? digest[31] % DRAWERS.length;
  const ids = createIds(scopeId);
  const content = DRAWERS[idx](ids, digest, acc);
  return {
    kindName: CELESTIAL_KIND_NAMES[idx],
    innerMarkup: `<g data-celestial-scope="${scopeId}">${content}</g>`,
  };
}
