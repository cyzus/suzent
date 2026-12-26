/**
 * Shaders for the engraved artwork: the hero cube and the plates below it.
 *
 * The scene pass writes data rather than colour:
 *   R = light on the surface, later set in type
 *   G = 1 inside an eye, kept at full resolution so expressions stay crisp;
 *       0.5 on pale matter (the hand), where lines print as ink, not cream
 *   B = fine line work (eye rays, orbits, outlines)
 *   A = solid coverage
 * The engrave pass turns that into cream characters cut out of a black block,
 * with an ordered-dither moon and floor shadow printed behind it.
 */

export const cubeVertexShader = /* glsl */ `
  varying vec3 vPosition;
  varying vec3 vWorldNormal;
  void main() {
    vPosition = position;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const cubeFragmentShader = /* glsl */ `
  precision highp float;
  varying vec3 vPosition;
  varying vec3 vWorldNormal;
  uniform vec2 uEyeCenter;   // right eye; the left one mirrors it
  uniform float uEyeSize;
  uniform vec2 uGaze;
  uniform vec2 uOpen;        // left, right
  uniform float uWidth;
  uniform float uDrop;
  uniform float uGlow;
  uniform float uTime;

  float hash(float n) { return fract(sin(n * 91.345) * 47453.545); }

  float roundedBox(vec2 p, vec2 halfSize, float r) {
    r = min(r, min(halfSize.x, halfSize.y));
    vec2 q = abs(p) - halfSize + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
  }

  float eyeDistance(vec2 p, float open) {
    float h = uEyeSize * 0.5;
    vec2 box = vec2(h * uWidth, h * max(open, 0.09));
    return roundedBox(p + vec2(0.0, uDrop * h), box, uEyeSize * 0.3);
  }

  // Engraved rays: thin spokes around an eye. Each one stretches and shrinks
  // at its own pace, and gaps travel outwards along it like escaping light.
  float rays(vec2 p, float d) {
    const float COUNT = 44.0;
    float turn = (atan(p.y, p.x) / 6.28318 + 0.5) * COUNT;
    float spoke = floor(turn);
    float across = abs(fract(turn) - 0.5) / COUNT * 6.28318 * length(p);
    float seed = hash(spoke);
    float flicker = 0.5 + 0.5 * sin(uTime * (1.6 + 2.6 * seed) + seed * 40.0);
    float reach = (0.09 + 0.25 * seed) * (0.45 + 0.75 * flicker) * uGlow;
    float travel = fract(d * 7.0 - uTime * (0.7 + 0.5 * seed) + seed * 9.0);
    float start = 0.035 + 0.03 * hash(spoke + 7.0);
    return (1.0 - smoothstep(0.003, 0.008, across))
      * step(start, d) * step(d, reach) * step(0.22, travel)
      * step(uEyeSize * 0.6, length(p));
  }

  void main() {
    vec3 n = normalize(vWorldNormal);
    float light = 0.13
      + 0.30 * max(dot(n, normalize(vec3(-0.35, 1.0, 0.25))), 0.0)
      + 0.07 * max(dot(n, normalize(vec3(1.0, 0.1, 0.4))), 0.0);
    // Faces fall off towards the bottom so they do not read as flat.
    light *= 0.8 + 0.25 * vPosition.y;

    // Worn, bright edges: where two axes are both near the surface.
    vec3 a = abs(vPosition);
    float second = a.x + a.y + a.z - max(a.x, max(a.y, a.z))
      - min(a.x, min(a.y, a.z));
    light += 0.62 * smoothstep(0.87, 0.965, second);

    float eye = 0.0;
    float line = 0.0;
    if (vPosition.z > 0.9) {
      vec2 left = vPosition.xy - vec2(-uEyeCenter.x, uEyeCenter.y) - uGaze;
      vec2 right = vPosition.xy - uEyeCenter - uGaze;
      float dl = eyeDistance(left, uOpen.x);
      float dr = eyeDistance(right, uOpen.y);
      float d = min(dl, dr);
      float aa = fwidth(d);
      eye = (1.0 - smoothstep(-aa, aa, d)) * step(0.001, uGlow);
      // The halo breathes, with faint rings rolling outwards through the type.
      float halo = exp(-max(d, 0.0) * 9.0 / max(uGlow, 0.2));
      float ring = 0.5 + 0.5 * sin(d * 26.0 - uTime * 3.2);
      light += halo * (0.5 + 0.35 * ring) * min(uGlow, 1.2);
      line = dl < dr ? rays(left, dl) : rays(right, dr);
    }
    gl_FragColor = vec4(clamp(light, 0.0, 1.0), eye, line, 1.0);
  }
