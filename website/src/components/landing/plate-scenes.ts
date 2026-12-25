import * as THREE from "three";
import { progress, type Pointer } from "./cube-expression";
import { POSES, blendPose, type Hand, type HandFactory } from "./hand";
import { Character, box, path, ring, solid } from "./plate-kit";

export type PlateName =
  | "regent"
  | "memory"
  | "workbench"
  | "governance"
  | "models"
  | "everywhere"
  | "mind"
  | "authority"
  | "vessel"
  | "continuity"
  | "closing";

export interface PlateScene {
  root: THREE.Group;
  /** Dithered disc behind everything: x, y, radius. */
  moon: [number, number, number];
  /** Floor shadow: x, y, half width, half height. */
  floor: [number, number, number, number];
  /** A telling moment, shown when motion is reduced. */
  still: number;
  update(time: number, dt: number, pointer: Pointer): void;
}

type Builder = (hands: HandFactory) => PlateScene;

const vec = (x: number, y: number, z = 0): THREE.Vector3 =>
  new THREE.Vector3(x, y, z);

const { lerp, smoothstep } = THREE.MathUtils;

/** 0 to 1 between two moments of a loop. */
const during = smoothstep;

/** Rises between a and b, falls between c and d. */
const pulse = (t: number, a: number, b: number, c: number, d: number): number =>
  smoothstep(t, a, b) * (1 - smoothstep(t, c, d));

/** What the cube looks at: the reader's pointer, else something in the scene. */
function attend(
  pointer: Pointer,
  x: number,
  y: number,
  amazed = false,
): Pointer {
  if (pointer.active)
    return { ...pointer, overCube: pointer.overCube || amazed };
  return { x, y, active: true, overCube: amazed };
}

/** One of each shape: the interchangeable engines. */
const engines = (size: number): THREE.Mesh[] => [
  solid(new THREE.SphereGeometry(size * 0.62, 32, 20)),
  solid(new THREE.OctahedronGeometry(size * 0.8).toNonIndexed()),
  solid(new THREE.CylinderGeometry(size * 0.5, size * 0.5, size, 32)),
  solid(new THREE.ConeGeometry(size * 0.62, size * 1.1, 4).toNonIndexed()),
  solid(new THREE.TorusGeometry(size * 0.45, size * 0.2, 14, 32)),
];

/** Banner pose: the cube rides on an open palm while projects report in. */
const regent: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands();
  const cube = new Character(1.1);
  const orbit = ring(1.62);
  orbit.rotation.set(1.25, 0.25, 0);
  const projects = [0, 1, 2, 3].map(() => box(0.26, 0.26, 0.26));
  root.add(hand.object, cube.object, orbit, ...projects);

  return {
    root,
    moon: [0.35, 0.45, 1.3],
    floor: [0, -9, 1, 1],
    still: 2,
    update(time, dt, pointer) {
      const t = time % 4;
      const bob = Math.sin(time * 1.3) * 0.05;
      const land = pulse(t, 2.9, 3.05, 3.1, 3.7);
      hand.place(
        vec(0.12, -0.92 + bob * 0.6 - land * 0.06, 0),
        vec(-1, 0.02, 0.3),
        vec(0.05, 0.85, 0.62),
      );
      hand.pose(blendPose(POSES.cradle, POSES.grasp, land * 0.4));
      cube.object.position.set(0, 0.02 + bob - land * 0.07, 0.1);
      cube.update(time, dt, attend(pointer, Math.cos(time), 0.6, land > 0.3));
      // Each loop one project leaves the orbit and drops in from above.
      const caller = Math.floor(time / 4) % projects.length;
      projects.forEach((project, i) => {
        const angle = time * 0.5 + (i / projects.length) * Math.PI * 2;
        const at = vec(
          Math.cos(angle) * 1.62,
          Math.sin(angle) * 1.62,
        ).applyEuler(orbit.rotation);
        const call = i === caller ? during(t, 1.4, 2.9) : 0;
        const back = i === caller ? during(t, 3.2, 3.95) : 0;
        at.lerp(vec(0, 0.8 + Math.sin(call * Math.PI) * 0.9, 0.1), call);
        if (back > 0) {
          at.set(Math.cos(angle) * 1.62, Math.sin(angle) * 1.62, 0).applyEuler(
            orbit.rotation,
          );
        }
        project.position.copy(at);
        project.scale.setScalar(
          Math.max(
            0.001,
            1 - during(t, 2.75, 2.95) * (i === caller ? 1 : 0) + back,
          ),
        );
        project.rotation.set(time * 0.7 + i, time * 0.5, 0);
      });
    },
  };
};

