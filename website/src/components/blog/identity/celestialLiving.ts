/**
 * Frameless living companion to `celestialAvatar.ts` (v1) for the star-chart
 * stage.
 *
 * Uses the exact same digest bytes, palette, and celestial species as
 * `celestialAvatar.ts` while floating frameless in the star-chart sky with
 * theme-adaptive ink (`currentColor`), canvas knockouts
 * (`var(--identity-chart-bg)`), true 3D in-plane galaxy rotation, and
 * species-specific hover/click wake animations.
 *
 * `celestialAvatar.ts` itself remains untouched (with its circular medallion
 * frame) for small avatar/badge contexts and v1 byte determinism.
 */

const K = "#111111";
const INK = "currentColor";
const BG = "var(--identity-chart-bg)";
const ACCENTS = [
  "#FFE666",
  "#0066FF",
  "#A8E6A3",
  "#FF6B6B",
  "#C9B8FF",
] as const;

export type CelestialKindName =
  | "planet"
  | "moon"
  | "sun"
  | "galaxy"
  | "comet"
  | "constellation"
  | "eclipse"
  | "binary";

export const CELESTIAL_KIND_NAMES: readonly CelestialKindName[] = [
  "planet",
  "moon",
  "sun",
  "galaxy",
  "comet",
  "constellation",
  "eclipse",
  "binary",
];

export interface CelestialMeta {
  /** Planet ring tilt in degrees (-35..34). */
  planetTiltDeg: number;
  /** Comet tail direction in radians (200..249 deg). */
  cometTailRad: number;
  /** Galaxy disk tilt in degrees (-20..19). */
  galaxyDiskTiltDeg: number;
  /** Binary orbital axis tilt in degrees. */
  binaryTiltDeg: number;
  /** Binary initial pair angle in radians. */
  binaryRad: number;
  /** Constellation star positions in 128x128 local celestial space. */
  constellationLocalStars: readonly [number, number][];
}

export interface CelestialLivingResult {
  kindName: CelestialKindName;
  /** Frameless inner SVG markup designed for a `0 0 128 128` coordinate box. */
  innerMarkup: string;
  /** Digest-derived geometry shared with the star-chart companion & connection layers. */
  meta: CelestialMeta;
}

export interface CelestialAnimState {
  runningTime: number;
  open: number;
  spinDeg: number;
  phase: number;
  pulseAge: number;
  active: boolean;
  centerX: number;
  centerY: number;
  scale: number;
}

export interface CelestialAnimOutput {
  binaryStar1: [number, number];
  binaryStar2: [number, number];
}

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
  width = 1.2,
): [string, string] {
  const id = ids.next("ht");
  return [
    id,
    `<pattern id="${id}" width="${gap}" height="${gap}" patternUnits="userSpaceOnUse" patternTransform="rotate(${angle})"><line x1="0" y1="0" x2="0" y2="${gap}" stroke="${color}" stroke-width="${width}"/></pattern>`,
  ];
}

export function sparkPathD(s = 6, sharp = 0.22): string {
  const a = s * sharp;
  return `M0 ${f(-s)} L${f(a)} ${f(-a)} L${f(s)} 0 L${f(a)} ${f(a)} L0 ${f(s)} L${f(-a)} ${f(a)} L${f(-s)} 0 L${f(-a)} ${f(-a)} Z`;
}

function spark(
  x: number,
  y: number,
  s = 6,
  animated = true,
  color = INK,
): string {
  const path = `<path d="${sparkPathD(s)}" fill="${color}"/>`;
  const inner = animated ? `<g class="suzent-cel-spark">${path}</g>` : path;
  return `<g transform="translate(${f(x)} ${f(y)})">${inner}</g>`;
}

function shaded(
  ids: IdFactory,
  cx: number,
  cy: number,
  r: number,
  acc: string,
  angle: number,
): string {
  const [hid, pattern] = hatch(ids, angle, K);
  const clip = ids.next("c");
  return (
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${f(r + 2.8)}" fill="${BG}"/>` +
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${f(cx)}" cy="${f(cy)}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})"><circle cx="${f(cx + r * 0.6)}" cy="${f(cy + r * 0.5)}" r="${f(r * 1.05)}" fill="url(#${hid})"/></g>` +
    `<circle cx="${f(cx)}" cy="${f(cy)}" r="${r}" fill="none" stroke="${INK}" stroke-width="2.2"/>`
  );
}

