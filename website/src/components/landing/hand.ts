import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { clone as cloneSkinned } from "three/examples/jsm/utils/SkeletonUtils.js";
import { handFragmentShader, handVertexShader } from "./cube-shaders";

// The WebXR generic hand, MIT licensed; see public/models/hand.LICENSE.md.
const MODEL_URL = "/models/hand.glb";
/** Model metres to scene units: a hand about as long as the cube is wide. */
const SCALE = 12;
const FINGERS = ["index", "middle", "ring", "pinky"] as const;
const JOINTS = ["proximal", "intermediate", "distal"] as const;

/** Bend per finger; 0 is flat, 1 is a closed fist. */
export interface HandPose {
  index: number;
  middle: number;
  ring: number;
  pinky: number;
  /** 0 stands away from the palm, 1 reaches across it. */
  thumb: number;
}

export const POSES = {
  open: { index: 0.05, middle: 0.02, ring: 0.05, pinky: 0.08, thumb: 0 },
  /** Thumb swung aside, so the palm can lie flat against something. */
  flat: { index: 0.05, middle: 0.05, ring: 0.05, pinky: 0.05, thumb: -0.6 },
  cradle: { index: 0.2, middle: 0.24, ring: 0.28, pinky: 0.32, thumb: 0.1 },
  point: { index: 0.04, middle: 0.72, ring: 0.82, pinky: 0.86, thumb: 0.75 },
  reach: { index: 0.1, middle: 0.32, ring: 0.42, pinky: 0.48, thumb: 0.3 },
} satisfies Record<string, HandPose>;

/** The two ends of a grip; the hand closes until it fits what it holds. */
const GRIP_OPEN: HandPose = {
  index: 0.08,
  middle: 0.08,
  ring: 0.1,
  pinky: 0.14,
  thumb: 0.2,
};
const GRIP_CLOSED: HandPose = {
  index: 0.62,
  middle: 0.64,
  ring: 0.68,
  pinky: 0.74,
  thumb: 0.75,
};
/** From a fingertip joint to the skin, in scene units. */
export const SKIN = 0.09;
/** From the palm centre to whatever a flat hand lies against. */
export const PALM = 0.37;

export function blendPose(
  from: HandPose,
  to: HandPose,
  amount: number,
): HandPose {
  const mix = (a: number, b: number): number => a + (b - a) * amount;
  return {
    index: mix(from.index, to.index),
    middle: mix(from.middle, to.middle),
    ring: mix(from.ring, to.ring),
    pinky: mix(from.pinky, to.pinky),
    thumb: mix(from.thumb, to.thumb),
  };
}

interface Joint {
  bone: THREE.Object3D;
  /** Local rotation is `before * bend(axis) * after`. */
  before: THREE.Quaternion;
  after: THREE.Quaternion;
  axis: THREE.Vector3;
  /** Radians at full bend. */
  range: number;
  finger: keyof HandPose;
}

/**
 * A posable hand. In its own space the palm centre is the origin, fingers
 * point along +Y, the palm faces +Z, and the thumb is on -X (+X if mirrored).
 */
export class Hand {
  readonly object = new THREE.Group();
  private readonly joints: Joint[] = [];
  private readonly tips: Record<keyof HandPose, THREE.Object3D>;
  private readonly grips = new Map<number, HandPose>();

  constructor(model: THREE.Object3D, mirrored: boolean) {
    model.updateMatrixWorld(true);
    const bone = (name: string): THREE.Object3D => {
      const found = model.getObjectByName(name);
      if (!found) throw new Error(`Hand model has no joint "${name}"`);
      return found;
    };
    // The model lists its joints side by side; chain them so bends add up.
    const wrist = bone("wrist");
    const chains = FINGERS.map((finger) => [
      bone(`${finger}-finger-metacarpal`),
      ...JOINTS.map((joint) => bone(`${finger}-finger-phalanx-${joint}`)),
      bone(`${finger}-finger-tip`),
    ]);
    const thumb = [
      bone("thumb-metacarpal"),
      bone("thumb-phalanx-proximal"),
      bone("thumb-phalanx-distal"),
      bone("thumb-tip"),
    ];
    for (const chain of [...chains, thumb]) {
      [wrist, ...chain].reduce((parent, child) => {
        parent.attach(child);
        return child;
      });
    }

    this.tips = {
      index: chains[0][4],
      middle: chains[1][4],
      ring: chains[2][4],
      pinky: chains[3][4],
      thumb: thumb[3],
    };

    const palm = new THREE.Vector3(1, 0, 0);
    chains.forEach((chain, i) => {
      const ranges = [1.5, 1.75, 1.2];
      ranges.forEach((range, j) =>
        this.addJoint(chain[j + 1], chain[j + 2], palm, range, FINGERS[i]),
      );
    });
    const across = new THREE.Vector3(0.75, -0.1, 0.65);
    [0.75, 0.6, 0.8].forEach((range, j) =>
      this.addJoint(thumb[j], thumb[j + 1], across, range, "thumb"),
    );

    const upright = new THREE.Group();
    upright.matrixAutoUpdate = false;
    upright.matrix
      .makeBasis(
        new THREE.Vector3(0, 0, 1),
        new THREE.Vector3(0, -1, 0),
        new THREE.Vector3(1, 0, 0),
      )
      // Rows above are the hand axes in model space; invert to map onto them.
      .invert()
      .premultiply(
        new THREE.Matrix4().makeScale(mirrored ? -SCALE : SCALE, SCALE, SCALE),
      )
      .multiply(new THREE.Matrix4().makeTranslation(0.03, 0.01, -0.008));
    upright.add(model);
    this.object.add(upright);
  }

