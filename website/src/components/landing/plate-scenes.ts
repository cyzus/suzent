import * as THREE from "three";
import { progress, type Pointer } from "./cube-expression";
import type { Backdrop } from "./engraving";
import { PALM, POSES, SKIN, blendPose, type HandFactory } from "./hand";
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
  | "closing"
  | "courier";

export interface PlateScene {
  root: THREE.Group;
  /** How the scene is turned to the reader: pitch and yaw. */
  view: [number, number];
  /** What is printed behind, on a disc at x, y with a radius. */
  backdrop: { kind: Backdrop; disc: [number, number, number] };
  /** Floor shadow on the plate: x, y, half width, half height. */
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

/** One full turn, eased, between two moments of a loop. */
const spin = (t: number, a: number, b: number): number =>
  smoothstep(t, a, b) * Math.PI * 2;

/** Where the floor shadow of a point falls on the plate. */
function shadeFloor(
  scene: PlateScene,
  at: THREE.Vector3,
  floor: number,
  width: number,
): void {
  const under = vec(at.x, floor, at.z).applyEuler(
    new THREE.Euler(scene.view[0], scene.view[1], 0),
  );
  const lift = Math.max(0, at.y - floor);
  scene.floor = [under.x, under.y, width / (1 + lift * 0.25), 0.15];
}

/**
 * Tumble a cube along the floor like a die: every quarter turn carries it one
 * side further, always resting on an edge or a face.
 */
function tumble(
  cube: Character,
  x: number,
  floor: number,
  quarters: number,
): void {
  const angle = (quarters * Math.PI) / 2;
  const whole = Math.floor(quarters);
  const part = (quarters - whole) * (Math.PI / 2);
  const reach = Math.SQRT1_2 * cube.side;
  const pivot = x + (whole + 0.5) * cube.side;
  cube.object.position.x = pivot - reach * Math.cos(part + Math.PI / 4);
  cube.object.position.y = floor + reach * Math.sin(part + Math.PI / 4);
  cube.object.rotation.set(0, 0, -angle);
}

/** The cube rides on an open palm, and hops as each project reports in. */
const regent: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands();
  const cube = new Character(1.05);
  const orbit = ring(1.6);
  orbit.rotation.set(1.5, 0.2, 0);
  orbit.position.y = 0.15;
  const projects = [0, 1, 2, 3].map(() => box(0.26, 0.26, 0.26));
  root.add(hand.object, cube.object, orbit, ...projects);

  const scene: PlateScene = {
    root,
    view: [0.36, -0.35],
    backdrop: { kind: "rays", disc: [0, 0.1, 1.95] },
    floor: [0, -9, 1, 1],
    still: 2,
    update(time, dt, pointer) {
      const t = time % 4.4;
      const hop = pulse(t, 2.75, 3.1, 3.1, 3.5);
      const catching = pulse(t, 3.42, 3.52, 3.55, 4.1);
      const palm = vec(
        0.12,
        -0.98 - catching * 0.1 + Math.sin(time * 1.3) * 0.03,
        0,
      );
      hand.place(palm, vec(-1, 0, 0.12), vec(0, 1, 0));
      hand.pose({ ...POSES.flat, thumb: -0.28 });
      cube.object.position.set(
        -0.2,
        palm.y + PALM + cube.side / 2 + hop * 0.6,
        0,
      );
      cube.object.rotation.set(
        -hop * 0.25,
        Math.sin(time * 0.7) * 0.14 + spin(t, 2.8, 3.45),
        0,
      );
      cube.update(time, dt, attend(pointer, Math.cos(time), 0.5, hop > 0.1));
      // Each loop one project leaves the orbit and drops onto the cube.
      const caller = Math.floor(time / 4.4) % projects.length;
      projects.forEach((project, i) => {
        const angle = time * 0.5 + (i / projects.length) * Math.PI * 2;
        const home = vec(Math.cos(angle) * 1.6, Math.sin(angle) * 1.6)
          .applyEuler(orbit.rotation)
          .add(orbit.position);
        const call = i === caller ? during(t, 1.2, 2.6) : 0;
        const gone = i === caller ? during(t, 2.3, 2.65) : 0;
        const back = i === caller ? during(t, 3.6, 4.2) : 0;
        project.position.copy(home);
        if (call > 0 && back === 0) {
          project.position.lerp(
            vec(
              -0.2,
              palm.y + PALM + cube.side + 0.2 + Math.sin(call * Math.PI) * 0.7,
            ),
            call,
          );
        }
        project.scale.setScalar(Math.max(0.001, 1 - gone + back));
        project.rotation.set(time * 0.7 + i, time * 0.5, 0);
      });
    },
  };
  return scene;
};