function constellationPoints(d: Bytes): [number, number][] {
  const n = 5 + (d[1] % 3);
  const points: [number, number][] = [];
  for (let i = 0; i < n; i++) {
    points.push([30 + ((d[2 + i] * 5) % 68), 30 + ((d[10 + i] * 7) % 68)]);
  }
  points.sort((p, q) => p[0] + p[1] * 0.3 - (q[0] + q[1] * 0.3));
  return points;
}

function drawPlanet(ids: IdFactory, d: Bytes, acc: string): string {
  const [px, py] = [64, 64];
  const pr = 17 + (d[1] % 6);
  const tilt = -35 + (d[2] % 70);
  const rx = pr + 20;
  const ry = rx * 0.3;
  const rot = `rotate(${tilt} ${px} ${py})`;
  const backRing = `<g class="cel-p-ring-back" data-tilt="${tilt}" data-rx="${rx}" data-ry="${f(ry)}" transform="${rot}"><path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 1 ${px + rx} ${py}" fill="none" stroke="${INK}" stroke-width="3"/></g>`;
  const frontRing = `<g class="cel-p-ring-front" transform="${rot}"><path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 0 ${px + rx} ${py}" fill="none" stroke="${BG}" stroke-width="5.6"/><path d="M${px - rx} ${py} A${rx} ${f(ry)} 0 0 0 ${px + rx} ${py}" fill="none" stroke="${INK}" stroke-width="3"/><circle class="cel-p-glint" cx="${px - rx}" cy="${py}" r="2.6" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="0"/></g>`;
  let s =
    backRing +
    shaded(ids, px, py, pr, acc, [0, 45, 90, 135][d[3] % 4]) +
    frontRing;
  if (d[4] % 2) {
    const mx = 98 - (d[5] % 10);
    const my = 30 + (d[6] % 10);
    s += `<g class="cel-p-mini" transform="translate(${mx} ${my})"><circle cx="0" cy="0" r="4" fill="${BG}" stroke="${INK}" stroke-width="1.6"/></g>`;
  }
  return s + spark(26 + (d[7] % 10), 30 + (d[8] % 8));
}

function drawMoon(ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 27];
  const phase = 9 + (d[1] % 22);
  const side = d[2] % 2 ? 1 : -1;
  const [hid, pattern] = hatch(ids, 45, INK, 3.0, 1.0);
  const clip = ids.next("m");
  let craters = "";
  for (let i = 0; i < 3; i++) {
    craters += `<circle cx="${cx + ((d[3 + i] % 24) - 12)}" cy="${cy + ((d[6 + i] % 24) - 12)}" r="${f(1.8 + (d[9 + i] % 3.5))}" fill="none" stroke="${K}" stroke-width="1.2"/>`;
  }
  return (
    `<circle class="cel-mn-halo" cx="${cx}" cy="${cy}" r="${r + 10}" fill="none" stroke="${INK}" stroke-width="0.8" stroke-dasharray="1.5 4.5" opacity="0.32"/>` +
    `<g class="cel-mn-rock">` +
    `<circle cx="${cx}" cy="${cy}" r="${r + 2.8}" fill="${BG}"/>` +
    `<defs>${pattern}<clipPath id="${clip}"><circle cx="${cx}" cy="${cy}" r="${r}"/></clipPath></defs>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}"/>` +
    `<g clip-path="url(#${clip})">${craters}` +
    `<g class="cel-mn-phase" data-side="${side}"><circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="${BG}"/><circle cx="${cx + side * phase}" cy="${cy}" r="${r}" fill="url(#${hid})" opacity="0.42"/></g>` +
    `</g>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${INK}" stroke-width="2.2"/>` +
    `</g>`
  );
}

