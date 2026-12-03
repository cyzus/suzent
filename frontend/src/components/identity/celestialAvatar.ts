/**
 * Draws the default identity avatar from a user key: a small engraved
 * star chart. The key's hash picks one of eight celestial bodies, then its
 * colors, angles, moons and stars.
 *
 * These rules are the avatar's "celestial" style, version 1. A profile pins
 * the version it was drawn with, so changing anything here that alters the
 * output needs a new version, never an edit in place.
 */

const K = '#111111';
const CARD = '#FFFDF8';
const ACCENTS = ['#FFE666', '#0066FF', '#A8E6A3', '#FF6B6B', '#C9B8FF'];

type Bytes = Uint8Array;

let nextId = 0;
function uid(prefix: string): string {
  nextId += 1;
  return `${prefix}${nextId}`;
}

const f = (n: number): string => (Math.round(n * 10) / 10).toString();

function hatch(angle: number, gap = 3.2, width = 1.2): [string, string] {
  const id = uid('ht');
  return [
    id,
    `<pattern id="${id}" width="${gap}" height="${gap}" patternUnits="userSpaceOnUse" patternTransform="rotate(${angle})"><line x1="0" y1="0" x2="0" y2="${gap}" stroke="${K}" stroke-width="${width}"/></pattern>`,
  ];
}

function spark(x: number, y: number, s = 6): string {
  const a = s * 0.22;
  return `<path d="M${f(x)} ${f(y - s)} L${f(x + a)} ${f(y - a)} L${f(x + s)} ${f(y)} L${f(x + a)} ${f(y + a)} L${f(x)} ${f(y + s)} L${f(x - a)} ${f(y + a)} L${f(x - s)} ${f(y)} L${f(x - a)} ${f(y - a)} Z" fill="${K}"/>`;
}

function stars(d: Bytes, avoid: [number, number, number][], n = 6, off = 7): string {
  let out = '';
  for (let i = 0; i < n; i++) {
    const sx = 12 + ((d[off + i] * 7) % 104);
    const sy = 12 + ((d[off + n + i] * 11) % 104);
    if (avoid.some(([ax, ay, ar]) => (sx - ax) ** 2 + (sy - ay) ** 2 < ar ** 2)) continue;
    out += `<circle cx="${sx}" cy="${sy}" r="${(0.9 + (d[off + i] % 3) * 0.45).toFixed(2)}" fill="${K}"/>`;
  }
  return out;
}

function shaded(cx: number, cy: number, r: number, acc: string, angle: number): string {
  const [hid, pattern] = hatch(angle);
  const clip = uid('c');
  return (
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${f(cx)}" cy="${f(cy)}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})"><circle cx="${f(cx + r * 0.6)}" cy="${f(cy + r * 0.5)}" r="${f(r * 1.05)}" fill="url(#${hid})"/></g>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="none" stroke="${K}" stroke-width="2.2"/>`
  );
}

function planet(d: Bytes, acc: string): string {
  const [px, py] = [64, 64];
  const pr = 17 + (d[1] % 6);
  const tilt = -35 + (d[2] % 70);
  const rx = pr + 20;
  const ry = rx * 0.3;
  const rot = `transform="rotate(${tilt} ${px} ${py})"`;
  let s =
    stars(d, [[px, py, rx + 4]]) +
    `<path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 1 ${px + rx} ${py}" fill="none" stroke="${K}" stroke-width="3" ${rot}/>` +
    shaded(px, py, pr, acc, [0, 45, 90, 135][d[3] % 4]) +
    `<path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 0 ${px + rx} ${py}" fill="none" stroke="${K}" stroke-width="3" ${rot}/>`;
  if (d[4] % 2) {
    s += `<circle cx="${98 - (d[5] % 10)}" cy="${30 + (d[6] % 10)}" r="4" fill="${CARD}" stroke="${K}" stroke-width="1.6"/>`;
  }
  return s + spark(26 + (d[7] % 10), 30 + (d[8] % 8));
}