/** The hand draws one page out of the stack; the cube leans over to read it. */
const memory: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.78);
  const sheets = [0, 1, 2, 3, 4, 5].map(() => box(1.7, 0.1, 1.2));
  const drawn = 3;
  root.add(hand.object, cube.object, ...sheets);

  const scene: PlateScene = {
    root,
    view: [0.3, -0.42],
    backdrop: { kind: "strata", disc: [0, 0.15, 1.95] },
    floor: [-0.3, -1.68, 1.35, 0.16],
    still: 2.2,
    update(time, dt, pointer) {
      const t = time % 6.4;
      const come = pulse(t, 0.5, 1.2, 4.8, 5.5);
      const part = pulse(t, 0.1, 0.7, 5.4, 6);
      const grip = pulse(t, 1.2, 1.5, 4.5, 4.8);
      const pull = pulse(t, 1.55, 2.4, 3.6, 4.5);
      const base = vec(-0.5, -1.35);
      sheets.forEach((sheet, i) => {
        // The stack opens around the page, so there is room for the fingers.
        const gap = i > drawn ? 0.84 : i === drawn ? 0.4 : 0;
        sheet.position.set(base.x, base.y + i * 0.17 + gap * part, 0);
        sheet.rotation.y =
          Math.sin(i * 2.1) * 0.08 * (i === drawn ? 1 - part : 1);
        if (i === drawn) sheet.position.x += pull * 0.62;
      });
      const page = sheets[drawn].position;
      hand.hold(
        vec(page.x + 0.76 + (1 - come) * 1.3, page.y, 0.15 + (1 - come) * 0.3),
        vec(0, 1, 0),
        vec(1, 0.12, 0.4),
        0.12,
        (1 - grip) * 0.2,
      );
      const top = sheets[sheets.length - 1].position.y + 0.05;
      const lean = pull * 0.3;
      // Leaning turns the cube about its lower right edge, on the top page.
      const half = cube.side / 2;
      const edge = base.x + 0.28 + half;
      cube.object.position.set(
        edge - half * Math.cos(lean) + half * Math.sin(lean),
        top + half * Math.cos(lean) + half * Math.sin(lean),
        0,
      );
      cube.object.rotation.set(0, 0, -lean);
      cube.update(time, dt, attend(pointer, pull * 1.2 - 0.3, -0.9 * pull));
    },
  };
  return scene;
};

/** A finger works through the window, and the cube jumps at every tap. */
const workbench: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.8);
  const page = box(2.3, 1.6, 0.12, "window");
  const canvas = box(1.4, 1, 0.1, "window");
  const ripples = [ring(0.2, 0.005), ring(0.2, 0.005)];
  root.add(hand.object, cube.object, page, canvas, ...ripples);
  const spots = [vec(0.62, -0.3), vec(0.1, 0.1), vec(0.8, 0.28)];

  const scene: PlateScene = {
    root,
    view: [0.16, 0],
    backdrop: { kind: "blueprint", disc: [0, 0.05, 2.1] },
    floor: [-0.95, -1.5, 0.8, 0.14],
    still: 1.25,
    update(time, dt, pointer) {
      const period = 2.6;
      const t = time % period;
      const turn = Math.floor(time / period);
      const press = pulse(t, 0.85, 1.05, 1.15, 1.5);
      const travel = during(t, 1.7, 2.5);
      page.position.set(-0.15, 0.5, -0.1 - press * 0.05);
      page.rotation.set(
        -0.05 - press * 0.03,
        0.34 + Math.sin(time * 0.8) * 0.03,
        0,
      );
      canvas.position.set(0.85, 1.2 + Math.sin(time * 0.8) * 0.04, -0.8);
      canvas.rotation.copy(page.rotation);

      // The tip lands on the glass itself, whichever way the window sways.
      const onGlass = (spot: THREE.Vector3, off: number): THREE.Vector3 =>
        vec(spot.x, spot.y, 0.06 + off)
          .applyEuler(page.rotation)
          .add(page.position);
      const here = spots[turn % spots.length];
      const next = spots[(turn + 1) % spots.length];
      const spot = here.clone().lerp(next, travel);
      hand.place(vec(0, 0), vec(-0.42, 0.72, -0.55), vec(-0.2, -0.5, -0.82));
      hand.pose(POSES.point);
      hand.touch("index", onGlass(spot, SKIN + (1 - press) * 0.3));
      ripples.forEach((ripple, i) => {
        const age = progress(t, 1.05 + i * 0.2, 1);
        ripple.position.copy(onGlass(here, 0.015));
        ripple.rotation.copy(page.rotation);
        ripple.scale.setScalar(0.3 + age * 2.4);
        ripple.visible = age > 0 && age < 0.97;
      });

      const jump = pulse(t, 1.08, 1.3, 1.3, 1.6);
      cube.object.position.set(-0.98, -1.08 + jump * 0.22, 0.85);
      cube.object.rotation.set(
        -0.12 - jump * 0.2,
        0.55 + (turn % 2 ? spin(t, 1.08, 1.6) : 0),
        0,
      );
      cube.update(time, dt, attend(pointer, 0.8, 0.8, jump > 0.2));
    },
  };
  return scene;
};