function drawSun(ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 17];
  const n = 8 + 2 * (d[1] % 5);
  const length = 13 + (d[2] % 6);
  let rays = "";
  for (let i = 0; i < n; i++) {
    const a = (2 * Math.PI * i) / n + (d[3] % 10) / 10;
    const l = i % 2 === 0 ? length : length * 0.6;
    rays += `<line class="cel-sn-ray" data-a="${a.toFixed(4)}" data-l="${f(l)}" data-even="${i % 2 === 0 ? 1 : 0}" x1="${f(cx + (r + 5) * Math.cos(a))}" y1="${f(cy + (r + 5) * Math.sin(a))}" x2="${f(cx + (r + 5 + l) * Math.cos(a))}" y2="${f(cy + (r + 5 + l) * Math.sin(a))}" stroke="${INK}" stroke-width="${i % 2 === 0 ? 2.6 : 1.6}" stroke-linecap="round"/>`;
  }
  const face =
    d[4] % 3 === 0
      ? `<g class="cel-sn-eyes" transform="translate(${cx} ${f(cy - 2.5)})"><rect x="-8" y="-2.5" width="5" height="5" rx="1.5" fill="${K}"/><rect x="3" y="-2.5" width="5" height="5" rx="1.5" fill="${K}"/></g>`
      : "";
  return (
    `<circle class="cel-sn-halo" cx="${cx}" cy="${cy}" r="${r + length + 10}" fill="none" stroke="${INK}" stroke-width="1" stroke-dasharray="1.5 3" opacity="0.6"/>` +
    `<g class="cel-sn-rays">${rays}</g>` +
    shaded(ids, cx, cy, r, acc, [0, 90][d[5] % 2]) +
    face
  );
}

function drawGalaxy(_ids: IdFactory, d: Bytes, acc: string): string {
  const arms = 2 + (d[1] % 2);
  const twist = 2.2 + (d[2] % 10) / 10;
  const rot0 = (d[3] * Math.PI) / 180;
  const diskTilt = -20 + (d[4] % 40);
  let s = "";
  // Draw in circular local coordinates, rotate inside `.cel-gx-spin`, then squash & tilt
  // so the spiral disk rotates in its true 3D tilted plane instead of wobbling like a propeller.
  for (let a = 0; a < arms; a++) {
    const points: string[] = [];
    for (let i = 0; i < 44; i++) {
      const t = i / 43;
      const ang = rot0 + (a * 2 * Math.PI) / arms + t * twist * Math.PI;
      const rr = 7 + t * 39;
      points.push(`${f(rr * Math.cos(ang))},${f(rr * Math.sin(ang))}`);
    }
    const pts = points.join(" ");
    s += `<polyline points="${pts}" fill="none" stroke="${BG}" stroke-width="${f(6.2 - a * 0.3)}" stroke-linecap="round" opacity="0.88"/>`;
    s += `<polyline points="${pts}" fill="none" stroke="${INK}" stroke-width="${f(3.0 - a * 0.25)}" stroke-linecap="round"/>`;
    for (let i = 0; i < 6; i++) {
      const t = ((d[5 + i + a * 5] % 86) + 8) / 100;
      const ang = rot0 + (a * 2 * Math.PI) / arms + t * twist * Math.PI + 0.28;
      const rr = 7 + t * 39;
      s += `<circle cx="${f(rr * Math.cos(ang))}" cy="${f(rr * Math.sin(ang))}" r="1.45" fill="${INK}"/>`;
    }
  }
  const coreSparkColor = acc === "#0066FF" ? "#FFFDF8" : K;
  return (
    `<g transform="translate(64 64) rotate(${diskTilt}) scale(1 0.54)">` +
    `<g class="cel-gx-spin">${s}</g>` +
    `<circle cx="0" cy="0" r="11.5" fill="${acc}" stroke="${INK}" stroke-width="2.2"/>` +
    `</g>` +
    `<g class="cel-gx-core" transform="translate(64 64)"><path d="${sparkPathD(5.5, 0.2)}" fill="${coreSparkColor}"/></g>`
  );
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
  let tail = "";
  strands.forEach(([width, off], i) => {
    const length = 54 - i * 6;
    const ox = -Math.sin(a) * off;
    const oy = Math.cos(a) * off;
    const dash = i < 3 ? "" : ' stroke-dasharray="3 4"';
    tail += `<line class="cel-cm-strand" data-i="${i}" x1="${f(hx + ox * 0.25)}" y1="${f(hy + oy * 0.25)}" x2="${f(hx + length * Math.cos(a) + ox)}" y2="${f(hy + length * Math.sin(a) + oy)}" stroke="${INK}" stroke-width="${width}" stroke-linecap="round"${dash}/>`;
  });
  const sparks = [0, 1, 2]
    .map(
      (i) =>
        `<circle class="cel-cm-dust" data-i="${i}" cx="${f(hx)}" cy="${f(hy)}" r="${f(1.7 - i * 0.3)}" fill="${INK}" opacity="0"/>`,
    )
    .join("");
  return (
    `<g class="cel-cm-whole" data-a="${a.toFixed(4)}" data-hx="${f(hx)}" data-hy="${f(hy)}">${tail}${sparks}${shaded(ids, hx, hy, 17, acc, 45)}</g>` +
    spark(hx - 26 * Math.cos(a), hy - 26 * Math.sin(a), 6)
  );
}

