import { useEffect, useRef, type ReactNode } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import styles from "./Hero.module.css";

// Logo standard: 24-unit grid, 5×5 eyes with rx 1.5 at (5,8) and (14,8).
const CUBE = 2;
const EYE = (5 / 24) * CUBE;
const EYE_Y = CUBE / 2 - ((8 + 2.5) / 24) * CUBE;
const EYE_X = [(5 + 2.5) / 24, (14 + 2.5) / 24].map((u) => u * CUBE - CUBE / 2);

const vertexShader = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

const fragmentShader = /* glsl */ `
  precision highp float;
  uniform sampler2D tScene;
  uniform sampler2D tGlyphs;
  uniform float uGlyphCount;
  uniform vec2 uResolution;
  uniform vec2 uCell;
  uniform float uTime;
  uniform float uReveal;
  uniform vec3 uInk;
  uniform float uInvert;

  float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }

  void main() {
    vec2 frag = gl_FragCoord.xy;
    vec2 cell = floor(frag / uCell);
    vec2 local = fract(frag / uCell);
    vec2 uv = (cell + 0.5) * uCell / uResolution;

    // Scene channels: R = cube shading, G - R = orbits and stars, B - R = eyes,
    // A = anything drawn. Dark ink on paper draws the cube's shadows;
    // light ink on black draws its lights.
    vec4 scene = texture2D(tScene, uv);
    float line = clamp(scene.g - scene.r, 0.0, 1.0);
    float eye = clamp(scene.b - scene.r, 0.0, 1.0);
    float shade = scene.r / max(scene.a, 0.001);
    float body = mix(scene.r, scene.a * (0.08 + 0.8 * (1.0 - shade)) * (1.0 - eye), uInvert);
    float lum = max(body * step(line, 0.05), line);
    float grain = hash(cell);
    lum = pow(clamp(lum, 0.0, 1.0), 0.65) * (0.85 + 0.3 * grain);

    // Characters type in from the top-left on load.
    float sweep = (cell.x * 0.6 - cell.y) / (uResolution.x / uCell.x);
    lum *= step(sweep + grain * 0.25, uReveal * 2.4 - 0.6);
    lum = clamp(lum, 0.0, 1.0);

    float index = floor(lum * (uGlyphCount - 0.001));
    // A few lit cells re-roll their character now and then, like a live terminal.
    float tick = floor(uTime * 6.0 + grain * 40.0);
    if (index > 0.0 && hash(cell + tick) > 0.985) {
      index = 1.0 + floor(hash(cell - tick) * (uGlyphCount - 1.0));
    }

    vec2 glyphUv = vec2((index + local.x) / uGlyphCount, local.y);
    float a = texture2D(tGlyphs, glyphUv).r;
    gl_FragColor = vec4(uInk * a, a);
  }
`;

// Ramp from empty to dense; index 0 is a blank cell.
const GLYPHS = " .:-=+*#%@";
const CELL_CSS = { width: 8, height: 13 };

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

function glyphAtlas(): THREE.CanvasTexture {
  const glyphWidth = 42;
  const glyphHeight = 72;
  const canvas = document.createElement("canvas");
  canvas.width = glyphWidth * GLYPHS.length;
  canvas.height = glyphHeight;
  const context = canvas.getContext("2d")!;
  context.fillStyle = "#fff";
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.font = `500 ${glyphHeight * 0.86}px "IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace`;
  [...GLYPHS].forEach((glyph, i) => {
    context.fillText(glyph, (i + 0.5) * glyphWidth, glyphHeight * 0.54);
  });
  const texture = new THREE.CanvasTexture(canvas);
  texture.minFilter = THREE.LinearFilter;
  texture.generateMipmaps = false;
  return texture;
}