/** The cube tumbles in, meets the raised palm, and waits to be let past. */
const governance: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands();
  const cube = new Character(0.95);
  const floor = -1.02;
  const lane = path([vec(-3.4, floor), vec(0, floor), vec(3.4, floor)]);
  root.add(hand.object, cube.object, lane);

  const scene: PlateScene = {
    root,
    view: [0.26, 0.4],
    backdrop: { kind: "shaft", disc: [0, 0.1, 1.9] },
    floor: [0, -1.1, 1, 0.15],
    still: 2.2,
    update(time, dt, pointer) {
      const t = time % 6.8;
      const stop = -0.42;
      const allow = pulse(t, 3.3, 4.1, 5.9, 6.7);
      const arrive = 4 * during(t, -0.4, 1.5);
      const leave = 4 * during(t, 4, 5.9);
      const quarters = arrive + leave;
      tumble(cube, stop - 4 * cube.side, floor, quarters);
      // While it waits it tips up against the palm, twice.
      const push =
        t < 3.4
          ? pulse(t, 1.9, 2.1, 2.1, 2.4) + pulse(t, 2.6, 2.8, 2.8, 3.1)
          : 0;
      if (push > 0) tumble(cube, stop - 4 * cube.side, floor, 4 + push * 0.07);
      const side = stop + cube.side / 2;
      hand.place(
        vec(
          side + PALM + 0.03 + push * 0.12 + allow * 0.3,
          -0.4 - allow * 0.1,
          -allow * 1.3,
        ),
        vec(allow * 0.35, 1, 0),
        vec(-1, 0, allow * 1.3),
      );
      hand.pose(POSES.flat);
      cube.update(
        time,
        dt,
        attend(pointer, 1, 0.5 - allow * 0.6, allow > 0.3 && leave < 0.1),
      );
      shadeFloor(scene, cube.object.position, floor, 0.95);
    },
  };
  return scene;
};

/** A push turns the carousel of engines; the cube only turns to watch. */
const models: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1);
  const radius = 1.35;
  const shapes = engines(0.5);
  const track = ring(radius);
  track.rotation.x = Math.PI / 2;
  track.position.y = -0.5;
  root.add(hand.object, cube.object, track, ...shapes);

  const scene: PlateScene = {
    root,
    view: [0.42, 0.12],
    backdrop: { kind: "rings", disc: [0, 0.05, 2] },
    floor: [0, -9, 1, 1],
    still: 1.3,
    update(time, dt, pointer) {
      const period = 3;
      const t = time % period;
      const turned = during(t, 1, 2.1);
      const step = Math.floor(time / period) + turned;
      const place = (slot: number): THREE.Vector3 => {
        const angle = Math.PI / 2 + (slot / shapes.length) * Math.PI * 2;
        return vec(
          Math.cos(angle) * radius,
          track.position.y + 0.12,
          Math.sin(angle) * radius,
        );
      };
      shapes.forEach((shape, i) => {
        shape.position.copy(place(i + step));
        shape.rotation.set(0.35, time * 0.5 + i, 0.15);
      });
      // The finger pushes the front shape off from outside the ring, where no
      // other shape comes by, then lets the ring run on.
      const contact = place(Math.min(turned, 0.4));
      const outward = vec(contact.x, 0, contact.z).normalize();
      const away = 1 - pulse(t, 0.4, 1, 1.45, 2.1);
      contact.addScaledVector(outward, 0.36 + SKIN + away * 0.3);
      hand.place(vec(0, 0), vec(-0.8, 0.2, -0.5), vec(-0.2, -0.85, -0.2));
      hand.pose(POSES.point);
      hand.touch("index", contact.add(vec(away * 0.25, -away * 0.1)));
      cube.object.position.set(0, 0.55 + Math.sin(time * 1.3) * 0.05, 0);
      cube.object.rotation.set(
        0.12,
        0.35 - pulse(t, 1, 2, 2.3, 3) * 0.95,
        Math.sin(time * 0.9) * 0.08,
      );
      cube.update(time, dt, attend(pointer, 0.4 - turned, -0.8));
    },
  };
  return scene;
};