function drawConstellation(_ids: IdFactory, d: Bytes, acc: string): string {
  const points = constellationPoints(d);
  const bright = d[20] % points.length;
  const polyPoints = points.map(([x, y]) => `${x},${y}`).join(" ");
  const innerSparkColor = acc === "#0066FF" ? "#FFFDF8" : K;
  let s =
    `<polyline points="${polyPoints}" fill="none" stroke="${INK}" stroke-width="2.2" stroke-dasharray="4 3" stroke-linecap="round"/>` +
    `<polyline class="cel-cn-pulse" points="${polyPoints}" fill="none" stroke="#FFE666" stroke-width="3" stroke-dasharray="22 180" stroke-linecap="round" opacity="0"/>`;
  points.forEach(([x, y], i) => {
    if (i === bright) {
      s +=
        `<g class="cel-cn-star" data-bright="1" data-i="${i}" data-x="${x}" data-y="${y}">` +
        `<circle cx="${x}" cy="${y}" r="13.5" fill="${BG}"/>` +
        `<circle cx="${x}" cy="${y}" r="11" fill="${acc}" stroke="${INK}" stroke-width="2.2"/>` +
        `<g transform="translate(${x} ${y})"><path d="${sparkPathD(6)}" fill="${innerSparkColor}"/></g>` +
        `</g>`;
    } else if (i % 2) {
      s += `<g class="cel-cn-star" data-i="${i}" data-x="${x}" data-y="${y}" transform="translate(${x} ${y})"><path d="${sparkPathD(7 + (d[25 + i] % 3))}" fill="${INK}"/></g>`;
    } else {
      s += `<g class="cel-cn-star" data-i="${i}" data-x="${x}" data-y="${y}" transform="translate(${x} ${y})"><circle cx="0" cy="0" r="${f(3.8 + (d[25 + i] % 2))}" fill="${INK}"/></g>`;
    }
  });
  return s;
}

function drawEclipse(_ids: IdFactory, d: Bytes, acc: string): string {
  const [cx, cy, r] = [64, 64, 23];
  const offset = 7 + (d[1] % 6);
  const a = (d[2] * 1.4 * Math.PI) / 180;
  let corona = "";
  for (let i = 0; i < 3; i++) {
    corona += `<circle class="cel-ec-corona" data-i="${i}" cx="${cx}" cy="${cy}" r="${f(r + 4.5 + i * 5.2)}" fill="none" stroke="${INK}" stroke-width="${f(1.3 - i * 0.28)}" stroke-dasharray="${1 + i} ${f(3.2 + i)}"/>`;
  }
  const fx = cx - Math.cos(a) * r;
  const fy = cy - Math.sin(a) * r;
  return (
    corona +
    `<circle cx="${cx}" cy="${cy}" r="${r + 2.5}" fill="${BG}"/>` +
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${acc}" stroke="${INK}" stroke-width="2"/>` +
    `<circle class="cel-ec-occ" data-ox="${f(offset * Math.cos(a))}" data-oy="${f(offset * Math.sin(a))}" cx="${f(cx + offset * Math.cos(a))}" cy="${f(cy + offset * Math.sin(a))}" r="${f(r - 0.8)}" fill="${BG}" stroke="${INK}" stroke-width="1.6"/>` +
    `<g class="cel-ec-diamond" data-fx="${f(fx)}" data-fy="${f(fy)}" transform="translate(${f(fx)} ${f(fy)}) scale(0)">` +
    `<circle cx="0" cy="0" r="3.2" fill="#FFFDF8" opacity="0.9"/>` +
    `<path d="${sparkPathD(9.5, 0.14)}" fill="#FFFDF8" stroke="${INK}" stroke-width="0.7"/>` +
    `</g>` +
    spark(24 + (d[3] % 10), 26 + (d[4] % 10), 5.5)
  );
}