function moon(d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 30];
  const phase = 10 + (d[1] % 26);
  const side = d[2] % 2 ? 1 : -1;
  const [hid, pattern] = hatch(45, 3.0, 1.1);
  const clip = uid('m');
  let craters = '';
  for (let i = 0; i < 3; i++) {
    craters += `<circle cx="${cx + ((d[3 + i] % 30) - 15)}" cy="${cy + ((d[6 + i] % 30) - 15)}" r="${2 + (d[9 + i] % 4)}" fill="none" stroke="${K}" stroke-width="1.3"/>`;
  }
  const sx = side < 0 ? 100 - (d[20] % 14) : 28 + (d[20] % 14);
  return (
    stars(d, [[cx, cy, r + 8]], 6, 12) +
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${cx}" cy="${cy}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})">${craters}<circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="${CARD}"/><circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="url(#${hid})"/></g>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${K}" stroke-width="2.2"/>` +
    spark(sx, 28 + (d[21] % 12), 7)
  );
}

function sun(d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 17];
  const n = 8 + 2 * (d[1] % 5);
  const length = 13 + (d[2] % 6);
  let rays = '';
  for (let i = 0; i < n; i++) {
    const a = (2 * Math.PI * i) / n + (d[3] % 10) / 10;
    const l = i % 2 === 0 ? length : length * 0.6;
    rays += `<line x1="${f(cx + (r + 5) * Math.cos(a))}" y1="${f(cy + (r + 5) * Math.sin(a))}" x2="${f(cx + (r + 5 + l) * Math.cos(a))}" y2="${f(cy + (r + 5 + l) * Math.sin(a))}" stroke="${K}" stroke-width="${i % 2 === 0 ? 2.6 : 1.6}" stroke-linecap="round"/>`;
  }
  // Now and then the sun wears the Suzent logo's eyes.
  const face =
    d[4] % 3 === 0
      ? `<rect x="${cx - 8}" y="${cy - 5}" width="5" height="5" rx="1.5" fill="${K}"/><rect x="${cx + 3}" y="${cy - 5}" width="5" height="5" rx="1.5" fill="${K}"/>`
      : '';
  return (
    `<circle cx="${cx}" cy="${cy}" r="${r + length + 12}" fill="none" stroke="${K}" stroke-width="1" stroke-dasharray="1.5 3"/>` +
    rays +
    shaded(cx, cy, r, acc, [0, 90][d[5] % 2]) +
    face
  );
}

function galaxy(d: Bytes, acc: string): string {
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
    s += `<polyline points="${points.join(' ')}" fill="none" stroke="${K}" stroke-width="${f(3.2 - a * 0.3)}" stroke-linecap="round"/>`;
    for (let i = 0; i < 5; i++) {
      const t = ((d[5 + i + a * 5] % 90) + 5) / 100;
      const ang = rot + (a * 2 * Math.PI) / arms + t * twist * Math.PI + 0.25;
      const rr = 6 + t * 42;
      s += `<circle cx="${f(cx + rr * Math.cos(ang))}" cy="${f(cy + rr * Math.sin(ang) * 0.62)}" r="1.3" fill="${K}"/>`;
    }
  }
  s += `<ellipse cx="${cx}" cy="${cy}" rx="11" ry="8" fill="${acc}" stroke="${K}" stroke-width="2"/>`;
  s += spark(cx, cy, 5);
  return `<g transform="rotate(${-20 + (d[4] % 40)} 64 64)">${s}</g>`;
}

function comet(d: Bytes, acc: string): string {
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
    const length = 58 - i * 6;
    const ox = -Math.sin(a) * off;
    const oy = Math.cos(a) * off;
    const dash = i < 3 ? '' : ' stroke-dasharray="2 3"';
    tail += `<line x1="${f(hx + ox * 0.25)}" y1="${f(hy + oy * 0.25)}" x2="${f(hx + length * Math.cos(a) + ox)}" y2="${f(hy + length * Math.sin(a) + oy)}" stroke="${K}" stroke-width="${width}" stroke-linecap="round"${dash}/>`;
  });
  return (
    stars(d, [[64, 64, 40]], 7) +
    tail +
    shaded(hx, hy, 17, acc, 45) +
    spark(hx - 26 * Math.cos(a), hy - 26 * Math.sin(a), 6)
  );
}