/** The world spins on a fingertip while the cube keeps its balance on top. */
const everywhere: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.62);
  const radius = 0.82;
  const globe = solid(new THREE.SphereGeometry(radius, 48, 32), "globe");
  const orbit = ring(1.5);
  orbit.rotation.set(1.35, -0.3, 0);
  const homes = [0, 1, 2].map(() => box(0.22, 0.22, 0.22));
  root.add(hand.object, cube.object, globe, orbit, ...homes);

  return {
    root,
    view: [0.06, 0],
    backdrop: { kind: "night", disc: [0, 0, 2] },
    floor: [0, -9, 1, 1],
    still: 2,
    update(time, dt, pointer) {
      const sway = Math.sin(time * 1.1) * 0.1;
      globe.position.set(sway, 0.08, 0);
      globe.rotation.set(0.25, time * 0.9, 0);
      orbit.position.copy(globe.position);
      hand.place(vec(0, 0), vec(sway * 0.6, 1, 0), vec(0.25, 0, -1));
      hand.pose(POSES.point);
      hand.touch("index", globe.position.clone().add(vec(0, -radius - 0.12)));
      // Runs from side to side over the top, leaning with the curve.
      const lean = Math.sin(time * 1.1 + 2.4) * 0.38;
      const out = radius + cube.side / 2 + 0.01;
      cube.object.position
        .set(Math.sin(lean) * out, Math.cos(lean) * out, 0)
        .add(globe.position);
      cube.object.rotation.set(
        0,
        Math.cos(time * 1.1 + 2.4) * 0.75,
        -lean,
        "ZYX",
      );
      cube.update(time, dt, attend(pointer, Math.cos(time * 1.1 + 2.4), -0.5));
      homes.forEach((home, i) => {
        const angle = -time * 0.45 + (i / homes.length) * Math.PI * 2;
        home.position
          .set(Math.cos(angle) * 1.5, Math.sin(angle) * 1.5, 0)
          .applyEuler(orbit.rotation)
          .add(globe.position);
        home.rotation.set(time * 0.6, time * 0.4 + i, 0);
      });
    },
  };
};

