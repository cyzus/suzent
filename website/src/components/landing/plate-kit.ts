import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { CubeExpression, type Pointer } from "./cube-expression";
import {
  cubeFragmentShader,
  cubeVertexShader,
  edgeFragmentShader,
  orbitFragmentShader,
  orbitVertexShader,
  solidFragmentShader,
} from "./cube-shaders";

/** Logo standard: 24-unit grid, 5×5 eyes with rx 1.5 at (5,8) and (14,8). */
export const CUBE = 2;
export const EYE_SIZE = (5 / 24) * CUBE;
export const EYE_CENTER = new THREE.Vector2(
  ((14 + 2.5) / 24) * CUBE - CUBE / 2,
  CUBE / 2 - ((8 + 2.5) / 24) * CUBE,
);

export function createCubeMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: cubeVertexShader,
    fragmentShader: cubeFragmentShader,
    blending: THREE.NoBlending,
    uniforms: {
      uEyeCenter: { value: EYE_CENTER },
      uEyeSize: { value: EYE_SIZE },
      uGaze: { value: new THREE.Vector2() },
      uOpen: { value: new THREE.Vector2(1, 1) },
      uWidth: { value: 1 },
      uDrop: { value: 0 },
      uGlow: { value: 1 },
      uTime: { value: 0 },
    },
  });
}

/** Copy the current expression onto the cube's eyes. */
export function applyExpression(
  material: THREE.ShaderMaterial,
  expression: CubeExpression,
  time: number,
): void {
  const eyes = material.uniforms;
  eyes.uGaze.value.set(
    expression.gazeX * EYE_SIZE * 0.42,
    expression.gazeY * EYE_SIZE * 0.36,
  );
  eyes.uOpen.value.fromArray(expression.open);
  eyes.uWidth.value = expression.width;
  eyes.uDrop.value = expression.drop;
  eyes.uGlow.value = expression.glow;
  eyes.uTime.value = time;
}

/** The logo cube, alive: `side` is its width in scene units. */
export class Character {
  readonly object = new THREE.Group();
  private readonly material = createCubeMaterial();
  private readonly expression = new CubeExpression(0.3);

  constructor(side: number) {
    const mesh = new THREE.Mesh(
      new RoundedBoxGeometry(CUBE, CUBE, CUBE, 5, 0.1),
      this.material,
    );
    mesh.scale.setScalar(side / CUBE);
    this.object.add(mesh);
    this.object.rotation.set(0.34, -0.5, 0.02, "YXZ");
  }

  update(time: number, dt: number, look: Pointer): void {
    this.expression.update(time, dt, look);
    applyExpression(this.material, this.expression, time);
  }
}

type Pattern = "plain" | "window" | "globe";
const PATTERNS: Record<Pattern, number> = { plain: 0, window: 1, globe: 2 };

/** A black engraved prop. Boxes get cream edges, other shapes a lit rim. */
export function solid(
  geometry: THREE.BufferGeometry,
  pattern: Pattern = "plain",
): THREE.Mesh {
  const half = new THREE.Vector3();
  if (geometry instanceof THREE.BoxGeometry) {
    const { width, height, depth } = geometry.parameters;
    half.set(width / 2, height / 2, depth / 2);
  }
  const mesh = new THREE.Mesh(
    geometry,
    new THREE.ShaderMaterial({
      vertexShader: cubeVertexShader,
      fragmentShader: solidFragmentShader,
      blending: THREE.NoBlending,
      uniforms: {
        uHalf: { value: half },
        uPattern: { value: PATTERNS[pattern] },
      },
    }),
  );
  if (half.x === 0) {
    const edges = new THREE.LineSegments(
      new THREE.EdgesGeometry(geometry, 40),
      new THREE.ShaderMaterial({
        vertexShader: cubeVertexShader,
        fragmentShader: edgeFragmentShader,
        blending: THREE.NoBlending,
      }),
    );
    edges.scale.setScalar(1.01);
    mesh.add(edges);
  }
  return mesh;
}

export function box(
  x: number,
  y: number,
  z: number,
  pattern?: Pattern,
): THREE.Mesh {
  return solid(new THREE.BoxGeometry(x, y, z), pattern);
}

/** A dashed line: ink on paper, cream where it crosses something black. */
function dashed(geometry: THREE.BufferGeometry, dashes: number): THREE.Mesh {
  return new THREE.Mesh(
    geometry,
    new THREE.ShaderMaterial({
      uniforms: { uDraw: { value: 1 }, uDashes: { value: dashes } },
      vertexShader: orbitVertexShader,
      fragmentShader: orbitFragmentShader,
      transparent: true,
      depthWrite: false,
      blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
    }),
  );
}

export function ring(radius: number, thickness = 0.011): THREE.Mesh {
  return dashed(
    new THREE.TorusGeometry(radius, thickness, 5, 160),
    Math.round(radius * 46),
  );
}

export function path(points: THREE.Vector3[]): THREE.Mesh {
  const curve = new THREE.CatmullRomCurve3(points);
  return dashed(
    new THREE.TubeGeometry(curve, 80, 0.011, 5),
    Math.round(curve.getLength() * 7),
  );
}