/** The hand draws one page out of the stack for the cube, and files it back. */
const memory: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.8);
  const sheets = [0, 1, 2, 3, 4, 5, 6].map(() => box(1.75, 0.1, 1.25));
  root.add(hand.object, cube.object, ...sheets);

  return {
    root,
    moon: [-0.1, 0.35, 1.35],
    floor: [-0.35, -1.62, 1.35, 0.16],
    still: 2.2,
    update(time, dt, pointer) {
      const t = time % 6;
      const pull = pulse(t, 1.1, 2.1, 3.4, 4.4);
      const grip = pulse(t, 0.5, 1, 4.5, 5);
      sheets.forEach((sheet, i) => {
        const breathe = Math.sin(time * 1.2 - i * 0.5) * 0.012;
        sheet.position.set(-0.42, -1.3 + i * 0.215 + breathe, 0);
        sheet.rotation.set(0.2, -0.42 + Math.sin(i * 2.1) * 0.07, 0);
        if (i === 4) sheet.position.x += pull * 0.72;
      });
      const page = sheets[4].position;
      hand.place(
        vec(
          page.x + 1.62 + (1 - grip) * 0.5,
          page.y + 0.24 + (1 - grip) * 0.12,
          0.42,
        ),
        vec(-1, -0.08, 0.05),
        vec(-0.1, -0.75, 0.6),
      );
      hand.pose(blendPose(POSES.reach, POSES.pinch, grip * 0.8));
      cube.object.position.set(-0.42, 0.62 + Math.sin(time * 1.2) * 0.02, 0);
      cube.update(time, dt, attend(pointer, pull * 1.2 - 0.2, -0.9 * pull));
    },
  };
};

/** A finger taps the window; the tap ripples and the cube looks up. */
const workbench: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.85);
  const page = box(2.3, 1.65, 0.12, "window");
  const canvas = box(1.5, 1.1, 0.1, "window");
  const ripples = [ring(0.2, 0.005), ring(0.2, 0.005)];
  root.add(hand.object, cube.object, page, canvas, ...ripples);

  return {
    root,
    moon: [0.15, 0.3, 1.45],
    floor: [-0.2, -1.62, 1.4, 0.15],
    still: 1.25,
    update(time, dt, pointer) {
      const t = time % 3.4;
      const tap = pulse(t, 0.8, 1.05, 1.15, 1.5);
      const sway = Math.sin(time * 0.8) * 0.04;
      page.position.set(-0.2, 0.42 - tap * 0.02, -tap * 0.08);
      page.rotation.set(-0.04 - tap * 0.04, 0.32 + sway, 0);
      canvas.position.set(0.75, 1.08 + sway, -0.7);
      canvas.rotation.set(0, 0.32 + sway, 0);
      const spot = vec(0.42, 0.12, 0.1);
      ripples.forEach((ripple, i) => {
        const age = progress(t, 1.05 + i * 0.22, 1.1);
        ripple.position.copy(spot);
        ripple.rotation.copy(page.rotation);
        ripple.scale.setScalar(0.3 + age * 2.6);
        ripple.visible = age > 0 && age < 0.97;
      });
      hand.place(
        vec(
          0.98 + (1 - tap) * 0.16,
          -1.02 - (1 - tap) * 0.16,
          0.75 + (1 - tap) * 0.25,
        ),
        vec(-0.42, 0.9, -0.36),
        vec(-0.15, -0.35, -0.9),
      );
      hand.pose(POSES.point);
      cube.object.position.set(
        -0.95,
        -1.02 + Math.sin(time * 1.4) * 0.03,
        0.55,
      );
      cube.update(time, dt, attend(pointer, 0.9, 0.7, tap > 0.5));
    },
  };
};

/** Stop means stop: the cube waits at the raised hand until it is let past. */
const governance: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1);
  const lane = path([vec(-2.4, -0.98), vec(0, -0.98), vec(2.4, -0.98)]);
  root.add(hand.object, cube.object, lane);

  return {
    root,
    moon: [0, 0.25, 1.4],
    floor: [0, -1.12, 1.9, 0.13],
    still: 2.2,
    update(time, dt, pointer) {
      const t = time % 7;
      const arrive = progress(t, 0, 1.3);
      const allow = pulse(t, 3.2, 4, 5.9, 6.7);
      const leave = during(t, 3.9, 5.6);
      const nudge =
        pulse(t, 1.8, 1.95, 1.95, 2.2) + pulse(t, 2.5, 2.65, 2.65, 2.9);
      cube.object.position.set(
        lerp(-2.9, -0.78, arrive) + nudge * 0.1 + leave * 3.8,
        -0.42 + Math.abs(Math.sin(leave * Math.PI * 3)) * 0.14,
        0,
      );
      hand.place(
        vec(
          0.62 + nudge * 0.04 + allow * 0.35,
          -0.12 - allow * 1.35,
          0.1 + allow * 0.4,
        ),
        vec(-0.05 - allow * 0.35, 1, -0.05),
        vec(-1, 0, 0.55),
      );
      hand.pose(blendPose(POSES.open, POSES.cradle, allow));
      cube.update(
        time,
        dt,
        attend(pointer, 1, 0.5 - allow * 0.6, allow > 0.4 && leave < 0.5),
      );
    },
  };
};