/** Creation of Adam: a touch swaps the engine below; the cube stays itself. */
const mind: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(1.4);
  const shapes = engines(0.62);
  const sparks = [ring(0.16, 0.005), ring(0.16, 0.005)];
  const home = vec(-1, 0.42);
  root.add(hand.object, cube.object, ...shapes, ...sparks);

  return {
    root,
    view: [0.2, -0.5],
    backdrop: { kind: "clouds", disc: [0, 0.1, 2.3] },
    floor: [-0.9, -1.72, 1, 0.12],
    still: 1.75,
    update(time, dt, pointer) {
      const period = 4.6;
      const t = time % period;
      const touch = pulse(t, 0.6, 1.6, 1.85, 2.7);
      const turn = Math.floor(time / period);
      const swap = progress(t, 2.1, 1);
      const nudge = pulse(t, 1.58, 1.8, 2.1, 3);
      const calm = 1 - pulse(t, 0.9, 1.5, 3.2, 4);
      cube.object.position.set(
        home.x - nudge * 0.07,
        home.y + calm * Math.sin(time * 1.2) * 0.05,
        0,
      );
      cube.object.rotation.set(
        calm * 0.12 * Math.sin(time * 0.9),
        spin(t, 2.15, 3.3),
        calm * 0.12 * Math.sin(time * 0.7) + nudge * 0.05,
      );
      const side = vec(
        home.x + cube.side / 2 - nudge * 0.07,
        home.y + 0.05,
        0.1,
      );
      hand.place(vec(0, 0), vec(-1, 0.08, -0.12), vec(0, -0.85, 0.5));
      hand.pose(blendPose(POSES.cradle, POSES.point, 0.35 + touch * 0.35));
      hand.touch("index", side.clone().add(vec(SKIN + (1 - touch) * 0.62, 0)));
      sparks.forEach((spark, i) => {
        const age = progress(t, 1.6 + i * 0.16, 0.8);
        spark.position.copy(side).add(vec(0.02, 0));
        spark.rotation.y = Math.PI / 2;
        spark.scale.setScalar(0.3 + age * 2.6);
        spark.visible = age > 0 && age < 0.96;
      });
      shapes.forEach((shape, i) => {
        const slot = (i - turn + shapes.length * 1000) % shapes.length;
        const x = slot === 0 ? -swap * 2 : slot === 1 ? 2 - swap * 2 : 9;
        const near = Math.max(0, 1 - Math.abs(x) / 1.6);
        shape.visible = near > 0.12;
        shape.position.set(home.x + x, -1.02, 0);
        shape.scale.setScalar(Math.max(0.01, near));
        shape.rotation.set(0.3, time * 0.7, x);
      });
      cube.update(time, dt, attend(pointer, 1, -0.05, touch > 0.9));
    },
  };
};

/** The gate only lifts while a finger holds the key down. */
const authority: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.8);
  const floor = -1.15;
  const posts = [-0.72, 0.72].map((z) => {
    const post = box(0.28, 1.9, 0.28);
    post.position.set(-0.6, floor + 0.95, z);
    return post;
  });
  const lintel = box(0.36, 0.28, 1.9);
  lintel.position.set(-0.6, floor + 2.04, 0);
  const door = box(0.1, 1.85, 1.16);
  const key = solid(new THREE.CylinderGeometry(0.36, 0.36, 0.26, 40));
  const base = box(1, 0.24, 1);
  base.position.set(2.3, floor + 0.12, 0.1);
  const lane = path([vec(-4.5, floor), vec(-1.5, floor), vec(1.5, floor)]);
  root.add(hand.object, cube.object, ...posts, lintel, door, key, base, lane);

  const scene: PlateScene = {
    root,
    view: [0.26, -0.42],
    backdrop: { kind: "arches", disc: [-0.2, 0.1, 2.1] },
    floor: [0, -1.2, 1, 0.13],
    still: 2.1,
    update(time, dt, pointer) {
      const period = 5.6;
      const t = time % period;
      const press = pulse(t, 0.8, 1.15, 4, 4.4);
      const open = pulse(t, 1.1, 1.9, 4.1, 4.8);
      // Out through the gate on one turn, home again on the next.
      const returning = Math.floor(time / period) % 2 === 1;
      const crossed = during(t, 1.8, 3.9);
      tumble(cube, -2.2, floor, 4 * (returning ? 1 - crossed : crossed));
      door.position.set(-0.6, floor + 0.93 + open * 1.45, 0);
      const top = floor + 0.24 + 0.2 - press * 0.13;
      key.position.set(base.position.x, top - 0.13, base.position.z);
      hand.place(vec(0, 0), vec(-0.4, -0.88, -0.22), vec(-0.75, 0.15, 0.55));
      hand.pose(POSES.point);
      hand.touch(
        "index",
        vec(base.position.x, top + SKIN + (1 - press) * 0.3, base.position.z),
      );
      const ahead = returning ? -1 : 1;
      cube.update(
        time,
        dt,
        attend(pointer, ahead, 0.3, press > 0.6 && crossed < 0.05),
      );
      shadeFloor(scene, cube.object.position, floor, 0.85);
    },
  };
  return scene;
};