function stoneTexture(): THREE.DataTexture {
  const size = 24;
  const data = new Uint8Array(size * size * 4);
  for (let i = 0; i < size * size; i++) {
    const v = 150 + Math.floor(Math.random() * 105);
    data.set([v, v, v, 255], i * 4);
  }
  const texture = new THREE.DataTexture(data, size, size);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.magFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

export function AsciiCube(): ReactNode {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: false,
        premultipliedAlpha: true,
      });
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
    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);
    camera.position.set(0, 0.15, 9);

    const rig = new THREE.Group();
    scene.add(rig);

    const stone = stoneTexture();
    const glyphs = glyphAtlas();
    const cube = new THREE.Mesh(
      new RoundedBoxGeometry(CUBE, CUBE, CUBE, 6, 0.16),
      new THREE.MeshStandardMaterial({
        color: 0xffffff,
        map: stone,
        roughness: 0.92,
        metalness: 0,
      }),
    );
    rig.add(cube);

    const eyeMaterial = new THREE.MeshBasicMaterial({ color: 0x0000ff });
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

    // Lines stay one render-target pixel wide at any size, so the orbits
    // always draw as a single track of characters.
    const orbitMaterial = new THREE.LineBasicMaterial({ color: 0x00ff00 });
    const orbits = [
      { radius: 2.15, tilt: [1.25, 0.2] },
      { radius: 2.6, tilt: [1.45, -0.55] },
    ].map(({ radius, tilt }) => {
      const points = Array.from({ length: 240 }, (_, i) => {
        const angle = (i / 240) * Math.PI * 2;
        return new THREE.Vector3(
          Math.cos(angle) * radius,
          Math.sin(angle) * radius,
          0,
        );
      });
      const ring = new THREE.LineLoop(
        new THREE.BufferGeometry().setFromPoints(points),
        orbitMaterial,
      );
      ring.rotation.set(tilt[0], tilt[1], 0);
      scene.add(ring);
      return ring;
    });

    const starPositions = new Float32Array(160 * 3);
    for (let i = 0; i < 160; i++) {
      const r = 3 + Math.random() * 5;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      starPositions.set(
        [
          r * Math.sin(phi) * Math.cos(theta),
          r * Math.sin(phi) * Math.sin(theta),
          r * Math.cos(phi) - 2,
        ],
        i * 3,
      );
    }
    const starGeometry = new THREE.BufferGeometry();
    starGeometry.setAttribute(
      "position",
      new THREE.BufferAttribute(starPositions, 3),
    );
    const stars = new THREE.Points(
      starGeometry,
      new THREE.PointsMaterial({
        color: 0x00b400,
        size: 1,
        sizeAttenuation: false,
      }),
    );
    scene.add(stars);

    scene.add(new THREE.AmbientLight(0xffffff, 0.08));
    const key = new THREE.PointLight(0xffffff, 60, 0, 1.6);
    key.position.set(-3.5, 3.2, 4.2);
    scene.add(key);
    const rim = new THREE.DirectionalLight(0xffffff, 0.7);
    rim.position.set(5, -1, -3);
    scene.add(rim);

    const target = new THREE.WebGLRenderTarget(1, 1, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
    });
    const ascii = new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader,
      transparent: true,
      uniforms: {
        tScene: { value: target.texture },
        uResolution: { value: new THREE.Vector2(1, 1) },
        tGlyphs: { value: glyphs },
        uGlyphCount: { value: GLYPHS.length },
        uCell: { value: new THREE.Vector2(1, 1) },
        uTime: { value: 0 },
        uReveal: { value: reduceMotion ? 1 : 0 },
        uInk: { value: new THREE.Color() },
        uInvert: { value: 0 },
      },
    });
    const screen = new THREE.Scene();
    const quadCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    screen.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), ascii));

    // Print in the page's text colour so the cube follows the light/dark theme.
    function syncInk(): void {
      ascii.uniforms.uInk.value.setStyle(
        getComputedStyle(host!).color,
        THREE.LinearSRGBColorSpace,
      );
      const ink = ascii.uniforms.uInk.value as THREE.Color;
      ascii.uniforms.uInvert.value = ink.r + ink.g + ink.b < 1.5 ? 1 : 0;
    }
    syncInk();
    const themeObserver = new MutationObserver(() => {
      syncInk();
      if (reduceMotion) frame();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "style"],
    });

    function resize(): void {
      const width = Math.max(1, host!.clientWidth);
      const height = Math.max(1, host!.clientHeight);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      renderer.setPixelRatio(dpr);
      renderer.setSize(width, height, false);
      // Smaller characters on phones so the cube still has enough of them.
      const cellScale = width < 600 ? 0.68 : 1;
      const cellWidth = CELL_CSS.width * cellScale * dpr;
      const cellHeight = CELL_CSS.height * cellScale * dpr;
      ascii.uniforms.uCell.value.set(cellWidth, cellHeight);
      ascii.uniforms.uResolution.value.set(width * dpr, height * dpr);
      target.setSize(
        Math.ceil((width * dpr) / cellWidth) * 2,
        Math.ceil((height * dpr) / cellHeight) * 2,
      );
      camera.aspect = width / height;
      // Keep the cube the same size relative to the height on wide screens
      // and shrink it on narrow ones so the orbits stay inside.
      camera.zoom = Math.min(width < 600 ? 1.25 : 1, camera.aspect / 0.9);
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

    function frame(): void {
      timer.update();
      const dt = Math.min(timer.getDelta(), 0.05);
      const t = timer.getElapsed();
      const uniforms = ascii.uniforms;
      uniforms.uTime.value = t;
      uniforms.uReveal.value = Math.min(1, uniforms.uReveal.value + dt * 0.45);

      const px = pointer.active ? Math.max(-1, Math.min(1, pointer.x)) : 0;
      const py = pointer.active ? Math.max(-1, Math.min(1, pointer.y)) : 0;
      const targetY = -0.42 + Math.sin(t * 0.35) * 0.16 + px * 0.35;
      const targetX = 0.32 + Math.cos(t * 0.27) * 0.06 + py * 0.22;
      pose.rotY += (targetY - pose.rotY) * 0.05;
      pose.rotX += (targetX - pose.rotX) * 0.05;
      rig.rotation.set(pose.rotX, pose.rotY, 0, "YXZ");
      rig.position.y = Math.sin(t * 0.8) * 0.05;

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
      stars.rotation.y = t * 0.02;

      renderer.setRenderTarget(target);
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
      renderer.render(screen, quadCamera);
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
        if (
          object instanceof THREE.Mesh ||
          object instanceof THREE.Points ||
          object instanceof THREE.Line
        ) {
          object.geometry.dispose();
          (object.material as THREE.Material).dispose();
        }
      });
      stone.dispose();
      glyphs.dispose();
      target.dispose();
      ascii.dispose();
      timer.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div className={styles.art} ref={hostRef} />;
}
