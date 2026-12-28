import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createJiti } from "jiti";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

// Plays every homepage engraving and fails when solid things pass through each
// other. Depths are in scene units; the cube is about 1 wide.
const SOLID_LIMIT = 0.02;
/** Skin gives a little where it presses on something. */
const HAND_LIMIT = 0.05;
const SECONDS = 24;
const STEP = 1 / 12;

const jiti = createJiti(import.meta.url);
const { PLATE_SCENES } = await jiti.import(
  "../src/components/landing/plate-scenes.ts",
);
const { createHands } = await jiti.import("../src/components/landing/hand.ts");
const file = await readFile(
  new URL("../static/models/hand.glb", import.meta.url),
);
const loadModel = async () => {
  const bytes = file.buffer.slice(
    file.byteOffset,
    file.byteOffset + file.byteLength,
  );
  return (await new GLTFLoader().parseAsync(bytes, "")).scene;
};

/** How deep a local point is inside a shape; negative when outside. */
function depthIn(geometry) {
  const p = geometry.parameters;
  switch (geometry.type) {
    case "BoxGeometry":
    case "RoundedBoxGeometry":
      return (v) =>
        Math.min(
          p.width / 2 - Math.abs(v.x),
          p.height / 2 - Math.abs(v.y),
          p.depth / 2 - Math.abs(v.z),
        );
    case "SphereGeometry":
      return (v) => p.radius - v.length();
    case "CylinderGeometry":
      return (v) =>
        Math.min(
          p.radiusTop - Math.hypot(v.x, v.z),
          p.height / 2 - Math.abs(v.y),
        );
    case "TorusGeometry":
      return (v) => p.tube - Math.hypot(Math.hypot(v.x, v.y) - p.radius, v.z);
    default: {
      // Convex and faceted: the nearest face plane decides.
      const at = geometry.getAttribute("position");
      const planes = [];
      for (let i = 0; i < at.count; i += 3) {
        const [a, b, c] = [0, 1, 2].map((k) =>
          new THREE.Vector3().fromBufferAttribute(at, i + k),
        );
        if (new THREE.Triangle(a, b, c).getArea() < 1e-6) continue;
        planes.push(new THREE.Plane().setFromCoplanarPoints(a, b, c));
      }
      return (v) =>
        Math.min(...planes.map((plane) => -plane.distanceToPoint(v)));
    }
  }
}

function surfacePoints(geometry) {
  const { type, parameters: p } = geometry;
  const dense =
    type === "BoxGeometry" || type === "RoundedBoxGeometry"
      ? new THREE.BoxGeometry(p.width, p.height, p.depth, 8, 8, 8)
      : geometry;
  const at = dense.getAttribute("position");
  return Array.from({ length: at.count }, (_, i) =>
    new THREE.Vector3().fromBufferAttribute(at, i),
  );
}

function collect(root) {
  const solids = [];
  const hands = [];
  root.traverse((node) => {
    if (node.isSkinnedMesh)
      hands.push({ mesh: node, name: `hand ${hands.length}` });
    else if (node.isMesh && node.material.blending === THREE.NoBlending) {
      solids.push({
        mesh: node,
        name: `${node.geometry.type.replace("Geometry", "")} ${solids.length}`,
        depth: depthIn(node.geometry),
        points: surfacePoints(node.geometry),
        movedPoints: [],
      });
    }
  });
  return { solids, hands };
}

const isCube = (solid) => solid.mesh.geometry.type === "RoundedBoxGeometry";

/** Deepest of some world points inside a solid. */
function deepest(points, solid) {
  const inverse = solid.mesh.matrixWorld.clone().invert();
  const scale = solid.mesh.matrixWorld.getMaxScaleOnAxis();
  const local = new THREE.Vector3();
  let worst = 0;
  for (const point of points) {
    if (point.distanceToSquared(solid.centre) > solid.reach) continue;
    worst = Math.max(
      worst,
      solid.depth(local.copy(point).applyMatrix4(inverse)) * scale,
    );
  }
  return worst;
}

for (const [name, build] of Object.entries(PLATE_SCENES)) {
  test(`nothing passes through anything else: ${name}`, async () => {
    const scene = build(createHands(await loadModel()));
    const { solids, hands } = collect(scene.root);
    const pointer = { x: 0, y: 0, active: false, overCube: false };
    const found = new Map();
    const note = (a, b, depth, limit, time) => {
      if (depth <= limit) return;
      const key = `${a.name} in ${b.name}`;
      const known = found.get(key) ?? { depth: 0, from: time };
      found.set(key, {
        from: known.from,
        to: time,
        ...(depth > known.depth
          ? { depth, at: time }
          : { depth: known.depth, at: known.at }),
      });
    };

    for (let time = 0; time < SECONDS; time += STEP) {
      scene.update(time, STEP, pointer);
      scene.root.updateMatrixWorld(true);
      const visible = solids.filter(({ mesh }) => {
        const size = mesh.matrixWorld.getMaxScaleOnAxis();
        return mesh.visible && size > 0.02;
      });
      for (const solid of visible) {
        solid.centre = new THREE.Vector3().setFromMatrixPosition(
          solid.mesh.matrixWorld,
        );
        solid.mesh.geometry.computeBoundingSphere();
        solid.reach =
          (solid.mesh.geometry.boundingSphere.radius *
            solid.mesh.matrixWorld.getMaxScaleOnAxis()) **
          2;
        solid.movedPoints = solid.points.map((p) =>
          p.clone().applyMatrix4(solid.mesh.matrixWorld),
        );
      }
      for (const a of visible) {
        for (const b of visible) {
          if (a === b) continue;
          // The gate slides in its frame and the key into its base.
          if (name === "authority" && !isCube(a) && !isCube(b)) continue;
          note(a, b, deepest(a.movedPoints, b), SOLID_LIMIT, time);
        }
      }
      for (const hand of hands) {
        const count = hand.mesh.geometry.getAttribute("position").count;
        const points = Array.from({ length: count }, (_, i) =>
          hand.mesh
            .getVertexPosition(i, new THREE.Vector3())
            .applyMatrix4(hand.mesh.matrixWorld),
        );
        // Triangle centres too, so long triangles cannot straddle an edge.
        const index = hand.mesh.geometry.getIndex();
        for (let i = 0; i < index.count; i += 3) {
          points.push(
            new THREE.Vector3()
              .add(points[index.getX(i)])
              .add(points[index.getX(i + 1)])
              .add(points[index.getX(i + 2)])
              .divideScalar(3),
          );
        }
        const xs = points.map((point) => point.x);
        hand.span = [Math.min(...xs), Math.max(...xs)];
        for (const solid of visible) {
          note(hand, solid, deepest(points, solid), HAND_LIMIT, time);
        }
      }
      // Two hands work side by side, so each keeps to its own half.
      if (hands.length === 2) {
        const [first, second] = hands;
        const overlap =
          Math.min(first.span[1], second.span[1]) -
          Math.max(first.span[0], second.span[0]);
        note(first, second, overlap, 0, time);
      }
    }
    const report = [...found].map(
      ([pair, { depth, at, from, to }]) =>
        `${pair}: ${depth.toFixed(3)} at ${at.toFixed(2)} s (${from.toFixed(2)}-${to.toFixed(2)})`,
    );
    assert.deepEqual(report, []);
  });
}