/** Cupped hands: the cube rests in them, floats up to turn, and settles back. */
const vessel: Builder = (hands) => {
  const root = new THREE.Group();
  const left = hands();
  const right = hands(true);
  const cube = new Character(1.25);
  const circles = [ring(2.1), ring(2.35)];
  for (const circle of circles) {
    circle.rotation.x = Math.PI / 2;
    circle.position.y = -0.5;
  }
  const CUPPED = {
    index: 0.16,
    middle: 0.18,
    ring: 0.2,
    pinky: 0.22,
    thumb: -0.3,
  };
  const REST = 0.36;
  const strays = [0, 1].map(() =>
    solid(new THREE.OctahedronGeometry(0.24).toNonIndexed()),
  );
  root.add(left.object, right.object, cube.object, ...circles, ...strays);

  return {
    root,
    view: [0.34, 0],
    backdrop: { kind: "halo", disc: [0, 0.1, 2.1] },
    floor: [0, -9, 1, 1],
    still: 1.4,
    update(time, dt, pointer) {
      const t = time % 7.5;
      const free = pulse(t, 2, 2.9, 5.4, 6.3);
      const breath = Math.sin(time * 1.4) * 0.02;
      cube.object.position.set(0, REST + breath + free * 0.55, 0.42);
      cube.object.rotation.set(
        free * 0.3 * Math.sin(time * 1.1),
        spin(t, 2.9, 5.3),
        free * 0.22 * Math.sin(time * 0.9),
      );
      [left, right].forEach((hand, i) => {
        const side = i === 0 ? -1 : 1;
        hand.place(
          vec(side, -0.85 + breath, 0.1),
          vec(-side * 0.16, 0.62, -0.6),
          vec(-side * 0.5, 0.62, 0.62),
        );
        hand.pose(blendPose(CUPPED, POSES.flat, free * 0.8));
      });
      strays.forEach((stray, i) => {
        const side = i === 0 ? -1 : 1;
        const s = (time + i * 1.7) % 3.4;
        const far = s < 1.5 ? 1 - (s / 1.5) ** 2 : progress(s, 1.5, 1.9);
        stray.position.set(side * (2.6 + far * 1.6), -0.28 + far * 0.8, 0);
        stray.rotation.set(time * 1.4, time, 0);
      });
      cube.update(
        time,
        dt,
        attend(pointer, Math.sin(time * 0.92), 0.2, free > 0.8),
      );
    },
  };
};

/** Picked up by its sides, carried over, set down; then it takes a turn. */
const continuity: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands(true);
  const cube = new Character(0.8);
  const stops = [-2.1, 0, 2.1];
  const height = 0.4;
  const plinths = stops.map((x) => {
    const plinth = box(1.3, height, 1.2);
    plinth.position.set(x, -1.15, 0);
    return plinth;
  });
  const deck = -1.15 + height / 2;
  const arcs = [0, 1].map((i) =>
    path([
      vec(stops[i], deck + 0.4),
      vec((stops[i] + stops[i + 1]) / 2, deck + 1.25),
      vec(stops[i + 1], deck + 0.4),
    ]),
  );
  root.add(hand.object, cube.object, ...plinths, ...arcs);

  return {
    root,
    view: [0.3, -0.22],
    backdrop: { kind: "dunes", disc: [0, 0.1, 2] },
    floor: [0, -9, 1, 1],
    still: 1.6,
    update(time, dt, pointer) {
      const period = 4.6;
      const t = time % period;
      const route = [0, 1, 2, 1];
      const leg = Math.floor(time / period) % route.length;
      const from = stops[route[leg]];
      const to = stops[route[(leg + 1) % route.length]];
      const travel = during(t, 1.1, 2.4);
      const grip = pulse(t, 0.6, 0.95, 2.45, 2.75);
      const over = pulse(t, 0, 0.65, 2.7, 3.3);
      const x = lerp(from, to, travel);
      const lift = Math.sin(travel * Math.PI) * 0.85;
      // It swings behind the hand on the way.
      const swing = Math.sin(travel * Math.PI * 2) * 0.2 * Math.sign(to - from);
      cube.object.position.set(x, deck + cube.side / 2 + lift, 0);
      cube.object.rotation.set(0, spin(t, 3.3, 4.2), swing);
      hand.hold(
        cube.object.position
          .clone()
          .add(vec(-Math.sin(swing) * 0.34, 0.34 + (1 - over) * 0.95)),
        vec(-Math.cos(swing), -Math.sin(swing), 0),
        vec(0.3 - swing, 1, -0.35),
        cube.side + 0.3,
        1 - grip,
      );
      cube.update(
        time,
        dt,
        attend(pointer, Math.sign(to - from) * 0.9, 0.2, lift > 0.4),
      );
    },
  };
};