/** A flick turns the carousel of engines; the cube in the middle stays put. */
const models: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1.05);
  const shapes = engines(0.52);
  const track = ring(1.45);
  track.rotation.x = Math.PI / 2 - 0.42;
  track.position.y = -0.62;
  root.add(hand.object, cube.object, track, ...shapes);

  return {
    root,
    moon: [-0.1, 0.5, 1.3],
    floor: [0, -1.72, 1.2, 0.12],
    still: 1.3,
    update(time, dt, pointer) {
      const period = 2.8;
      const t = time % period;
      const step = Math.floor(time / period) + progress(t, 1, 1.3);
      const flick = pulse(t, 0.7, 1.25, 1.4, 2.2);
      shapes.forEach((shape, i) => {
        const angle = Math.PI / 2 - ((i + step) / shapes.length) * Math.PI * 2;
        shape.position
          .set(Math.cos(angle) * 1.45, 0, Math.sin(angle) * 1.45)
          .applyAxisAngle(vec(1, 0, 0), 0.42)
          .add(track.position);
        shape.rotation.set(0.35, time * 0.6 + i, 0.15);
      });
      hand.place(
        vec(1.95 - flick * 0.42, -1.32 + flick * 0.04, 1.2),
        vec(-0.96, 0.22, 0.1),
        vec(-0.2, -0.7, -0.55),
      );
      hand.pose(blendPose(POSES.point, POSES.reach, 0.15));
      cube.object.position.set(0, 0.5 + Math.sin(time * 1.3) * 0.04, 0);
      cube.update(time, dt, attend(pointer, 0.5 - flick * 1.2, -0.8));
    },
  };
};

/** The world spins on a fingertip, with the cube along for the ride. */
const everywhere: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.68);
  const globe = solid(new THREE.SphereGeometry(0.92, 48, 32), "globe");
  const orbit = ring(1.55);
  orbit.rotation.set(1.3, -0.3, 0);
  const homes = [0, 1, 2].map(() => box(0.22, 0.22, 0.22));
  root.add(hand.object, cube.object, globe, orbit, ...homes);

  return {
    root,
    moon: [0.3, 0.45, 1.45],
    floor: [0, -9, 1, 1],
    still: 2,
    update(time, dt, pointer) {
      const wobble = Math.sin(time * 1.7) * 0.05;
      globe.position.set(wobble * 0.5, 0.12, 0);
      globe.rotation.set(0.25, time * 0.9, wobble);
      hand.place(
        vec(0.17 + wobble * 0.6, -1.92, 0.05),
        vec(wobble * 0.5, 1, 0),
        vec(0.25, 0, -1),
      );
      hand.pose(POSES.point);
      cube.object.position.set(
        wobble * 1.4,
        1.34 + Math.abs(wobble) * 0.3,
        0.1,
      );
      cube.object.rotation.z = -wobble * 1.5;
      cube.update(time, dt, attend(pointer, Math.sin(time * 0.9), -0.4));
      homes.forEach((home, i) => {
        const angle = -time * 0.45 + (i / homes.length) * Math.PI * 2;
        home.position
          .set(Math.cos(angle) * 1.55, Math.sin(angle) * 1.55, 0)
          .applyEuler(orbit.rotation)
          .add(vec(0, 0.12));
        home.rotation.set(time * 0.6, time * 0.4 + i, 0);
      });
    },
  };
};