function constellation(d: Bytes, acc: string): string {
  const n = 5 + (d[1] % 3);
  const points: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    points.push([30 + ((d[2 + i] * 5) % 68), 30 + ((d[10 + i] * 7) % 68)]);
  }
  points.sort((p, q) => p[0] + p[1] * 0.3 - (q[0] + q[1] * 0.3));
  const bright = d[20] % n;
  let s = `<polyline points="${points.map(([x, y]) => `${x},${y}`).join(' ')}" fill="none" stroke="${K}" stroke-width="2.2" stroke-dasharray="4 3" stroke-linecap="round"/>`;
  points.forEach(([x, y], i) => {
    if (i === bright) {
      s +=
        `<circle cx="${x}" cy="${y}" r="11" fill="${acc}" stroke="${K}" stroke-width="2.2"/>` +
        spark(x, y, 6);
    } else if (i % 2) {
      s += spark(x, y, 7 + (d[25 + i] % 3));
    } else {
      s += `<circle cx="${x}" cy="${y}" r="${3.8 + (d[25 + i] % 2)}" fill="${K}"/>`;
    }
  });
  return (
    stars(
      d,
      points.map(([x, y]) => [x, y, 9]),
      5,
      14
    ) + s
  );
}

function eclipse(d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 24];
  const offset = 7 + (d[1] % 6);
  const a = (d[2] * 1.4 * Math.PI) / 180;
  let corona = '';
  for (let i = 0; i < 3; i++) {
    corona += `<circle cx="${cx}" cy="${cy}" r="${r + 4 + i * 5}" fill="none" stroke="${K}" stroke-width="${f(1.4 - i * 0.3)}" stroke-dasharray="${1 + i} ${3 + i}"/>`;
  }
  return (
    corona +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}" stroke="${K}" stroke-width="2"/>` +
    `<circle cx="${f(cx + offset * Math.cos(a))}" cy="${f(cy + offset * Math.sin(a))}" r="${r - 1}" fill="${K}"/>` +
    spark(28 + (d[3] % 12), 30 + (d[4] % 10), 6)
  );
}

function binary(d: Bytes, acc: string): string {
  const tilt = d[1] * 1.4;
  const t = (tilt * Math.PI) / 180;
  const second = ACCENTS[(ACCENTS.indexOf(acc) + 1 + (d[2] % 3)) % ACCENTS.length];
  return (
    stars(d, [[64, 64, 44]], 6) +
    `<g transform="rotate(${f(tilt)} 64 64)"><ellipse cx="64" cy="64" rx="42" ry="16" fill="none" stroke="${K}" stroke-width="1.4" stroke-dasharray="3 3"/>` +
    `<ellipse cx="64" cy="64" rx="22" ry="8" fill="none" stroke="${K}" stroke-width="1"/></g>` +
    shaded(64 - 18 * Math.cos(t), 64 - 18 * Math.sin(t), 14, acc, 45) +
    shaded(64 + 24 * Math.cos(t), 64 + 24 * Math.sin(t), 9, second, 135)
  );
}

export const CELESTIAL_KINDS = [
  planet,
  moon,
  sun,
  galaxy,
  comet,
  constellation,
  eclipse,
  binary,
] as const;

/** The avatar's SVG markup for a 32-byte digest of the user key. */
export function celestialSvg(digest: Bytes, kind?: number): string {
  const acc = ACCENTS[digest[0] % ACCENTS.length];
  const draw = CELESTIAL_KINDS[kind ?? digest[31] % CELESTIAL_KINDS.length];
  const clip = uid('f');
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs><clipPath id="${clip}"><circle cx="64" cy="64" r="60"/></clipPath></defs>` +
    `<circle cx="64" cy="64" r="61" fill="${CARD}" stroke="${K}" stroke-width="2.5"/>` +
    `<g clip-path="url(#${clip})">${draw(digest, acc)}</g></svg>`
  );
}

/** sha256("sky" + key bytes): the digest the drawing reads from. */
export async function celestialDigest(userKeyHex: string): Promise<Bytes> {
  const key = new Uint8Array(userKeyHex.match(/../g)?.map((h) => parseInt(h, 16)) ?? []);
  const data = new Uint8Array(3 + key.length);
  data.set(new TextEncoder().encode('sky'));
  data.set(key, 3);
  return new Uint8Array(await crypto.subtle.digest('SHA-256', data));
}