/** A pat on the head to finish; the cube leans into it. */
const closing: Builder = (hands) => {
  const root = new THREE.Group();
  const hand = hands();
  const cube = new Character(1.55);
  const floor = -1.35;
  root.add(hand.object, cube.object);

  return {
    root,
    view: [0.3, -0.45],
    backdrop: { kind: "sunrise", disc: [0.1, 0.1, 1.85] },
    floor: [0, -1.42, 1.7, 0.16],
    still: 1.2,
    update(time, dt, pointer) {
      const t = time % 5.4;
      const near = pulse(t, 0.4, 1.1, 3.6, 4.5);
      const pat = near * (0.5 - 0.5 * Math.cos(Math.max(0, t - 1.1) * 7.5));
      const squash = 1 - pat * 0.07;
      const lean = near * 0.07 * Math.sin(time * 2.2);
      cube.object.scale.set(1 + pat * 0.03, squash, 1 + pat * 0.03);
      cube.object.position.set(-0.1, floor + (cube.side / 2) * squash, 0);
      cube.object.rotation.set(
        0,
        near * 0.18 + Math.sin(time * 0.6) * 0.12,
        lean,
      );
      // The hand rides on the top face, tilting with it.
      const up = vec(-Math.sin(lean), Math.cos(lean));
      const along = vec(Math.cos(lean), Math.sin(lean));
      const above = PALM + near * (1 - pat) * 0.2 + (1 - near) * 0.75;
      hand.place(
        cube.object.position
          .clone()
          .addScaledVector(up, (cube.side / 2) * squash + above)
          .addScaledVector(along, 0.6 + (1 - near) * 0.8)
          .add(vec(0, 0, 0.1)),
        along.clone().negate(),
        up.negate(),
      );
      hand.pose(POSES.flat);
      cube.update(time, dt, attend(pointer, 0.4, 0.9));
    },
  };
};

/**
 * The way from the computer to the phone and back: the cube jumps out from one
 * side, lands on the palm, and is tossed on to the other.
 */
const courier: Builder = (hands) => {
  const HALF = 3.6;
  const FAR = 2.35;
  const root = new THREE.Group();
  const hand = hands();
  const cube = new Character(0.8);
  const landing = vec(-0.12, 0);
  const arc = (from: number): THREE.Vector3[] =>
    [0, 0.25, 0.5, 0.75, 1].map((u) =>
      vec(lerp(from, landing.x, u), Math.sin(u * Math.PI) * 0.75 + 0.1, 0),
    );
  root.add(hand.object, cube.object, path(arc(-FAR)), path(arc(FAR)));

  return {
    root,
    view: [0.24, -0.2],
    backdrop: { kind: "rings", disc: [0, 0.1, 2.1] },
    floor: [0, -9, 1, 1],
    still: 1.4,
    update(time, dt, pointer) {
      const t = time % HALF;
      const way = Math.floor(time / HALF) % 2 === 0 ? 1 : -1;
      const come = during(t, 0, 1);
      const go = during(t, 2, 3);
      const caught = pulse(t, 0.94, 1.06, 1.1, 1.6);
      const windUp = pulse(t, 1.6, 1.9, 1.92, 2.06);
      const palm = vec(
        0.12,
        -0.95 - (caught + windUp) * 0.12 + Math.sin(time * 1.3) * 0.02,
      );
      hand.place(palm, vec(-1, 0, 0.12), vec(0, 1, 0));
      hand.pose({ ...POSES.flat, thumb: -0.28 });

      const rest = palm.y + PALM + cube.side / 2;
      const flight = t < 1.5 ? 1 - come : go;
      const side = t < 1.5 ? -way : way;
      const lift = Math.sin(flight * Math.PI) * 0.95 + flight * 0.35;
      cube.object.position.set(
        lerp(landing.x, side * FAR, flight),
        rest + lift,
        0,
      );
      cube.object.rotation.set(
        0,
        Math.sin(time * 0.9) * 0.12 + side * flight * 0.5,
        -side * Math.sin(Math.min(1, flight * 1.4) * Math.PI) * 0.35,
      );
      cube.update(
        time,
        dt,
        attend(pointer, t < 1.5 ? 0 : way, 0.2, caught > 0.3),
      );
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
  courier,
};