  pose(pose: HandPose): void {
    const bend = new THREE.Quaternion();
    for (const joint of this.joints) {
      bend.setFromAxisAngle(joint.axis, pose[joint.finger] * joint.range);
      joint.bone.quaternion
        .copy(joint.before)
        .multiply(bend)
        .multiply(joint.after);
    }
  }

  /** Put the palm at a point, given where the fingers and the palm face. */
  place(
    position: THREE.Vector3,
    fingers: THREE.Vector3,
    palm: THREE.Vector3,
  ): void {
    const y = fingers.clone().normalize();
    const z = palm.clone().addScaledVector(y, -palm.dot(y)).normalize();
    const x = new THREE.Vector3().crossVectors(y, z);
    this.object.quaternion.setFromRotationMatrix(
      new THREE.Matrix4().makeBasis(x, y, z),
    );
    this.object.position.copy(position);
  }

  /** Slide the posed, placed hand until a fingertip is exactly at a point. */
  touch(finger: keyof HandPose, point: THREE.Vector3): void {
    const tip = this.tipOffset(finger).applyQuaternion(this.object.quaternion);
    this.object.position.copy(point).sub(tip);
  }

  /**
   * Hold something `width` thick, centred on a point, between thumb and
   * fingers. `axis` runs from the thumb to the fingers; `palm` is the way from
   * the object to the palm. `spread` opens the grip without moving it.
   */
  hold(
    point: THREE.Vector3,
    axis: THREE.Vector3,
    palm: THREE.Vector3,
    width: number,
    spread = 0,
  ): void {
    this.pose(blendPose(this.gripFor(width), GRIP_OPEN, spread));
    const thumb = this.tipOffset("thumb");
    const fingers = this.tipOffset("index").lerp(this.tipOffset("middle"), 0.5);
    const middle = thumb.clone().lerp(fingers, 0.5);
    const from = frame(fingers.clone().sub(thumb), middle.clone().negate());
    const to = frame(axis, palm);
    this.object.quaternion.setFromRotationMatrix(to.multiply(from.transpose()));
    this.object.position
      .copy(point)
      .sub(middle.applyQuaternion(this.object.quaternion));
  }

  /** The pose whose fingertips close on something this wide. */
  private gripFor(width: number): HandPose {
    const known = this.grips.get(width);
    if (known) return known;
    let [open, closed] = [0, 1];
    for (let i = 0; i < 14; i++) {
      const amount = (open + closed) / 2;
      this.pose(blendPose(GRIP_OPEN, GRIP_CLOSED, amount));
      const gap = this.tipOffset("index")
        .lerp(this.tipOffset("middle"), 0.5)
        .distanceTo(this.tipOffset("thumb"));
      if (gap > width + SKIN * 2) open = amount;
      else closed = amount;
    }
    const pose = blendPose(GRIP_OPEN, GRIP_CLOSED, open);
    this.grips.set(width, pose);
    return pose;
  }

  /** A fingertip in the hand's own space, before it is placed. */
  private tipOffset(finger: keyof HandPose): THREE.Vector3 {
    this.object.updateWorldMatrix(true, true);
    return this.object.worldToLocal(
      this.tips[finger].getWorldPosition(new THREE.Vector3()),
    );
  }

  private addJoint(
    bone: THREE.Object3D,
    next: THREE.Object3D,
    towards: THREE.Vector3,
    range: number,
    finger: keyof HandPose,
  ): void {
    const direction = next
      .getWorldPosition(new THREE.Vector3())
      .sub(bone.getWorldPosition(new THREE.Vector3()));
    this.joints.push({
      bone,
      before: bone.parent!.getWorldQuaternion(new THREE.Quaternion()).invert(),
      after: bone.getWorldQuaternion(new THREE.Quaternion()),
      axis: direction.cross(towards).normalize(),
      range,
      finger,
    });
  }
}