`;

export const orbitVertexShader = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

// Blended additively into B only, so it reads as ink over paper and as cream
// where it passes in front of the cube.
export const orbitFragmentShader = /* glsl */ `
  varying vec2 vUv;
  uniform float uDraw;
  uniform float uDashes;
  void main() {
    float dash = step(fract(vUv.x * uDashes), 0.55) * step(vUv.x, uDraw);
    gl_FragColor = vec4(0.0, 0.0, dash, 0.0);
  }
`;

export const engraveVertexShader = /* glsl */ `
  void main() {
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

export const engraveFragmentShader = /* glsl */ `
  precision highp float;
  uniform sampler2D tScene;
  uniform sampler2D tGlyphs;
  uniform vec2 uGlyphGrid;   // variants, levels
  uniform float uInkLevels;  // levels that are pale type on black
  uniform vec2 uResolution;
  uniform vec2 uCell;
  uniform float uDot;
  uniform vec2 uCenter;      // cube centre, px
  uniform float uUnit;       // px per world unit at the cube
  uniform float uTime;
  uniform float uBackdrop;   // index into BACKDROPS in engraving.ts
  uniform vec3 uMoonDisc;    // x, y, radius, world units
  uniform vec4 uFloor;       // x, y, half width, half height
  uniform float uMoon;       // entrance progress, 0 to 1
  uniform float uScan;
  uniform vec3 uInk;
  uniform vec3 uCream;
  uniform vec3 uBlack;

  float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }

  float bayer2(vec2 p) {
    p = floor(p);
    return fract(p.x * 0.5 + p.y * p.y * 0.75);
  }
  float bayer8(vec2 p) {
    return (bayer2(p * 0.25) * 0.25 + bayer2(p * 0.5)) * 0.25 + bayer2(p);
  }

  float moon(vec2 p) {
    float r = length(p);
    if (r > 1.0) return 0.0;
    vec3 n = vec3(p, sqrt(1.0 - r * r));
    float lit = dot(n, normalize(vec3(0.62, -0.5, 0.35)));
    return smoothstep(-0.25, 1.05, lit) * 0.85;
  }

  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
      mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
  }

  // Each plate has its own sky. p is centred on the disc, one radius = 1.
  float sky(vec2 p) {
    float r = length(p);
    float fade = 1.0 - smoothstep(0.55, 1.0, r);

    if (uBackdrop < 0.5) return moon(p);

    if (uBackdrop < 1.5) { // rays
      float beam = sin(atan(p.y, p.x) * 18.0 + uTime * 0.25);
      return smoothstep(0.0, 0.5, beam) * (1.0 - smoothstep(0.25, 1.0, r)) * 0.9;
    }
    if (uBackdrop < 2.5) { // strata
      float y = p.y + 0.07 * sin(p.x * 4.0 + uTime * 0.3)
        + 0.04 * sin(p.x * 9.0 - uTime * 0.2);
      return fract(y * 3.6) * 0.75 * fade;
    }
    if (uBackdrop < 3.5) { // blueprint
      vec2 g = abs(fract(p * 4.0 + vec2(uTime * 0.03, 0.0)) - 0.5);
      float line = step(0.455, max(g.x, g.y));
      return max(line * 0.6, 0.16) * fade;
    }
    if (uBackdrop < 4.5) { // a shaft of light from the upper right
      vec2 q = vec2(p.x + p.y * 0.55, p.y);
      float width = 0.42 + 0.3 * (1.0 - p.y);
      float edge = 1.0 - smoothstep(0.0, width, abs(q.x - 0.45));
      return pow(edge, 0.6) * 0.62 * smoothstep(-0.95, 0.9, p.y);
    }
    if (uBackdrop < 5.5) { // rings
      return fract(r * 4.5 - uTime * 0.12) * 0.7 * fade;
    }
    if (uBackdrop < 6.5) { // night: a crescent and stars
      vec2 c = p - vec2(0.52, 0.55);
      float crescent = step(length(c), 0.3) * step(0.27, length(c + vec2(0.13, -0.05)));
      vec2 id = floor(p * 6.0);
      vec2 at = fract(p * 6.0) - 0.5
        - 0.6 * (vec2(hash(id), hash(id + 9.0)) - 0.5);
      float size = 0.26 * step(0.55, hash(id + 3.0))
        * (0.6 + 0.4 * sin(uTime * 2.0 + hash(id) * 40.0));
      float star = step(min(abs(at.x) + abs(at.y) * 6.0, abs(at.y) + abs(at.x) * 6.0), size);
      return max(crescent * 0.8, star * 0.95);
    }
    if (uBackdrop < 7.5) { // clouds
      vec2 q = p * vec2(2.2, 4.2) + vec2(uTime * 0.12, 0.0);
      float cloud = noise(q) * 0.55 + noise(q * 2.1) * 0.3 + noise(q * 4.3) * 0.15;
      return smoothstep(0.42, 0.85, cloud)
        * (1.0 - smoothstep(0.5, 1.0, length(p * vec2(0.62, 1.05))));
    }
    if (uBackdrop < 8.5) { // arches, one inside the other
      float d = p.y > 0.0 ? r : abs(p.x);
      return fract(d * 3.4) * 0.72 * step(d, 0.88) * step(-0.85, p.y);
    }
    if (uBackdrop < 9.5) { // halo
      float wide = 0.16 + 0.03 * sin(uTime * 1.1);
      return exp(-pow((r - 0.72) / wide, 2.0)) * 0.7;
    }
    if (uBackdrop < 10.5) { // dunes under a low sun
      float tone = step(length(p - vec2(0.55, 0.42)), 0.2) * 0.45;
      for (int i = 0; i < 3; i++) {
        float n = float(i);
        float crest = 0.12 - n * 0.27
          + 0.13 * sin(p.x * (2.1 + n * 0.7) + n * 2.4 + uTime * 0.12 * (n + 1.0));
        if (p.y < crest) tone = 0.72 * exp((p.y - crest) * 3.2);
      }
      return tone * (1.0 - smoothstep(1.2, 1.9, abs(p.x))) * smoothstep(-1.0, -0.5, p.y);
    }
    // sunrise, cut by bars that widen towards the horizon
    float low = clamp(0.35 - p.y, 0.0, 1.2);
    float bar = step(fract(p.y * 7.0 - uTime * 0.12), low * 0.6);
    return step(r, 0.95) * (1.0 - bar) * (0.2 + 0.36 * smoothstep(-0.9, 0.9, p.y));
  }

  float skyAt(vec2 p) {
    vec2 centre = uMoonDisc.xy - vec2(0.0, 0.7 * (1.0 - uMoon));
    return sky((p - centre) / uMoonDisc.z) * uMoon;
  }

  // Dots are printed whole, except across a hard edge such as the moon's rim:
  // there the edge cuts through them, so curves do not end in steps.
  float printedSky(vec2 frag, vec2 dotCentre, float threshold) {
    float whole = skyAt(dotCentre);
    float ink = 0.0;
    for (int i = 0; i < 4; i++) {
      float n = float(i);
      vec2 offset = vec2(fract(n * 0.5 + 0.125), n * 0.25 + 0.125) - 0.5;
      float exact = skyAt((frag + offset - uCenter) / uUnit);
      ink += step(threshold, abs(exact - whole) > 0.12 ? exact : whole);
    }
    return ink * 0.25;
  }

  // 1 inside a shape, 0 on its outermost pixels.
  float inside(vec2 frag) {
    float covered = 1.0;
    for (int i = 0; i < 4; i++) {
      vec2 corner = vec2(i < 2 ? -1.0 : 1.0, mod(float(i), 2.0) * 2.0 - 1.0);
      covered = min(covered, texture2D(tScene, (frag + corner * uDot * 0.45) / uResolution).a);
    }
    return covered;
  }

  // Bare paper around the block, so it never merges with the moon behind it.
  float nearBlock(vec2 frag) {
    float found = 0.0;
    for (int i = 0; i < 12; i++) {
      float angle = float(i) * 0.5236;
      vec2 at = frag + vec2(cos(angle), sin(angle)) * uUnit * 0.045;
      found = max(found, texture2D(tScene, at / uResolution).a);
    }
    return step(0.5, found);
  }

  float glyphAt(float variant, float level, vec2 local) {
    vec2 uv = vec2(variant + local.x, uGlyphGrid.y - 1.0 - level + local.y);
    return texture2D(tGlyphs, uv / uGlyphGrid).r;
  }

  void main() {
    vec2 frag = gl_FragCoord.xy;
    vec2 cell = floor(frag / uCell);
    vec2 local = fract(frag / uCell);
    float grain = hash(cell);

    // Entrance: the block is typed from the top down. Cells at the print line
    // arrive over-inked and reshuffling, then settle.
    float cellY = ((cell.y + 0.5) * uCell.y - uCenter.y) / uUnit;
    float below = cellY - mix(1.9, -2.8, uScan) - 0.22 * grain;
    float shown = step(0.0, below);
    float fresh = shown * exp(-below * 3.5) * step(uScan, 0.999);

    vec4 here = texture2D(tScene, frag / uResolution);
    vec4 mid = texture2D(tScene, (cell + 0.5) * uCell / uResolution);
    // Never let a cell carry the hand's tone onto the cube, or back.
    bool same = step(0.25, mid.g) * step(mid.g, 0.75)
      == step(0.25, here.g) * step(here.g, 0.75);
    vec4 source = mid.a > 0.5 && (same || here.a < 0.5) ? mid : here;
    float light = min(source.r / max(source.a, 0.001) + fresh, 1.0);

    // Characters: ordered dither picks between neighbouring densities.
    // Pale matter uses the same type the other way round: ink on paper.
    float pale = step(0.25, source.g) * step(source.g, 0.75);
    float levels = uGlyphGrid.y;
    float top = levels - 1.0;
    float dither = bayer8(cell);
    float level = floor(mix(light * top, (1.0 - light) * (uInkLevels - 1.0), pale) + dither);
    level = clamp(level, 0.0, uInkLevels - 1.0);
    float tick = floor(uTime * (fresh > 0.05 ? 14.0 : 1.5) + grain * 60.0);
    float variant = floor(hash(cell + tick * 0.37) * uGlyphGrid.x);
    float glyph = glyphAt(variant, level, local);

    // The brightest parts flip to black type on cream. Whole cells would step
    // like a staircase along a slanted edge, so the flip follows the surface's
    // own light, pixel by pixel.
    float shine = here.r / max(here.a, 0.001) + fresh;
    float flipAt = (uInkLevels - 0.5) / top;
    float soft = max(fwidth(shine), 0.004);
    float flipped = smoothstep(flipAt - soft, flipAt + soft, shine) * (1.0 - pale);
    if (flipped > 0.0) {
      float bright = clamp(floor(light * top + dither), uInkLevels, top);
      glyph = mix(glyph, glyphAt(variant, bright, local), flipped);
    }

    // A sliver of black keeps cut-off type from fraying the outline.
    glyph *= mix(inside(frag), 1.0, pale);

    float eye = clamp(here.g * 2.0 - 1.0, 0.0, 1.0);
    float cut = mix(max(glyph, max(eye, here.b)), (1.0 - glyph) * (1.0 - here.b), pale);
    float solid = here.a * shown;
    vec3 block = mix(uBlack, uCream, clamp(cut, 0.0, 1.0));

    // Backdrop, one hard dot at a time.
    vec2 dotCell = floor(frag / uDot);
    vec2 p = ((dotCell + 0.5) * uDot - uCenter) / uUnit;
    float threshold = bayer8(dotCell) + 0.008;
    float printed = printedSky(frag, p, threshold);
    vec2 floorP = (p - uFloor.xy) / (uFloor.zw * max(uScan, 0.01));
    float shadow = 0.9 * (1.0 - smoothstep(0.0, 1.0, length(floorP)));
    float backdrop = max(printed, step(threshold, shadow));
    if (backdrop > 0.0) backdrop *= 1.0 - nearBlock(frag) * shown;
    backdrop = max(backdrop, here.b * (1.0 - here.a) * max(shown, step(here.a, 0.0)));

    vec4 back = vec4(uInk * backdrop, backdrop);
    gl_FragColor = vec4(block * solid, solid) + back * (1.0 - solid);
  }
`;

/** Black props: blocks, slabs, spheres, windows and a globe. */
export const solidFragmentShader = /* glsl */ `
  precision highp float;
  varying vec3 vPosition;
  varying vec3 vWorldNormal;
  uniform vec3 uHalf;        // half size of a box; 0 for other shapes
  uniform float uPattern;    // 0 plain, 1 window, 2 globe

  float band(float value, float centre, float halfWidth) {
    return step(abs(value - centre), halfWidth);
  }

  void main() {
    vec3 n = normalize(vWorldNormal);
    float light = 0.1
      + 0.42 * pow(max(dot(n, normalize(vec3(-0.45, 1.0, 0.45))), 0.0), 1.5)
      + 0.1 * max(dot(n, normalize(vec3(1.0, 0.1, 0.4))), 0.0);
    float line = 0.0;

    if (uHalf.x > 0.0) {
      vec3 gap = uHalf - abs(vPosition);
      float second = gap.x + gap.y + gap.z - max(gap.x, max(gap.y, gap.z))
        - min(gap.x, min(gap.y, gap.z));
      line = 1.0 - smoothstep(0.012, 0.022, second);
    } else {
      light += 0.75 * pow(1.0 - abs(n.z), 3.0);
    }

    if (uPattern > 0.5 && uPattern < 1.5 && vPosition.z > uHalf.z * 0.9) {
      vec2 p = vPosition.xy / uHalf.xy;
      line = max(line, band(p.y, 0.72, 0.012));
      for (int i = 0; i < 3; i++) {
        vec2 dot = vPosition.xy - uHalf.xy * vec2(-0.86, 0.86)
          - vec2(float(i) * 0.12, 0.0);
        line = max(line, step(length(dot), 0.032));
      }
      float row = floor((p.y + 1.0) * 5.0);
      float reach = 0.25 + 0.6 * fract(sin(row * 12.9) * 43758.5);
      float indent = mod(row, 3.0) * 0.14;
      line = max(line, step(p.y, 0.55) * step(-0.75, p.y)
        * step(abs(fract((p.y + 1.0) * 5.0) - 0.5), 0.11)
        * step(-0.84 + indent, p.x) * step(p.x, -0.84 + indent + reach));
    }

    if (uPattern > 1.5) {
      vec3 q = normalize(vPosition);
      float lon = atan(q.z, q.x) / 6.28318 * 12.0;
      float lat = asin(q.y) / 3.14159 * 6.0;
      float width = 0.028;
      line = max(line, step(abs(fract(lat) - 0.5), width));
      line = max(line, step(abs(fract(lon) - 0.5), width / max(length(q.xz), 0.2)));
    }
    gl_FragColor = vec4(clamp(light, 0.0, 1.0), 0.0, line, 1.0);
  }
`;

/** Cream edges for faceted props, so they hold up on a black page too. */
export const edgeFragmentShader = /* glsl */ `
  void main() {
    gl_FragColor = vec4(0.0, 0.0, 1.0, 1.0);
  }
`;

export const handVertexShader = /* glsl */ `
  #include <common>
  #include <skinning_pars_vertex>
  varying vec3 vWorldNormal;
  varying vec3 vToCamera;
  void main() {
    #include <beginnormal_vertex>
    #include <skinbase_vertex>
    #include <skinnormal_vertex>
    #include <begin_vertex>
    #include <skinning_vertex>
    vec4 world = modelMatrix * vec4(transformed, 1.0);
    vWorldNormal = normalize(mat3(modelMatrix) * objectNormal);
    vToCamera = cameraPosition - world.xyz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`;

/** The hand is paper-pale with an ink outline, as in the README banner. */
export const handFragmentShader = /* glsl */ `
  precision highp float;
  varying vec3 vWorldNormal;
  varying vec3 vToCamera;
  void main() {
    vec3 n = normalize(vWorldNormal);
    float facing = abs(dot(n, normalize(vToCamera)));
    float light = 0.2 + 0.8 * max(dot(n, normalize(vec3(-0.5, 0.8, 0.55))), 0.0);
    light *= smoothstep(-0.1, 0.7, facing);
    float outline = 1.0 - smoothstep(0.22, 0.32, facing);
    gl_FragColor = vec4(clamp(light, 0.0, 1.0), 0.5, outline, 1.0);
  }
`;
