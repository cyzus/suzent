import { useEffect, useRef, type ReactNode } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import {
  CubeExpression,
  approach,
  progress,
  type Pointer,
} from "./cube-expression";
import { orbitFragmentShader, orbitVertexShader } from "./cube-shaders";
import { createEngraveMaterial } from "./engraving";
import { CUBE, applyExpression, createCubeMaterial } from "./plate-kit";
import styles from "./Hero.module.css";

const FOV = 28;
/** World units visible top to bottom at the cube, before any shrinking. */
const VIEW_HEIGHT = 5.1;
/** Below this width the art sits above the text instead of beside it. */
const STACKED_WIDTH = 760;
/** About 30 fps: enough for the slow drift, and half the GPU work. */
const FRAME_MS = 30;
/** The eyes light up once the block has been typed out. */
const WAKE_AT = 1.75;
/** By now everything has arrived and the eyes have settled. */
const ENTRANCE_SECONDS = 4.5;

/** The logo cube as an engraving: small type cut out of a black block. */
export function AsciiCube(): ReactNode {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true });
    } catch {
      return;
    }
    renderer.setClearColor(0x000000, 0);
    renderer.domElement.setAttribute("aria-hidden", "true");
    host.appendChild(renderer.domElement);

    const reduceMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 100);
    camera.position.z =
      VIEW_HEIGHT / 2 / Math.tan(THREE.MathUtils.degToRad(FOV / 2));

    const cubeMaterial = createCubeMaterial();
    const cube = new THREE.Mesh(
      new RoundedBoxGeometry(CUBE, CUBE, CUBE, 6, 0.1),
      cubeMaterial,
    );
    cube.rotation.order = "YXZ";
    scene.add(cube);

    const orbitMaterial = new THREE.ShaderMaterial({
      uniforms: { uDraw: { value: 0 }, uDashes: { value: 150 } },
      vertexShader: orbitVertexShader,
      fragmentShader: orbitFragmentShader,
      transparent: true,
      depthWrite: false,
      blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
    });
    const orbit = new THREE.Mesh(
      new THREE.TorusGeometry(2.15, 0.009, 6, 320),
      orbitMaterial,
    );
    const orbitTilt = new THREE.Group();
    orbitTilt.rotation.set(1.32, 0.3, 0);
    orbitTilt.add(orbit);
    scene.add(orbitTilt);

    const target = new THREE.WebGLRenderTarget(1, 1, { samples: 8 });
    const engraveMaterial = createEngraveMaterial(target.texture);
    const engrave = engraveMaterial.uniforms;
    const screen = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      engraveMaterial,
    );
    screen.frustumCulled = false;

    /** Cube centre and scale in CSS pixels, shared with pointer tracking. */
    const layout = { x: 0, y: 0, unit: 1 };

    function resize(): void {
      const width = Math.max(1, host!.clientWidth);
      const height = Math.max(1, host!.clientHeight);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const stacked = window.innerWidth <= STACKED_WIDTH;

      renderer.setPixelRatio(dpr);
      renderer.setSize(width, height, false);
      const buffer = renderer.getDrawingBufferSize(new THREE.Vector2());
      target.setSize(buffer.x, buffer.y);

      const room = stacked ? width : width * 0.52;
      layout.unit = Math.min(height / VIEW_HEIGHT, room / 4.5);
      layout.x = stacked ? width / 2 : width * 0.7;
      layout.y = height * 0.49;

      camera.aspect = width / height;
      camera.zoom = (layout.unit * VIEW_HEIGHT) / height;
      camera.setViewOffset(
        width,
        height,
        width / 2 - layout.x,
        height / 2 - layout.y,
        width,
        height,
      );

      engrave.uResolution.value.copy(buffer);
      engrave.uCell.value.set(
        Math.round((stacked ? 4 : 5) * dpr),
        Math.round((stacked ? 6 : 7.5) * dpr),
      );
      engrave.uDot.value = Math.round((stacked ? 1.5 : 2) * dpr);
      engrave.uCenter.value.set(layout.x * dpr, (height - layout.y) * dpr);
      engrave.uUnit.value = layout.unit * dpr;
    }

    function syncInk(): void {
      engrave.uInk.value.setStyle(
        getComputedStyle(host!).color,
        THREE.LinearSRGBColorSpace,
      );
    }

    const pointer: Pointer = { x: 0, y: 0, active: false, overCube: false };
    function onPointerMove(event: PointerEvent): void {
      if (event.pointerType !== "mouse") return;
      const rect = host!.getBoundingClientRect();
      const dx = (event.clientX - rect.left - layout.x) / layout.unit;
      const dy = (layout.y - (event.clientY - rect.top)) / layout.unit;
      const x = dx / 2.5;
      const y = dy / 2;
      // Limited to a circle, so a corner turns the cube no further than a side.
      const reach = Math.max(1, Math.hypot(x, y));
      pointer.x = x / reach;
      pointer.y = y / reach;
      pointer.overCube = Math.hypot(dx, dy) < 1.25;
      pointer.active = true;
    }
    function onPointerLeave(): void {
      pointer.active = false;
      pointer.overCube = false;
    }

    const expression = new CubeExpression(WAKE_AT);
    const turn = { x: 0.42, y: -0.55 };

    function render(time: number, dt: number): void {
      expression.update(time, dt, pointer);
      applyExpression(cubeMaterial, expression, time);

      const lookX = pointer.active ? pointer.x : 0;
      const lookY = pointer.active ? pointer.y : 0;
      turn.y = approach(
        turn.y,
        -0.55 + Math.sin(time * 0.4) * 0.1 + lookX * 0.16,
        3,
        dt,
      );
      turn.x = approach(
        turn.x,
        0.42 + Math.cos(time * 0.3) * 0.05 - lookY * 0.1,
        3,
        dt,
      );

      // Entrance: the moon rises, the block is typed out as it swings round to
      // face the reader, the orbit is drawn, and last the eyes open.
      const settle = 1 - progress(time, 0.3, 1.9);
      cube.rotation.set(turn.x, turn.y - settle * 0.9, 0.03 - settle * 0.12);
      cube.position.y = Math.sin(time * 0.9) * 0.05;
      engrave.uMoon.value = progress(time, 0, 1.6);
      engrave.uScan.value = THREE.MathUtils.smootherstep(time, 0.25, 1.75);
      orbitMaterial.uniforms.uDraw.value = progress(time, 1.1, 1.4);
      orbit.rotation.z = time * 0.05;

      engrave.uTime.value = time;
      renderer.setRenderTarget(target);
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
      renderer.render(screen, camera);
    }

    let animation = 0;
    let last = 0;
    let elapsed = reduceMotion ? ENTRANCE_SECONDS : 0;

    function loop(now: number): void {
      animation = requestAnimationFrame(loop);
      if (now - last < FRAME_MS) return;
      const dt = last ? Math.min((now - last) / 1000, 0.05) : 0;
      last = now;
      elapsed += dt;
      render(elapsed, dt);
    }
    function stop(): void {
      cancelAnimationFrame(animation);
      last = 0;
    }

    resize();
    syncInk();
    render(elapsed, 0);

    const resizeObserver = new ResizeObserver(() => {
      resize();
      render(elapsed, 0);
    });
    resizeObserver.observe(host);

    const themeObserver = new MutationObserver(() => {
      syncInk();
      render(elapsed, 0);
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme"],
    });

    const visibility = new IntersectionObserver(([entry]) => {
      stop();
      if (entry.isIntersecting) animation = requestAnimationFrame(loop);
    });
    if (!reduceMotion) {
      visibility.observe(host);
      window.addEventListener("pointermove", onPointerMove);
      document.documentElement.addEventListener("pointerleave", onPointerLeave);
    }

    return () => {
      stop();
      resizeObserver.disconnect();
      themeObserver.disconnect();
      visibility.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      document.documentElement.removeEventListener(
        "pointerleave",
        onPointerLeave,
      );
      for (const mesh of [cube, orbit, screen]) {
        mesh.geometry.dispose();
        (mesh.material as THREE.Material).dispose();
      }
      engrave.tGlyphs.value.dispose();
      target.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div className={styles.art} ref={hostRef} />;
}