/** Creation of Adam: each touch swaps the engine below, never the cube. */
const mind: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1.35);
  const shapes = engines(0.66);
  const sparks = [ring(0.16, 0.005), ring(0.16, 0.005)];
  root.add(hand.object, cube.object, ...shapes, ...sparks);

  return {
    root,
    moon: [-1.1, 0.25, 1.45],
    floor: [-1.1, -1.72, 1.2, 0.12],
    still: 1.75,
    update(time, dt, pointer) {
      const period = 4;
      const t = time % period;
      const touch = pulse(t, 0.6, 1.6, 1.9, 3);
      const turn = Math.floor(time / period);
      const swap = progress(t, 1.65, 0.9);
      cube.object.position.set(
        -1.1 + touch * 0.06,
        0.42 + Math.sin(time * 1.2) * 0.04,
        0,
      );
      shapes.forEach((shape, i) => {
        const slot = (i - turn + shapes.length * 1000) % shapes.length;
        const x = slot === 0 ? -swap * 3 : slot === 1 ? 3 - swap * 3 : 9;
        shape.visible = Math.abs(x) < 2;
        shape.position.set(-1.1 + x, -1.12 - Math.abs(x) * 0.1, 0.1);
        shape.scale.setScalar(Math.max(0.01, 1 - Math.abs(x) / 2));
        shape.rotation.set(0.3, time * 0.7, x);
      });
      hand.place(
        vec(1.42 - touch * 0.32, 0.12 + touch * 0.12, 0.15),
        vec(-1, 0.16, 0.06),
        vec(-0.1, -0.7, 0.62),
      );
      hand.pose(blendPose(POSES.cradle, POSES.point, 0.35 + touch * 0.3));
      sparks.forEach((spark, i) => {
        const age = progress(t, 1.6 + i * 0.16, 0.9);
        spark.position.set(-0.3, 0.42, 0.9);
        spark.scale.setScalar(0.3 + age * 3);
        spark.visible = age > 0 && age < 0.96;
      });
      cube.update(time, dt, attend(pointer, 1, -0.05, touch > 0.9));
    },
  };
};

/** Nothing passes the gate until a finger presses the key. */
const authority: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1);
  const posts = [-0.72, 0.72].map((z) => {
    const post = box(0.3, 2.1, 0.3);
    post.position.set(-0.35, -0.15, z);
    return post;
  });
  const lintel = box(0.36, 0.3, 1.9);
  lintel.position.set(-0.35, 1.02, 0);
  const door = box(0.12, 2, 1.16);
  const key = solid(new THREE.CylinderGeometry(0.42, 0.42, 0.3, 40));
  const base = box(1.25, 0.24, 1.1);
  base.position.set(1.75, -1.1, 0.2);
  const gate = new THREE.Group();
  gate.add(...posts, lintel, door);
  gate.rotation.y = -0.5;
  const lane = path([vec(-4, -1.12), vec(-1, -1.12), vec(1, -1.12)]);
  root.add(hand.object, cube.object, gate, key, base, lane);

  return {
    root,
    moon: [-0.2, 0.3, 1.5],
    floor: [-0.3, -1.4, 2.9, 0.13],
    still: 1.2,
    update(time, dt, pointer) {
      const t = time % 7;
      const press = pulse(t, 1.4, 1.8, 3.6, 4.1);
      const open = pulse(t, 1.75, 2.5, 4.2, 4.9);
      const arrive = progress(t, 0, 1.2);
      const leave = during(t, 2.5, 4.1);
      door.position.set(-0.35, -0.18 + open * 1.5, 0);
      key.position.set(1.75, -0.88 - press * 0.12, 0.2);
      cube.object.position.set(
        lerp(-4.2, -2.05, arrive) + leave * 2.55,
        -0.62 + Math.abs(Math.sin(leave * Math.PI * 2)) * 0.12,
        lerp(0, -0.1, leave),
      );
      cube.object.scale.setScalar(Math.max(0.01, 1 - during(t, 5.8, 6.5)));
      hand.place(
        vec(2.42, 0.2 - press * 0.16 + (1 - press) * 0.18, 0.3),
        vec(-0.52, -0.82, -0.05),
        vec(-0.55, -0.35, 0.6),
      );
      hand.pose(POSES.point);
      cube.update(
        time,
        dt,
        attend(pointer, 1, 0.1, press > 0.6 && leave < 0.3),
      );
    },
  };
};

