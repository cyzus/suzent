import { useEffect, useRef, type ReactNode } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import styles from "./Hero.module.css";

// Logo standard: 24-unit grid, 5×5 eyes with rx 1.5 at (5,8) and (14,8).
const CUBE = 2;
const EYE = (5 / 24) * CUBE;
const EYE_Y = CUBE / 2 - ((8 + 2.5) / 24) * CUBE;
const EYE_X = [(5 + 2.5) / 24, (14 + 2.5) / 24].map((u) => u * CUBE - CUBE / 2);

type Mood = "idle" | "glance" | "happy" | "squint" | "sleepy" | "wide";

const MOOD_SHAPES: Record<
  Mood,
  { open: number; lidDrop: number; width: number }
> = {
  idle: { open: 1, lidDrop: 0, width: 1 },
  glance: { open: 1, lidDrop: 0, width: 1 },
  happy: { open: 1, lidDrop: 0, width: 1 },
  squint: { open: 0.3, lidDrop: 0, width: 1.1 },
  sleepy: { open: 0.45, lidDrop: 0.55, width: 1 },
  wide: { open: 1.18, lidDrop: 0, width: 1.12 },
};

function pickMood(): Mood {
  const moods: Mood[] = [
    "glance",
    "glance",
    "happy",
    "squint",
    "sleepy",
    "wide",
  ];
  return moods[Math.floor(Math.random() * moods.length)];
}

