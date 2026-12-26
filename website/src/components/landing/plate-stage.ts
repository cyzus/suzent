import * as THREE from "three";
import { approach, type Pointer, withinCircle } from "./cube-expression";
import { BACKDROPS, createEngraveMaterial } from "./engraving";
import { loadHands, type HandFactory } from "./hand";
import { PLATE_SCENES, type PlateName, type PlateScene } from "./plate-scenes";

const FOV = 26;
/** World units visible top to bottom. */
const VIEW_HEIGHT = 4;
/** About 30 fps, like the hero. */
const FRAME_MS = 30;
const ENTRANCE_SECONDS = 1.6;
/** Width of one character in CSS pixels. */
const CELL_WIDTH = 3.3;

interface Plate {
  canvas: HTMLCanvasElement;
  context: CanvasRenderingContext2D;
  name: PlateName;
  scene?: PlateScene;
  /** Seconds since the plate first came into view. */
  age: number;
  visible: boolean;
  /** Size of the drawing in its own pixels. */
  width: number;
  height: number;
  lean: { x: number; y: number };
}

/**
 * Draws every engraved plate on the page with one WebGL context, then copies
 * each result to that plate's own 2D canvas. Only plates on screen are drawn.
 */
class PlateStage {
  private readonly plates = new Set<Plate>();
  private readonly byCanvas = new Map<Element, Plate>();
  private readonly renderer = new THREE.WebGLRenderer({ alpha: true });
  private readonly target = new THREE.WebGLRenderTarget(1, 1, { samples: 8 });
  private readonly material = createEngraveMaterial(this.target.texture);
  private readonly screen = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    this.material,
  );
  private readonly world = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 100);
  private readonly reduceMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  private hands?: HandFactory;
  private mouse?: { x: number; y: number };
  private animation = 0;
  private last = 0;

  private readonly visibility = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      const plate = this.byCanvas.get(entry.target);
      if (plate) plate.visible = entry.isIntersecting;
    }
    this.wake();
  });
  private readonly sizes = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const plate = this.byCanvas.get(entry.target);
      if (plate) this.measure(plate);
    }
    this.redraw();
  });
  private readonly theme = new MutationObserver(() => this.redraw());

  constructor() {
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.autoClear = false;
    this.camera.position.z =
      VIEW_HEIGHT / 2 / Math.tan(THREE.MathUtils.degToRad(FOV / 2));
    this.screen.frustumCulled = false;
    this.theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme"],
    });
    if (!this.reduceMotion) {
      window.addEventListener("pointermove", this.onPointer, { passive: true });
      window.addEventListener("pointerdown", this.onPointer, { passive: true });
      window.addEventListener("pointerup", this.onLift);
      window.addEventListener("pointercancel", this.onLift);
      document.documentElement.addEventListener("pointerleave", this.onLeave);
    }
    loadHands().then(
      (hands) => {
        this.hands = hands;
        this.redraw();
        this.wake();
      },
      () => {
        // Without the model the plates stay blank; the text stands alone.
      },
    );
  }

  add(canvas: HTMLCanvasElement, name: PlateName): () => void {
    const context = canvas.getContext("2d");
    if (!context) return () => {};
    const plate: Plate = {
      canvas,
      context,
      name,
      age: 0,
      visible: false,
      width: 0,
      height: 0,
      lean: { x: 0, y: 0 },
    };
    this.plates.add(plate);
    this.byCanvas.set(canvas, plate);
    this.visibility.observe(canvas);
    this.measure(plate);
    this.sizes.observe(canvas);
    return () => {
      this.plates.delete(plate);
      this.byCanvas.delete(canvas);
      this.visibility.unobserve(canvas);
      this.sizes.unobserve(canvas);
    };
  }

  private readonly onPointer = (event: PointerEvent): void => {
    this.mouse = { x: event.clientX, y: event.clientY };
  };

  private readonly onLeave = (): void => {
    this.mouse = undefined;
  };

  /** A finger leaves no pointer behind; a mouse does. */
  private readonly onLift = (event: PointerEvent): void => {
    if (event.pointerType !== "mouse") this.mouse = undefined;
  };

  private wake(): void {
    cancelAnimationFrame(this.animation);
    this.last = 0;
    if (!this.hands) return;
    if (this.reduceMotion) {
      this.redraw();
    } else if ([...this.plates].some((plate) => plate.visible)) {
      this.animation = requestAnimationFrame(this.loop);
    }
  }

  private readonly loop = (now: number): void => {
    this.animation = requestAnimationFrame(this.loop);
    if (now - this.last < FRAME_MS) return;
    const dt = this.last ? Math.min((now - this.last) / 1000, 0.05) : 0;
    this.last = now;
    for (const plate of this.plates) {
      if (!plate.visible) continue;
      plate.age += dt;
      this.draw(plate, dt);
    }
  };

  private redraw(): void {
    for (const plate of this.plates) {
      if (plate.visible) this.draw(plate, 0);
    }
  }

  /** The pointer relative to a plate, or inactive when it is elsewhere. */
  private pointerFor(rect: DOMRect): Pointer {
    if (!this.mouse) return { x: 0, y: 0, active: false, overCube: false };
    const x = ((this.mouse.x - rect.left) / rect.width) * 2 - 1;
    const y = 1 - ((this.mouse.y - rect.top) / rect.height) * 2;
    const active = Math.abs(x) <= 1 && Math.abs(y) <= 1;
    return { ...withinCircle(x, y), active, overCube: false };
  }

  private draw(plate: Plate, dt: number): void {
    if (!this.hands) return;
    const { canvas } = plate;
    const rect = canvas.getBoundingClientRect();
    const { width, height } = plate;
    // Backing pixels per CSS pixel.
    const density = width / rect.width;
    if (!width || !height) return;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    this.fit(width, height);

    plate.scene ??= PLATE_SCENES[plate.name](this.hands);
    const { scene } = plate;
    const pointer = this.pointerFor(rect);
    // The view leans towards the reader's pointer, like a held object.
    plate.lean.x = approach(
      plate.lean.x,
      pointer.active ? pointer.x : 0,
      5,
      dt,
    );
    plate.lean.y = approach(
      plate.lean.y,
      pointer.active ? pointer.y : 0,
      5,
      dt,
    );
    scene.root.rotation.set(
      scene.view[0] - plate.lean.y * 0.12,
      scene.view[1] + plate.lean.x * 0.22,
      0,
    );
    const time = this.reduceMotion ? scene.still : plate.age;
    if (this.reduceMotion) {
      // Eyes ease towards their pose, so let them arrive before the still.
      for (let t = 0; t < scene.still; t += 0.05)
        scene.update(t, 0.05, pointer);
    }
    scene.update(time, dt, pointer);

    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();

    const engrave = this.material.uniforms;
    const arrival = this.reduceMotion
      ? 1
      : Math.min(1, plate.age / ENTRANCE_SECONDS);
    engrave.uResolution.value.set(this.target.width, this.target.height);
    engrave.uCell.value.set(
      Math.round(CELL_WIDTH * density),
      Math.round(CELL_WIDTH * 1.5 * density),
    );
    engrave.uDot.value = Math.round(density);
    engrave.uCenter.value.set(width / 2, height / 2);
    engrave.uUnit.value = height / VIEW_HEIGHT;
    engrave.uTime.value = time;
    engrave.uBackdrop.value = BACKDROPS.indexOf(scene.backdrop.kind);
    engrave.uMoonDisc.value.fromArray(scene.backdrop.disc);
    engrave.uFloor.value.fromArray(scene.floor);
    engrave.uMoon.value = 1 - (1 - arrival) ** 3;
    engrave.uScan.value = THREE.MathUtils.smootherstep(arrival, 0, 1);
    engrave.uInk.value.setStyle(
      getComputedStyle(canvas).color,
      THREE.LinearSRGBColorSpace,
    );

    this.world.add(scene.root);
    this.target.viewport.set(0, 0, width, height);
    this.renderer.setRenderTarget(this.target);
    this.renderer.clear();
    this.renderer.render(this.world, this.camera);
    this.renderer.setRenderTarget(null);
    this.renderer.setViewport(0, 0, width, height);
    this.renderer.clear();
    this.renderer.render(this.screen, this.camera);
    this.world.remove(scene.root);

    const source = this.renderer.domElement;
    plate.context.clearRect(0, 0, width, height);
    plate.context.drawImage(
      source,
      0,
      source.height - height,
      width,
      height,
      0,
      0,
      width,
      height,
    );
  }

  /**
   * Match the screen's own pixels, so the dots never get resampled into a
   * blur. Ordinary screens get twice that, to keep the type legible.
   */
  private measure(plate: Plate): void {
    const dpr = window.devicePixelRatio || 1;
    const density = dpr < 2 ? dpr * 2 : dpr;
    const { width, height } = plate.canvas.getBoundingClientRect();
    plate.width = Math.round(width * density);
    plate.height = Math.round(height * density);
  }

  /** Grow, never shrink, so plates of different sizes share the buffers. */
  private fit(width: number, height: number): void {
    const w = Math.max(width, this.target.width);
    const h = Math.max(height, this.target.height);
    if (w === this.target.width && h === this.target.height) return;
    this.target.setSize(w, h);
    this.renderer.setSize(w, h, false);
  }
}

let stage: PlateStage | null | undefined;

/** Show a scene on a canvas. Returns a function that takes it down again. */
export function mountPlate(
  canvas: HTMLCanvasElement,
  name: PlateName,
): () => void {
  if (stage === undefined) {
    try {
      stage = new PlateStage();
    } catch {
      stage = null;
    }
  }
  return stage ? stage.add(canvas, name) : () => {};
}