function drawBinary(ids: IdFactory, d: Bytes, acc: string): string {
  const tilt = d[1] * 1.4;
  const t = (tilt * Math.PI) / 180;
  const second =
    ACCENTS[
      (ACCENTS.indexOf(acc as (typeof ACCENTS)[number]) + 1 + (d[2] % 3)) %
        ACCENTS.length
    ];
  const pair =
    shaded(ids, 64 - 18 * Math.cos(t), 64 - 18 * Math.sin(t), 14, acc, 45) +
    shaded(ids, 64 + 24 * Math.cos(t), 64 + 24 * Math.sin(t), 9, second, 135);
  return (
    `<g class="cel-bn-orb" data-tilt="${f(tilt)}" transform="rotate(${f(tilt)} 64 64)"><ellipse cx="64" cy="64" rx="42" ry="16" fill="none" stroke="${INK}" stroke-width="1.4" stroke-dasharray="3 3"/><ellipse cx="64" cy="64" rx="22" ry="8" fill="none" stroke="${INK}" stroke-width="1"/></g>` +
    `<g class="cel-bn-pair" data-t="${t.toFixed(4)}">${pair}</g>`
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

export function celestialLivingMarkup(
  digest: Bytes,
  scopeId: string,
  kind?: number,
): CelestialLivingResult {
  const acc = ACCENTS[digest[0] % ACCENTS.length];
  const idx = kind ?? digest[31] % DRAWERS.length;
  const ids = createIds(scopeId);
  const content = DRAWERS[idx](ids, digest, acc);
  const binaryTiltDeg = digest[1] * 1.4;
  return {
    kindName: CELESTIAL_KIND_NAMES[idx],
    innerMarkup: `<g data-celestial-scope="${scopeId}">${content}</g>`,
    meta: {
      planetTiltDeg: -35 + (digest[2] % 70),
      cometTailRad: ((200 + (digest[1] % 50)) * Math.PI) / 180,
      galaxyDiskTiltDeg: -20 + (digest[4] % 40),
      binaryTiltDeg,
      binaryRad: (binaryTiltDeg * Math.PI) / 180,
      constellationLocalStars: constellationPoints(digest),
    },
  };
}

/**
 * Pure 60fps DOM updater for all 8 celestial species' idle + hover/click wake
 * motion. Returns live world coordinates for Binary's two rotating stars so
 * the 3-body gravity triangle stays locked onto both bodies.
 */
export function animateCelestialBody(
  root: SVGGElement | null,
  kindName: CelestialKindName,
  st: CelestialAnimState,
): CelestialAnimOutput {
  const out: CelestialAnimOutput = {
    binaryStar1: [st.centerX - 18 * st.scale, st.centerY],
    binaryStar2: [st.centerX + 24 * st.scale, st.centerY],
  };
  if (!root) return out;

  const t = st.runningTime;
  const open = st.open;

  if (kindName === "planet") {
    const rb = root.querySelector(".cel-p-ring-back");
    const rf = root.querySelector(".cel-p-ring-front");
    const glint = root.querySelector(".cel-p-glint");
    const mini = root.querySelector(".cel-p-mini");
    if (rb && rf) {
      const baseTilt = Number(rb.getAttribute("data-tilt") ?? 0);
      const rx = Number(rb.getAttribute("data-rx") ?? 38);
      const ry = Number(rb.getAttribute("data-ry") ?? 11.4);
      const rotStr = `rotate(${(baseTilt + Math.sin(t * 1.1) * 2.2 + open * 9).toFixed(2)} 64 64)`;
      rb.setAttribute("transform", rotStr);
      rf.setAttribute("transform", rotStr);
      if (glint) {
        const gAng = (st.phase * 0.9) % Math.PI;
        glint.setAttribute("cx", (64 + rx * Math.cos(gAng)).toFixed(1));
        glint.setAttribute("cy", (64 + ry * Math.sin(gAng)).toFixed(1));
        glint.setAttribute("opacity", (Math.sin(gAng) * open).toFixed(2));
      }
    }
    if (mini) {
      const ma = -0.7 + st.phase * 0.55;
      mini.setAttribute(
        "transform",
        `translate(${(64 + 44 * Math.cos(ma)).toFixed(1)} ${(64 + 34 * Math.sin(ma)).toFixed(1)})`,
      );
    }
  } else if (kindName === "comet") {
    const whole = root.querySelector(".cel-cm-whole");
    if (whole) {
      const a = Number(whole.getAttribute("data-a") ?? 3.8);
      const hx = Number(whole.getAttribute("data-hx") ?? 76);
      const hy = Number(whole.getAttribute("data-hy") ?? 74);
      const lunge =
        open * 5.0 +
        Math.sin(t * (st.active ? 5.5 : 1.5)) * (st.active ? 1.3 : 0.85);
      whole.setAttribute(
        "transform",
        `translate(${(Math.cos(a + Math.PI) * lunge).toFixed(2)} ${(Math.sin(a + Math.PI) * lunge).toFixed(2)})`,
      );
      root.querySelectorAll(".cel-cm-strand").forEach((el) => {
        if (Number(el.getAttribute("data-i")) >= 3) {
          el.setAttribute("stroke-dashoffset", (-st.phase * 14).toFixed(1));
        }
      });
      root.querySelectorAll(".cel-cm-dust").forEach((el) => {
        const idx = Number(el.getAttribute("data-i") ?? 0);
        const u = (st.phase * 0.65 + idx * 0.33) % 1;
        const dist = 16 + u * 42;
        const perp = (idx - 1) * 7;
        el.setAttribute(
          "cx",
          (hx + Math.cos(a) * dist - Math.sin(a) * perp).toFixed(1),
        );
        el.setAttribute(
          "cy",
          (hy + Math.sin(a) * dist + Math.cos(a) * perp).toFixed(1),
        );
        el.setAttribute(
          "opacity",
          (Math.sin(u * Math.PI) * open * 0.9).toFixed(2),
        );
      });
    }
  } else if (kindName === "eclipse") {
    const occ = root.querySelector(".cel-ec-occ");
    if (occ) {
      const ox = Number(occ.getAttribute("data-ox") ?? 0);
      const oy = Number(occ.getAttribute("data-oy") ?? 0);
      const kSlide = 1 - open * 0.52;
      occ.setAttribute(
        "cx",
        (64 + ox * kSlide + Math.sin(t * 1.3) * 0.5).toFixed(2),
      );
      occ.setAttribute("cy", (64 + oy * kSlide).toFixed(2));
    }
    root.querySelectorAll(".cel-ec-corona").forEach((c) => {
      const i = Number(c.getAttribute("data-i") ?? 0);
      const dir = i % 2 === 0 ? 1 : -1;
      const sc = 1 + open * (0.04 + i * 0.032);
      c.setAttribute(
        "transform",
        `translate(64 64) scale(${sc.toFixed(3)}) rotate(${(st.spinDeg * dir * (0.55 - i * 0.1)).toFixed(1)}) translate(-64 -64)`,
      );
    });
    const dia = root.querySelector(".cel-ec-diamond");
    if (dia) {
      const fx = dia.getAttribute("data-fx") ?? "64";
      const fy = dia.getAttribute("data-fy") ?? "41";
      const gleam =
        Math.max(0, (open - 0.15) / 0.85) * (0.9 + 0.18 * Math.sin(t * 6));
      dia.setAttribute(
        "transform",
        `translate(${fx} ${fy}) scale(${gleam.toFixed(2)}) rotate(${(st.spinDeg * 0.4).toFixed(1)})`,
      );
    }
  } else if (kindName === "moon") {
    const rock = root.querySelector(".cel-mn-rock");
    const ph = root.querySelector(".cel-mn-phase");
    const halo = root.querySelector(".cel-mn-halo");
    if (rock) {
      rock.setAttribute(
        "transform",
        `rotate(${(Math.sin(t * 1.1) * 2.0 - open * 3.2).toFixed(2)} 64 64)`,
      );
    }
    if (ph) {
      const side = Number(ph.getAttribute("data-side") ?? 1);
      ph.setAttribute(
        "transform",
        `translate(${(side * (open * 4.2 + Math.sin(t * 1.35) * 1.2)).toFixed(2)} 0)`,
      );
    }
    if (halo) {
      halo.setAttribute(
        "transform",
        `translate(64 64) scale(${(1 + open * 0.08).toFixed(3)}) rotate(${(st.spinDeg * 0.35).toFixed(1)}) translate(-64 -64)`,
      );
      halo.setAttribute("opacity", (0.28 + open * 0.35).toFixed(2));
    }
  } else if (kindName === "galaxy") {
    const spinEl = root.querySelector(".cel-gx-spin");
    const core = root.querySelector(".cel-gx-core");
    if (spinEl) {
      spinEl.setAttribute("transform", `rotate(${st.spinDeg.toFixed(2)})`);
    }
    if (core) {
      core.setAttribute(
        "transform",
        `translate(64 64) scale(${(1 + open * (0.26 + 0.12 * Math.sin(t * 5))).toFixed(2)})`,
      );
    }
  } else if (kindName === "constellation") {
    const pulse = root.querySelector(".cel-cn-pulse");
    if (pulse) {
      pulse.setAttribute("opacity", (open * 0.95).toFixed(2));
      pulse.setAttribute(
        "stroke-dashoffset",
        (202 - ((st.phase * 58) % 202)).toFixed(1),
      );
    }
    root.querySelectorAll(".cel-cn-star").forEach((el) => {
      const i = Number(el.getAttribute("data-i") ?? 0);
      const x = Number(el.getAttribute("data-x") ?? 64);
      const y = Number(el.getAttribute("data-y") ?? 64);
      const wave = 0.5 + 0.5 * Math.sin(st.phase * 2.6 - i * 0.9);
      if (el.getAttribute("data-bright") === "1") {
        el.setAttribute(
          "transform",
          `translate(${x} ${y}) scale(${(1 + open * wave * 0.14).toFixed(3)}) translate(${-x} ${-y})`,
        );
      } else {
        el.setAttribute(
          "transform",
          `translate(${x} ${y}) scale(${(1 + open * wave * 0.26).toFixed(3)})`,
        );
      }
    });
  } else if (kindName === "sun") {
    const rays = root.querySelector(".cel-sn-rays");
    const halo = root.querySelector(".cel-sn-halo");
    const eyes = root.querySelector(".cel-sn-eyes");
    if (rays) {
      rays.setAttribute(
        "transform",
        `rotate(${(st.spinDeg * 0.45).toFixed(2)} 64 64)`,
      );
    }
    if (halo) {
      halo.setAttribute(
        "transform",
        `translate(64 64) scale(${(1 + open * 0.08).toFixed(3)}) rotate(${(-st.spinDeg * 0.35).toFixed(1)}) translate(-64 -64)`,
      );
    }
    root.querySelectorAll(".cel-sn-ray").forEach((line) => {
      const a = Number(line.getAttribute("data-a") ?? 0);
      const baseL = Number(line.getAttribute("data-l") ?? 14);
      const even = line.getAttribute("data-even") === "1";
      const p =
        open * (even ? 4.5 + Math.sin(t * 6) * 2 : 2.5 - Math.sin(t * 6) * 1.5);
      line.setAttribute("x2", (64 + (22 + baseL + p) * Math.cos(a)).toFixed(1));
      line.setAttribute("y2", (64 + (22 + baseL + p) * Math.sin(a)).toFixed(1));
    });
    if (eyes) {
      const age = st.pulseAge;
      const blink = (age > 0.08 && age < 0.2) || (age > 0.32 && age < 0.44);
      eyes.setAttribute(
        "transform",
        `translate(64 61.5) scale(1 ${blink ? 0.14 : 1})`,
      );
    }
  } else if (kindName === "binary") {
    const pair = root.querySelector(".cel-bn-pair");
    const orb = root.querySelector(".cel-bn-orb");
    const rotDeg = st.spinDeg * 1.15;
    if (pair) {
      pair.setAttribute("transform", `rotate(${rotDeg.toFixed(2)} 64 64)`);
      const baseT = Number(pair.getAttribute("data-t") ?? 0);
      const tot = baseT + (rotDeg * Math.PI) / 180;
      out.binaryStar1 = [
        st.centerX - 18 * st.scale * Math.cos(tot),
        st.centerY - 18 * st.scale * Math.sin(tot),
      ];
      out.binaryStar2 = [
        st.centerX + 24 * st.scale * Math.cos(tot),
        st.centerY + 24 * st.scale * Math.sin(tot),
      ];
    }
    if (orb) {
      const bt = Number(orb.getAttribute("data-tilt") ?? 0);
      orb.setAttribute(
        "transform",
        `translate(64 64) scale(${(1 + open * 0.08).toFixed(3)}) rotate(${bt.toFixed(1)}) translate(-64 -64)`,
      );
    }
  }

  return out;
}