/** Two hands keep the cube; strays outside the circle bounce off. */
const vessel: Builder = (hands) => {
  const root = new THREE.Group();
  const left = hands();
  const right = hands(true);
  const cube = new Character(1.1);
  const circles = [ring(2.05), ring(2.3)];
  for (const circle of circles) {
    circle.rotation.x = Math.PI / 2 - 0.35;
    circle.position.y = -0.75;
  }
  const strays = [0, 1].map(() =>
    solid(new THREE.OctahedronGeometry(0.24).toNonIndexed()),
  );
  root.add(left.object, right.object, cube.object, ...circles, ...strays);

  return {
    root,
    moon: [0, 0.35, 1.5],
    floor: [0, -9, 1, 1],
    still: 2.2,
    update(time, dt, pointer) {
      const breathe = Math.sin(time * 1.1) * 0.5 + 0.5;
      [left, right].forEach((hand, i) => {
        const side = i === 0 ? -1 : 1;
        hand.place(
          vec(side * (1.12 + breathe * 0.12), -0.86 + breathe * 0.05, 0.05),
          vec(-side * 0.12, 1, -0.3),
          vec(-side, 0.25, 0.12),
        );
        hand.pose(blendPose(POSES.cradle, POSES.grasp, 0.45 - breathe * 0.3));
      });
      cube.object.position.set(0, 0.08 + breathe * 0.06, 0);
      strays.forEach((stray, i) => {
        const side = i === 0 ? -1 : 1;
        const t = (time + i * 1.7) % 3.4;
        const hit = t < 1.5 ? 1 - (t / 1.5) ** 2 : progress(t, 1.5, 1.9);
        stray.position.set(side * (2.15 + hit * 1.9), 0.55 + hit * 0.7, 0);
        stray.rotation.set(time * 1.4, time, 0);
      });
      cube.update(time, dt, attend(pointer, Math.sin(time * 0.92), 0.3));
    },
  };
};

/** The hand carries the cube on from one platform to the next. */
const continuity: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.92);
  const stops = [-2.15, 0, 2.15];
  const plinths = stops.map(() => box(1.35, 0.42, 1.2));
  const arcs = [0, 1].map((i) =>
    path([
      vec(stops[i], -0.7),
      vec((stops[i] + stops[i + 1]) / 2, 0.5),
      vec(stops[i + 1], -0.7),
    ]),
  );
  root.add(hand.object, cube.object, ...plinths, ...arcs);

  return {
    root,
    moon: [0, 0.35, 1.5],
    floor: [0, -1.6, 3.3, 0.14],
    still: 1.6,
    update(time, dt, pointer) {
      const period = 3.6;
      const t = time % period;
      const route = [0, 1, 2, 1];
      const leg = Math.floor(time / period) % route.length;
      const from = stops[route[leg]];
      const to = stops[route[(leg + 1) % route.length]];
      const travel = during(t, 1, 2.3);
      const grip = pulse(t, 0.3, 0.8, 2.5, 2.9);
      const x = lerp(from, to, travel);
      const lift = Math.sin(travel * Math.PI) * 0.72;
      cube.object.position.set(x, -0.46 + lift, 0);
      cube.object.rotation.z = 0.02 - Math.sin(travel * Math.PI * 2) * 0.12;
      // Between moves the hand rises and waits above the cube.
      hand.place(
        vec(x + 0.42, 0.62 + lift + (1 - grip) * 0.35, -0.12),
        vec(-0.72, -0.62, 0.35),
        vec(-0.45, -0.85, -0.15),
      );
      hand.pose(blendPose(POSES.cradle, POSES.grasp, grip));
      plinths.forEach((plinth, i) => {
        const near = Math.max(0, 1 - Math.abs(x - stops[i]) / 1.2);
        plinth.position.set(
          stops[i],
          -1.16 - near * (1 - Math.min(1, lift * 2)) * 0.05,
          0,
        );
        plinth.rotation.set(0.24, -0.35, 0);
      });
      cube.update(
        time,
        dt,
        attend(pointer, Math.sign(to - from) * 0.9, 0.2, lift > 0.5),
      );
    },
  };
};

/** A pat on the head to finish. */
const closing: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1.7);
  root.add(hand.object, cube.object);

  return {
    root,
    moon: [0.2, 0.3, 1.5],
    floor: [0, -1.55, 1.9, 0.15],
    still: 1.2,
    update(time, dt, pointer) {
      const t = time % 5;
      const near = pulse(t, 0.5, 1.2, 3.4, 4.3);
      const pat = near * (0.5 - 0.5 * Math.cos(Math.max(0, t - 1.2) * 8.5));
      cube.object.position.set(-0.1, -0.42 - pat * 0.08, 0);
      cube.object.scale.set(1 + pat * 0.03, 1 - pat * 0.06, 1 + pat * 0.03);
      hand.place(
        vec(
          0.72 + (1 - near) * 0.9,
          1.02 - pat * 0.14 + (1 - near) * 0.5,
          0.25,
        ),
        vec(-1, -0.12 - pat * 0.12, 0.15),
        vec(-0.1, -1, 0.35),
      );
      hand.pose(POSES.cradle);
      cube.update(time, dt, attend(pointer, 0.5, 0.9));
    },
  };
};

export const PLATE_SCENES: Record<PlateName, Builder> = {
  regent,
  memory,
  workbench,
  governance,
  models,
  everywhere,
  mind,
  authority,
  vessel,
  continuity,
  closing,
};
