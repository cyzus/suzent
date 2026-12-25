import * as THREE from "three";
import { engraveFragmentShader, engraveVertexShader } from "./cube-shaders";

// Dark to light. The last rows are printed inverted: black type on cream.
const GLYPH_LEVELS = [
  "      ",
  "......",
  "::.,:'",
  ";:-~;=",
  "17+1?7",
  "325437",
  "690849",
  "#8@0B8",
];
const INVERTED_LEVELS = ["690840", "::.:.:"];

function glyphAtlas(): THREE.CanvasTexture {
  const width = 36;
  const height = 54;
  const rows = [...GLYPH_LEVELS, ...INVERTED_LEVELS];
  const canvas = document.createElement("canvas");
  canvas.width = width * rows[0].length;
  canvas.height = height * rows.length;
  const context = canvas.getContext("2d")!;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.font = `700 ${height * 0.92}px ui-monospace, Menlo, Consolas, "DejaVu Sans Mono", monospace`;
  rows.forEach((row, y) => {
    const inverted = y >= GLYPH_LEVELS.length;
    context.fillStyle = inverted ? "#fff" : "#000";
    context.fillRect(0, y * height, canvas.width, height);
    context.fillStyle = inverted ? "#000" : "#fff";
    [...row].forEach((glyph, x) => {
      context.fillText(glyph, (x + 0.5) * width, (y + 0.54) * height);
    });
  });
  const texture = new THREE.CanvasTexture(canvas);
  texture.generateMipmaps = false;
  texture.minFilter = THREE.LinearFilter;
  return texture;
}

/** What is printed behind the scene, in the order the shader knows them. */
export const BACKDROPS = [
  "moon",
  "rays",
  "strata",
  "blueprint",
  "shaft",
  "rings",
  "night",
  "clouds",
  "arches",
  "halo",
  "dunes",
  "sunrise",
] as const;
export type Backdrop = (typeof BACKDROPS)[number];

/** The pass that turns scene data into type and dither; see cube-shaders. */
export function createEngraveMaterial(
  scene: THREE.Texture,
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: engraveVertexShader,
    fragmentShader: engraveFragmentShader,
    blending: THREE.NoBlending,
    depthTest: false,
    uniforms: {
      tScene: { value: scene },
      tGlyphs: { value: glyphAtlas() },
      uGlyphGrid: {
        value: new THREE.Vector2(
          GLYPH_LEVELS[0].length,
          GLYPH_LEVELS.length + INVERTED_LEVELS.length,
        ),
      },
      uInkLevels: { value: GLYPH_LEVELS.length },
      uResolution: { value: new THREE.Vector2(1, 1) },
      uCell: { value: new THREE.Vector2(1, 1) },
      uDot: { value: 1 },
      uCenter: { value: new THREE.Vector2() },
      uUnit: { value: 1 },
      uTime: { value: 0 },
      uMoon: { value: 0 },
      uBackdrop: { value: 0 },
      uMoonDisc: { value: new THREE.Vector3(0.35, 0.3, 2.05) },
      uFloor: { value: new THREE.Vector4(0.1, -2.02, 1.9, 0.2) },
      uScan: { value: 0 },
      uInk: { value: new THREE.Color() },
      uCream: { value: new THREE.Vector3(240, 237, 232).divideScalar(255) },
      uBlack: { value: new THREE.Vector3(10, 10, 10).divideScalar(255) },
    },
  });
}
