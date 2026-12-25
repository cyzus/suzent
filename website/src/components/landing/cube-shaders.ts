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
    vec4 source = mid.a > 0.5 ? mid : here;
    float light = min(source.r / max(source.a, 0.001) + fresh, 1.0);

    // Characters: ordered dither picks between neighbouring densities.
    // Pale matter uses the same type the other way round: ink on paper.
    float pale = step(0.25, source.g) * step(source.g, 0.75);
    float levels = uGlyphGrid.y;
    float top = mix(levels, uInkLevels, pale) - 1.0;
    float level = floor(mix(light, 1.0 - light, pale) * top + bayer8(cell));
    level = clamp(level, 0.0, top);
    float tick = floor(uTime * (fresh > 0.05 ? 14.0 : 1.5) + grain * 60.0);
    float variant = floor(hash(cell + tick * 0.37) * uGlyphGrid.x);
    vec2 glyphUv = vec2(variant + local.x, levels - 1.0 - level + local.y);
    float glyph = texture2D(tGlyphs, glyphUv / uGlyphGrid).r;

    float eye = clamp(here.g * 2.0 - 1.0, 0.0, 1.0);
    float cut = mix(max(glyph, max(eye, here.b)), (1.0 - glyph) * (1.0 - here.b), pale);
    float solid = here.a * shown;
    vec3 block = mix(uBlack, uCream, clamp(cut, 0.0, 1.0));

    // Backdrop, one hard dot at a time.
    vec2 dotCell = floor(frag / uDot);
    vec2 p = ((dotCell + 0.5) * uDot - uCenter) / uUnit;
    float tone = moon((p - uMoonDisc.xy + vec2(0.0, 0.7 * (1.0 - uMoon))) / uMoonDisc.z) * uMoon;
    vec2 floorP = (p - uFloor.xy) / (uFloor.zw * max(uScan, 0.01));
    tone = max(tone, 0.9 * (1.0 - smoothstep(0.0, 1.0, length(floorP))));
    float backdrop = step(bayer8(dotCell) + 0.008, tone);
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