/** A right-handed frame along `x`, with `y` as close to its hint as it goes. */
function frame(x: THREE.Vector3, y: THREE.Vector3): THREE.Matrix4 {
  const a = x.clone().normalize();
  const b = y.clone().addScaledVector(a, -y.dot(a)).normalize();
  return new THREE.Matrix4().makeBasis(
    a,
    b,
    new THREE.Vector3().crossVectors(a, b),
  );
}

/** Take the cap off the wrist and carry its edge on into a forearm that can leave the frame. */
function withForearm(source: THREE.BufferGeometry): THREE.BufferGeometry {
  const position = source.getAttribute("position");
  const normal = source.getAttribute("normal");
  const all = source.getIndex()!;
  const isCap = (i: number): boolean =>
    position.getY(i) > 0.06 && normal.getY(i) > 0.5;
  const index: number[] = [];
  for (let i = 0; i < all.count; i += 3) {
    const corners = [all.getX(i), all.getX(i + 1), all.getX(i + 2)];
    if (!corners.every(isCap)) index.push(...corners);
  }
  const key = (i: number): string =>
    [position.getX(i), position.getY(i), position.getZ(i)]
      .map((v) => v.toFixed(5))
      .join();

  const edges = new Map<string, [number, number]>();
  for (let i = 0; i < index.length; i += 3) {
    const corners = index.slice(i, i + 3);
    corners.forEach((a, k) => {
      const b = corners[(k + 1) % 3];
      if (!edges.delete(`${key(b)}|${key(a)}`)) {
        edges.set(`${key(a)}|${key(b)}`, [a, b]);
      }
    });
  }
  const rim = [...edges.values()];
  const centre = new THREE.Vector3();
  for (const [a] of rim) {
    centre.add(new THREE.Vector3().fromBufferAttribute(position, a));
  }
  centre.divideScalar(Math.max(1, rim.length));

  const rings = [
    { along: 0, width: 1 },
    { along: 0.05, width: 0.98 },
    { along: 0.13, width: 1.12 },
    { along: 0.4, width: 1.4 },
  ];
  const wrist = source.getAttribute("skinIndex").getX(rim[0]?.[0] ?? 0);
  const positions = [...position.array];
  const normals = [...normal.array];
  const skinIndex = [...source.getAttribute("skinIndex").array];
  const skinWeight = [...source.getAttribute("skinWeight").array];
  const indices = [...index];

  const add = (vertex: number, ring: (typeof rings)[number]): number => {
    const p = new THREE.Vector3().fromBufferAttribute(position, vertex);
    const out = p.clone().sub(centre).setY(0);
    const n =
      ring.along === 0
        ? new THREE.Vector3().fromBufferAttribute(normal, vertex)
        : out.clone().normalize();
    positions.push(
      centre.x + out.x * ring.width,
      p.y + ring.along,
      centre.z + out.z * ring.width,
    );
    normals.push(n.x, n.y, n.z);
    skinIndex.push(wrist, 0, 0, 0);
    skinWeight.push(1, 0, 0, 0);
    return positions.length / 3 - 1;
  };
  for (const [a, b] of rim) {
    for (let r = 0; r + 1 < rings.length; r++) {
      const [a0, b0] = [add(a, rings[r]), add(b, rings[r])];
      const [a1, b1] = [add(a, rings[r + 1]), add(b, rings[r + 1])];
      indices.push(b0, a0, a1, b0, a1, b1);
    }
  }

  const result = new THREE.BufferGeometry();
  result.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  result.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  result.setAttribute(
    "skinIndex",
    new THREE.Uint16BufferAttribute(skinIndex, 4),
  );
  result.setAttribute(
    "skinWeight",
    new THREE.Float32BufferAttribute(skinWeight, 4),
  );
  result.setIndex(indices);
  return result;
}

export type HandFactory = (mirrored?: boolean) => Hand;

/** Turns the loaded model into hands that all share its geometry. */
export function createHands(model: THREE.Object3D): HandFactory {
  const material = new THREE.ShaderMaterial({
    vertexShader: handVertexShader,
    fragmentShader: handFragmentShader,
    blending: THREE.NoBlending,
    side: THREE.DoubleSide,
  });
  model.traverse((node) => {
    if (!(node instanceof THREE.SkinnedMesh)) return;
    node.geometry = withForearm(node.geometry);
    node.material = material;
    node.frustumCulled = false;
  });
  return (mirrored = false) => new Hand(cloneSkinned(model), mirrored);
}

export async function loadHands(): Promise<HandFactory> {
  const { scene } = await new GLTFLoader().loadAsync(MODEL_URL);
  return createHands(scene);
}