function shadowBlob(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d")!;
  const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  gradient.addColorStop(0, "rgba(255,255,255,0.35)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(canvas);
}

export function HeroCube(): ReactNode {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    } catch {
      return;
    }
    renderer.setClearColor(0x000000, 0);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.domElement.setAttribute("aria-hidden", "true");
    host.appendChild(renderer.domElement);

    const reduceMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    camera.position.set(0, 0.1, 12);

    const rig = new THREE.Group();
    scene.add(rig);

    const bodyMaterial = new THREE.MeshPhysicalMaterial({
      roughness: 0.45,
      clearcoat: 0.6,
      clearcoatRoughness: 0.3,
    });
    rig.add(
      new THREE.Mesh(
        new RoundedBoxGeometry(CUBE, CUBE, CUBE, 8, 0.18),
        bodyMaterial,
      ),
    );

    const eyeMaterial = new THREE.MeshBasicMaterial();
    // Each eye is a rounded square, plus an arc shown for the happy ^ ^ face.
    const eyes = EYE_X.map((x) => {
      const square = new THREE.Mesh(
        new RoundedBoxGeometry(EYE, EYE, 0.04, 4, EYE * 0.3),
        eyeMaterial,
      );
      const arc = new THREE.Mesh(
        new THREE.TorusGeometry(EYE * 0.4, EYE * 0.2, 8, 24, Math.PI),
        eyeMaterial,
      );
      arc.position.y = -EYE * 0.18;
      arc.visible = false;
      const eye = new THREE.Group();
      eye.add(square, arc);
      eye.position.set(x, EYE_Y, CUBE / 2 + 0.005);
      rig.add(eye);
      return { x, eye, square, arc };
    });

    const orbitMaterial = new THREE.LineDashedMaterial({
      dashSize: 0.06,
      gapSize: 0.08,
      transparent: true,
      opacity: 0.4,
    });
    const orbits = [
      { radius: 2.3, tilt: [1.3, 0.25] },
      { radius: 2.85, tilt: [1.45, -0.5] },
    ].map(({ radius, tilt }) => {
      const points = Array.from({ length: 241 }, (_, i) => {
        const angle = (i / 240) * Math.PI * 2;
        return new THREE.Vector3(
          Math.cos(angle) * radius,
          Math.sin(angle) * radius,
          0,
        );
      });
      const ring = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(points),
        orbitMaterial,
      );
      ring.computeLineDistances();
      ring.rotation.set(tilt[0], tilt[1], 0);
      scene.add(ring);
      return ring;
    });

    const shadowTexture = shadowBlob();
    const shadow = new THREE.Mesh(
      new THREE.PlaneGeometry(4.6, 1.6),
      new THREE.MeshBasicMaterial({
        map: shadowTexture,
        transparent: true,
        depthWrite: false,
      }),
    );
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = -1.85;
    scene.add(shadow);

    const hemisphere = new THREE.HemisphereLight(0xffffff, 0x888888, 1.6);
    scene.add(hemisphere);
    const key = new THREE.DirectionalLight(0xffffff, 3);
    key.position.set(-3, 4, 5);
    scene.add(key);

    // The cube is the logo in the page's ink: black on paper, cream on black.
    function syncTheme(): void {
      const ink = new THREE.Color().setStyle(getComputedStyle(host!).color);
      const paper = new THREE.Color().setStyle(
        getComputedStyle(host!).getPropertyValue("--hero-field").trim() ||
          "#f0ede8",
      );
      const darkPage = ink.getHSL({ h: 0, s: 0, l: 0 }).l > 0.5;
      bodyMaterial.color.copy(ink).multiplyScalar(darkPage ? 0.92 : 1);
      eyeMaterial.color.copy(paper);
      orbitMaterial.color.copy(ink);
      hemisphere.intensity = darkPage ? 0.9 : 1.6;
      key.intensity = darkPage ? 2 : 3;
      (shadow.material as THREE.MeshBasicMaterial).color.set(
        darkPage ? 0xffffff : 0x000000,
      );
      (shadow.material as THREE.MeshBasicMaterial).opacity = darkPage
        ? 0.35
        : 1;
    }
    syncTheme();
    const themeObserver = new MutationObserver(() => {
      syncTheme();
      if (reduceMotion) frame();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "style"],
    });

    function resize(): void {
      const width = Math.max(1, host!.clientWidth);
      const height = Math.max(1, host!.clientHeight);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      // Shrink on narrow areas so the orbits stay inside.
      camera.zoom = Math.min(1, camera.aspect / 0.9);
      camera.updateProjectionMatrix();
    }

    const pointer = { x: 0, y: 0, active: false };
    function onPointerMove(event: PointerEvent): void {
      const rect = host!.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = ((event.clientY - rect.top) / rect.height) * 2 - 1;
      pointer.active = true;
    }
    function onPointerLeave(): void {
      pointer.active = false;
    }

    const pose = { rotX: 0, rotY: 0, blink: 0, nextBlink: 2.5 };
    const face = {
      mood: "idle" as Mood,
      until: 3,
      gazeX: 0,
      gazeY: 0,
      targetGazeX: 0,
      targetGazeY: 0,
      open: 1,
      lidDrop: 0,
      width: 1,
    };
    const timer = new THREE.Timer();
    let raf = 0;
    let visible = true;
    let entry = reduceMotion ? 1 : 0;

    function frame(): void {
      timer.update();
      const dt = Math.min(timer.getDelta(), 0.05);
      const t = timer.getElapsed();

      // Pops in once on load.
      entry = Math.min(1, entry + dt * 1.4);
      const pop = 1 - Math.pow(1 - entry, 3);
      rig.scale.setScalar(0.6 + 0.4 * pop + Math.sin(pop * Math.PI) * 0.06);

      const px = pointer.active ? Math.max(-1, Math.min(1, pointer.x)) : 0;
      const py = pointer.active ? Math.max(-1, Math.min(1, pointer.y)) : 0;
      const targetY = -0.5 + Math.sin(t * 0.35) * 0.16 + px * 0.35;
      const targetX = 0.3 + Math.cos(t * 0.27) * 0.06 + py * 0.22;
      pose.rotY += (targetY - pose.rotY) * 0.05;
      pose.rotX += (targetX - pose.rotX) * 0.05;
      rig.rotation.set(pose.rotX, pose.rotY, 0, "YXZ");
      rig.position.y = Math.sin(t * 0.8) * 0.06;
      shadow.scale.setScalar(1 - rig.position.y * 0.6);

      // Pointer over the cube makes it smile; elsewhere it follows the
      // pointer; left alone it cycles through small moods on its own.
      const nearCube = pointer.active && Math.hypot(px, py) < 0.32;
      if (nearCube) {
        face.mood = "happy";
        face.until = t + 1.2;
      } else if (t > face.until) {
        face.mood = face.mood === "idle" ? pickMood() : "idle";
        face.until =
          t +
          (face.mood === "idle"
            ? 3 + Math.random() * 3
            : 1.4 + Math.random() * 1.2);
        if (face.mood === "glance") {
          face.targetGazeX = Math.random() < 0.5 ? -1 : 1;
          face.targetGazeY = (Math.random() - 0.5) * 1.2;
        }
      }
      if (pointer.active && !nearCube) {
        face.targetGazeX = px;
        face.targetGazeY = -py;
      } else if (face.mood !== "glance") {
        face.targetGazeX = 0;
        face.targetGazeY = 0;
      }
      const look = MOOD_SHAPES[face.mood];
      const ease = Math.min(1, dt * 10);
      face.gazeX += (face.targetGazeX - face.gazeX) * ease;
      face.gazeY += (face.targetGazeY - face.gazeY) * ease;
      face.open += (look.open - face.open) * ease;
      face.lidDrop += (look.lidDrop - face.lidDrop) * ease;
      face.width += (look.width - face.width) * ease;

      if (t > pose.nextBlink) {
        pose.blink = 0.18;
        pose.nextBlink = t + 2.5 + Math.random() * 4;
      }
      pose.blink = Math.max(0, pose.blink - dt);
      const blink = pose.blink > 0 ? Math.abs(pose.blink / 0.18 - 0.5) * 2 : 1;
      const happy = face.mood === "happy";
      for (const { x, eye, square, arc } of eyes) {
        square.visible = !happy;
        arc.visible = happy;
        const open = Math.max(0.08, face.open * blink);
        square.scale.set(face.width, open, 1);
        square.position.y = -face.lidDrop * EYE * 0.5;
        eye.position.x = x + face.gazeX * EYE * 0.28;
        eye.position.y = EYE_Y + face.gazeY * EYE * 0.22;
      }

      orbits[0].rotation.z = t * 0.12;
      orbits[1].rotation.z = -t * 0.08;

      renderer.render(scene, camera);
    }

    function loop(): void {
      frame();
      if (visible) raf = requestAnimationFrame(loop);
    }

    resize();
    const resizeObserver = new ResizeObserver(() => {
      resize();
      if (reduceMotion) frame();
    });
    resizeObserver.observe(host);

    const intersection = new IntersectionObserver(([entry]) => {
      const wasVisible = visible;
      visible = entry.isIntersecting;
      if (visible && !wasVisible && !reduceMotion) {
        timer.update();
        loop();
      }
    });

    if (reduceMotion) {
      frame();
    } else {
      window.addEventListener("pointermove", onPointerMove);
      document.documentElement.addEventListener("pointerleave", onPointerLeave);
      intersection.observe(host);
      loop();
    }

    return () => {
      cancelAnimationFrame(raf);
      visible = false;
      resizeObserver.disconnect();
      themeObserver.disconnect();
      intersection.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      document.documentElement.removeEventListener(
        "pointerleave",
        onPointerLeave,
      );
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Line) {
          object.geometry.dispose();
          (object.material as THREE.Material).dispose();
        }
      });
      shadowTexture.dispose();
      timer.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div className={styles.art} ref={hostRef} />;
}
