"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  animateCelestialBody,
  celestialLivingMarkup,
} from "./identity/celestialLiving";
import {
  CHART_CX,
  CHART_CY,
  CHART_H,
  CHART_W,
  ORBITS,
  PLANET_SIZE,
  buildCompanionNodeMarkup,
  buildSkyGuidesMarkup,
  buildSpeciesConnectionMarkup,
  buildStarChartFrame,
  createStarChartSim,
  settleStarChartSim,
  stepStarChartSim,
  syncMoonCount,
  truncateChartLabel,
  type StarChartRenderFrame,
  type StarChartSimState,
} from "./identity/starChartSim";

const MEDALLION_SCALE = (PLANET_SIZE * 1.1) / 128;

interface DemoDevice {
  id: string;
  name: string;
  preset: "full" | "chat" | "read";
  thisDevice?: boolean;
}

const DEMO_DEVICES: readonly DemoDevice[] = [
  { id: "desktop", name: "Desktop", preset: "full", thisDevice: true },
  { id: "laptop", name: "Laptop", preset: "full" },
  { id: "phone", name: "Phone", preset: "chat" },
  { id: "box", name: "Box under desk", preset: "full" },
  { id: "office", name: "Office laptop", preset: "chat" },
  { id: "tablet", name: "Tablet", preset: "read" },
];

const PRESET_LABEL: Record<DemoDevice["preset"], string> = {
  full: "Full control",
  chat: "Chat",
  read: "Read only",
};

interface DemoIdentitySample {
  bytes: readonly number[];
  kind: number;
  fingerprint: string;
}

const DEMO_SAMPLES: readonly DemoIdentitySample[] = [
  {
    kind: 0, // Planet
    fingerprint: "4F82 A19C 6E30 D7B5",
    bytes: [
      0, 3, 18, 1, 1, 4, 3, 2, 4, 19, 44, 67, 81, 12, 53, 29, 71, 38, 92, 14,
      60, 25, 83, 47, 11, 64, 33, 79, 22, 58, 91, 0,
    ],
  },
  {
    kind: 4, // Comet
    fingerprint: "9C14 E72A 3B08 F541",
    bytes: [
      3, 22, 19, 2, 1, 6, 4, 3, 2, 31, 52, 74, 18, 63, 41, 88, 27, 49, 76, 15,
      39, 82, 24, 61, 33, 57, 19, 84, 46, 72, 13, 4,
    ],
  },
  {
    kind: 6, // Eclipse
    fingerprint: "7A3E 0D95 C418 2F6B",
    bytes: [
      0, 2, 165, 5, 4, 12, 37, 64, 89, 23, 41, 77, 15, 62, 34, 81, 28, 55, 73,
      19, 46, 83, 27, 65, 39, 51, 14, 78, 42, 69, 21, 6,
    ],
  },
  {
    kind: 1, // Moon
    fingerprint: "2B7F 58C0 91E4 3A6D",
    bytes: [
      4, 14, 1, 7, 19, 25, 11, 22, 8, 2, 3, 1, 44, 71, 16, 59, 83, 29, 64, 12,
      6, 4, 37, 85, 19, 53, 28, 76, 41, 62, 15, 1,
    ],
  },
  {
    kind: 3, // Galaxy
    fingerprint: "E05B 83D1 47A9 6C2F",
    bytes: [
      2, 0, 5, 28, 12, 18, 42, 67, 29, 54, 76, 33, 61, 15, 84, 47, 22, 68, 39,
      75, 14, 52, 81, 26, 63, 37, 72, 19, 48, 86, 31, 3,
    ],
  },
  {
    kind: 5, // Constellation
    fingerprint: "6D91 3E4A B802 7F5C",
    bytes: [
      1, 1, 9, 23, 37, 51, 17, 43, 61, 14, 28, 46, 12, 34, 57, 19, 41, 63, 25,
      49, 2, 71, 38, 65, 16, 2, 1, 3, 2, 1, 2, 5,
    ],
  },
  {
    kind: 2, // Sun
    fingerprint: "B540 92F7 1C8E 4D3A",
    bytes: [
      0, 2, 4, 3, 0, 0, 24, 57, 83, 19, 46, 72, 31, 64, 18, 52, 79, 27, 61, 38,
      84, 15, 49, 73, 22, 58, 34, 69, 41, 77, 16, 2,
    ],
  },
  {
    kind: 7, // Binary
    fingerprint: "38C6 F104 A5D2 8E79",
    bytes: [
      2, 24, 2, 17, 45, 73, 29, 61, 14, 52, 84, 36, 68, 21, 59, 87, 33, 65, 18,
      49, 77, 26, 54, 82, 39, 71, 15, 47, 79, 28, 63, 7,
    ],
  },
];

const DUST = Array.from({ length: 40 }, (_, i) => {
  const x = ((i * 97 + 31) % (CHART_W - 20)) + 10;
  const y = ((i * 53 + 17) % (CHART_H - 20)) + 10;
  return {
    x,
    y,
    r: 0.7 + ((i * 7) % 3) * 0.3,
    phase: (i * 1.37) % (Math.PI * 2),
  };
}).filter(
  ({ x, y }) =>
    (x - CHART_CX) ** 2 / 225 ** 2 + (y - CHART_CY) ** 2 / 106 ** 2 > 1,
);

interface MoonDomRefs {
  backGroup: SVGGElement | null;
  backWake: SVGPathElement | null;
  backBody: SVGGElement | null;
  frontGroup: SVGGElement | null;
  frontWake: SVGPathElement | null;
  frontBody: SVGGElement | null;
  labelGroup: SVGGElement | null;
  nameText: SVGTextElement | null;
  subText: SVGTextElement | null;
  hitCircle: SVGCircleElement | null;
}

function emptyMoonRefs(): MoonDomRefs {
  return {
    backGroup: null,
    backWake: null,
    backBody: null,
    frontGroup: null,
    frontWake: null,
    frontBody: null,
    labelGroup: null,
    nameText: null,
    subText: null,
    hitCircle: null,
  };
}

function Sparkle({
  x,
  y,
  s,
  className,
  opacity,
}: {
  x: number;
  y: number;
  s: number;
  className?: string;
  opacity?: number;
}) {
  const a = s * 0.22;
  return (
    <g transform={`translate(${x} ${y})`} opacity={opacity}>
      <path
        className={className}
        d={`M0 ${-s} L${a} ${-a} L${s} 0 L${a} ${a} L0 ${s} L${-a} ${a} L${-s} 0 L${-a} ${-a} Z`}
        fill="currentColor"
      />
    </g>
  );
}

const STAR_CHART_STYLES = `
.suzent-blog-orrery {
  --identity-chart-bg: #fafafa;
  background: var(--identity-chart-bg);
  border: 1px solid #e5e3dc;
  border-radius: 14px;
  color: #1a1a1a;
  margin: 1.75rem 0;
  overflow: hidden;
}
.dark .suzent-blog-orrery {
  --identity-chart-bg: #1b1e19;
  border-color: #30362b;
  color: #f4f3ef;
}
.suzent-blog-orrery-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 16px;
  border-top: 1px solid #e5e3dc;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  line-height: 1.4;
}
.dark .suzent-blog-orrery-bar {
  border-top-color: #30362b;
}
.suzent-blog-orrery-btn {
  appearance: none;
  cursor: pointer;
  border: 1px solid #d4d2ca;
  background: #ffffff;
  color: #1a1a1a;
  border-radius: 6px;
  padding: 4px 10px;
  font-family: inherit;
  font-size: 11px;
  font-weight: 600;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}
.suzent-blog-orrery-btn:hover {
  background: #FFE666;
  border-color: #111111;
  color: #111111;
}
.dark .suzent-blog-orrery-btn {
  background: #23271f;
  border-color: #3d4437;
  color: #f4f3ef;
}
.dark .suzent-blog-orrery-btn:hover {
  background: #FFE666;
  border-color: #FFE666;
  color: #111111;
}
.suzent-starchart-spark-a { animation: suzentStarSpark 4.6s ease-in-out infinite; }
.suzent-starchart-spark-b { animation: suzentStarSpark 6.4s ease-in-out 1.8s infinite; }
.suzent-cel-spark { animation: suzentStarSpark 4.2s ease-in-out infinite; }
@keyframes suzentStarSpark {
  0%, 100% { transform: scale(1) rotate(0deg); opacity: 0.92; }
  50% { transform: scale(0.74) rotate(10deg); opacity: 0.44; }
}
@media (prefers-reduced-motion: reduce) {
  .suzent-blog-orrery * {
    animation: none !important;
  }
}
`;

export function IdentityStarChartDemo() {
  const rawScopeId = useId();
  const scopeId = useMemo(
    () => `bsc${rawScopeId.replace(/[^a-zA-Z0-9]/g, "")}`,
    [rawScopeId],
  );

  const [sampleIdx, setSampleIdx] = useState(0);
  const [deviceCount, setDeviceCount] = useState<3 | 6>(3);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [hudText, setHudText] = useState<string | null>(null);

  const sample = DEMO_SAMPLES[sampleIdx];
  const moons = useMemo(
    () => DEMO_DEVICES.slice(0, deviceCount),
    [deviceCount],
  );
  const denseConstellation = moons.length >= 4;

  const celestial = useMemo(
    () =>
      celestialLivingMarkup(
        new Uint8Array(sample.bytes),
        `${scopeId}k${sampleIdx}`,
        sample.kind,
      ),
    [sample, scopeId, sampleIdx],
  );

  const skyGuidesMarkup = useMemo(
    () => buildSkyGuidesMarkup(celestial.kindName, celestial.meta),
    [celestial],
  );

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(mq.matches);
    const onChange = (event: MediaQueryListEvent) =>
      setReducedMotion(event.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const simRef = useRef<StarChartSimState>(
    createStarChartSim(3, { settled: true, fastReveal: true }),
  );
  const pointerTargetRef = useRef({ x: 0, y: 0 });
  const hoveredMoonRef = useRef<number | null>(null);
  const planetHoveredRef = useRef(false);
  const stageBoundsRef = useRef<DOMRect | null>(null);
  const renderNowRef = useRef<() => void>(() => {});

  const dustLayerRef = useRef<SVGGElement>(null);
  const dustCircleRefs = useRef<(SVGCircleElement | null)[]>([]);
  const sparklesLayerRef = useRef<SVGGElement>(null);
  const orbitBackRefs = useRef<(SVGPathElement | null)[]>([]);
  const orbitFrontRefs = useRef<(SVGPathElement | null)[]>([]);
  const chordsLayerRef = useRef<SVGGElement>(null);
  const connLayerRef = useRef<SVGGElement>(null);
  const planetGroupRef = useRef<SVGGElement>(null);
  const celestialHostRef = useRef<SVGGElement>(null);
  const moonRefs = useRef<MoonDomRefs[]>([]);

  while (moonRefs.current.length < moons.length) {
    moonRefs.current.push(emptyMoonRefs());
  }
  if (moonRefs.current.length > moons.length) {
    moonRefs.current.length = moons.length;
  }
  syncMoonCount(simRef.current, moons.length);

  const updateHud = (moonIndex: number | null, planetActive: boolean) => {
    if (moonIndex !== null && moons[moonIndex]) {
      const device = moons[moonIndex];
      const role = device.thisDevice
        ? `This device · ${PRESET_LABEL[device.preset]}`
        : PRESET_LABEL[device.preset];
      setHudText(`${device.name} · ${role}`);
    } else if (planetActive) {
      setHudText(`${celestial.kindName.toUpperCase()} · ${sample.fingerprint}`);
    } else {
      setHudText(null);
    }
  };

  useEffect(() => {
    const species = celestial.kindName;
    const meta = celestial.meta;

    const applyFrame = (frame: StarChartRenderFrame, runningTime: number) => {
      if (dustLayerRef.current) {
        dustLayerRef.current.setAttribute(
          "transform",
          `translate(${frame.dustOffsetX.toFixed(2)} ${frame.dustOffsetY.toFixed(2)})`,
        );
      }
      for (let i = 0; i < DUST.length; i++) {
        const dot = dustCircleRefs.current[i];
        if (!dot) continue;
        const twinkle = reducedMotion
          ? 0.42
          : 0.26 +
            0.22 * (0.5 + 0.5 * Math.sin(runningTime * 1.05 + DUST[i].phase));
        dot.setAttribute("opacity", (twinkle * frame.dustReveal).toFixed(2));
      }
      if (sparklesLayerRef.current) {
        sparklesLayerRef.current.setAttribute(
          "transform",
          `translate(${frame.sparkleOffsetX.toFixed(2)} ${frame.sparkleOffsetY.toFixed(2)})`,
        );
      }
      if (planetGroupRef.current) {
        planetGroupRef.current.setAttribute(
          "transform",
          `translate(${frame.planetX.toFixed(2)} ${frame.planetY.toFixed(2)}) scale(${frame.planetScale.toFixed(3)})`,
        );
        planetGroupRef.current.setAttribute(
          "opacity",
          frame.planetOpacity.toFixed(3),
        );
      }

      const animOut = animateCelestialBody(celestialHostRef.current, species, {
        runningTime,
        open: reducedMotion ? 0 : frame.sealOpacity,
        spinDeg: reducedMotion ? 0 : simRef.current.bodySpinDeg,
        phase: reducedMotion ? 0 : simRef.current.bodyPhase,
        pulseAge: reducedMotion ? 9 : simRef.current.pulseAge,
        active: !reducedMotion && planetHoveredRef.current,
        centerX: frame.planetX,
        centerY: frame.planetY,
        scale: MEDALLION_SCALE * frame.planetScale,
      });

      for (let i = 0; i < frame.orbits.length; i++) {
        const orb = frame.orbits[i];
        const backPath = orbitBackRefs.current[i];
        const frontPath = orbitFrontRefs.current[i];
        const dash = orb.focused ? "" : orb.subtle ? "2 5" : "3 4";
        if (backPath) {
          if (!orb.visible) {
            backPath.setAttribute("opacity", "0");
          } else {
            backPath.setAttribute("d", orb.backPath);
            if (dash) backPath.setAttribute("stroke-dasharray", dash);
            else backPath.removeAttribute("stroke-dasharray");
            backPath.setAttribute("stroke-width", orb.focused ? "1.45" : "0.9");
            backPath.setAttribute(
              "opacity",
              orb.focused
                ? "0.68"
                : orb.dimmed
                  ? "0.14"
                  : orb.subtle
                    ? "0.24"
                    : "0.4",
            );
          }
        }
        if (frontPath) {
          if (!orb.visible) {
            frontPath.setAttribute("opacity", "0");
          } else {
            frontPath.setAttribute("d", orb.frontPath);
            if (dash) frontPath.setAttribute("stroke-dasharray", dash);
            else frontPath.removeAttribute("stroke-dasharray");
            frontPath.setAttribute(
              "stroke-width",
              orb.focused ? "1.65" : "1.0",
            );
            frontPath.setAttribute(
              "opacity",
              orb.focused
                ? "0.95"
                : orb.dimmed
                  ? "0.24"
                  : orb.subtle
                    ? "0.42"
                    : "0.78",
            );
          }
        }
      }

      if (chordsLayerRef.current) {
        if (frame.mode === "starmap") {
          let chords = "";
          for (let i = 0; i < frame.moons.length; i++) {
            const m = frame.moons[i];
            if (m.focused) continue;
            const op = planetHoveredRef.current
              ? 0.5
              : hoveredMoonRef.current !== null
                ? 0.12
                : 0.32;
            chords += `<line x1="${m.anchorStar[0].toFixed(1)}" y1="${m.anchorStar[1].toFixed(1)}" x2="${m.x.toFixed(1)}" y2="${m.y.toFixed(1)}" stroke="currentColor" stroke-width="1" stroke-dasharray="3 4" opacity="${op}"/>`;
          }
          chordsLayerRef.current.innerHTML = chords;
        } else if (chordsLayerRef.current.innerHTML !== "") {
          chordsLayerRef.current.innerHTML = "";
        }
      }

      for (let i = 0; i < frame.moons.length; i++) {
        const m = frame.moons[i];
        const refs = moonRefs.current[i];
        const device = moons[i];
        if (!refs || !device) continue;

        const bodyTransform = `translate(${m.x.toFixed(1)} ${m.y.toFixed(1)}) scale(${m.scale.toFixed(3)})`;
        const nodeMarkup = buildCompanionNodeMarkup(species, {
          thisDevice: Boolean(device.thisDevice),
          isFull: device.preset === "full",
          dense: denseConstellation,
          index: i,
          runningTime,
          reducedMotion,
          tailAngleRad: meta.cometTailRad,
          tiltDeg: frame.tiltDeg,
        });

        if (refs.backGroup) {
          refs.backGroup.style.display = m.isFront ? "none" : "";
          refs.backGroup.setAttribute("opacity", m.opacity.toFixed(3));
        }
        if (refs.backBody) {
          refs.backBody.setAttribute("transform", bodyTransform);
          if (!m.isFront) refs.backBody.innerHTML = nodeMarkup;
        }
        if (refs.backWake) {
          refs.backWake.setAttribute("d", m.wakePath);
          refs.backWake.setAttribute("opacity", m.wakeOpacity.toFixed(3));
        }

        if (refs.frontGroup) {
          refs.frontGroup.style.display = m.isFront ? "" : "none";
          refs.frontGroup.setAttribute("opacity", m.opacity.toFixed(3));
        }
        if (refs.frontBody) {
          refs.frontBody.setAttribute("transform", bodyTransform);
          if (m.isFront) refs.frontBody.innerHTML = nodeMarkup;
        }
        if (refs.frontWake) {
          refs.frontWake.setAttribute("d", m.wakePath);
          refs.frontWake.setAttribute("opacity", m.wakeOpacity.toFixed(3));
        }

        if (refs.labelGroup) {
          refs.labelGroup.setAttribute("opacity", m.labelOpacity.toFixed(3));
        }
        if (refs.nameText) {
          refs.nameText.setAttribute("x", m.labelX.toFixed(1));
          refs.nameText.setAttribute("y", (m.y - 2).toFixed(1));
          refs.nameText.setAttribute(
            "text-anchor",
            m.labelFlip ? "end" : "start",
          );
        }
        if (refs.subText) {
          refs.subText.setAttribute("x", m.labelX.toFixed(1));
          refs.subText.setAttribute("y", (m.y + 13).toFixed(1));
          refs.subText.setAttribute(
            "text-anchor",
            m.labelFlip ? "end" : "start",
          );
        }
        if (refs.hitCircle) {
          refs.hitCircle.setAttribute("cx", m.x.toFixed(1));
          refs.hitCircle.setAttribute("cy", m.y.toFixed(1));
        }
      }

      if (connLayerRef.current) {
        if (frame.tether.visible) {
          connLayerRef.current.innerHTML = buildSpeciesConnectionMarkup(
            species,
            frame.tether.x2,
            frame.tether.y2,
            runningTime,
            reducedMotion,
            {
              binaryStar1: animOut.binaryStar1,
              binaryStar2: animOut.binaryStar2,
              tailAngleRad: meta.cometTailRad,
              anchorStar: frame.tether.anchorStar,
            },
          );
        } else if (connLayerRef.current.innerHTML !== "") {
          connLayerRef.current.innerHTML = "";
        }
      }
    };

    const currentInput = () => ({
      pointerTargetX: pointerTargetRef.current.x,
      pointerTargetY: pointerTargetRef.current.y,
      hoveredMoonIndex: hoveredMoonRef.current,
      sealEngaged: planetHoveredRef.current,
      thisDeviceIndex: 0,
      species,
      meta,
    });

    const renderImmediate = () => {
      const frame = buildStarChartFrame(
        simRef.current,
        currentInput(),
        reducedMotion,
      );
      applyFrame(frame, simRef.current.runningTime);
    };
    renderNowRef.current = renderImmediate;

    if (reducedMotion) {
      settleStarChartSim(simRef.current);
      renderImmediate();
      return;
    }

    let raf = 0;
    let last = 0;
    const tick = (now: number) => {
      const dt =
        last > 0 ? Math.min(0.05, Math.max(0, (now - last) / 1000)) : 0;
      last = now;
      const input = currentInput();
      stepStarChartSim(simRef.current, input, dt);
      const frame = buildStarChartFrame(simRef.current, input, false);
      applyFrame(frame, simRef.current.runningTime);
      raf = requestAnimationFrame(tick);
    };

    renderImmediate();
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [reducedMotion, moons, celestial, denseConstellation]);

  const handleStagePointerMove = (
    event: React.PointerEvent<HTMLDivElement>,
  ) => {
    if (reducedMotion || event.pointerType !== "mouse") return;
    const rect =
      stageBoundsRef.current ?? event.currentTarget.getBoundingClientRect();
    stageBoundsRef.current = rect;
    if (rect.width <= 0 || rect.height <= 0) return;
    pointerTargetRef.current.x = Math.max(
      -1,
      Math.min(1, ((event.clientX - rect.left) / rect.width - 0.5) * 2),
    );
    pointerTargetRef.current.y = Math.max(
      -1,
      Math.min(1, ((event.clientY - rect.top) / rect.height - 0.5) * 2),
    );
  };

  const handleStagePointerLeave = () => {
    stageBoundsRef.current = null;
    pointerTargetRef.current.x = 0;
    pointerTargetRef.current.y = 0;
    hoveredMoonRef.current = null;
    planetHoveredRef.current = false;
    updateHud(null, false);
    if (reducedMotion) renderNowRef.current();
  };

  const handleNextKey = () => {
    setSampleIdx((i) => (i + 1) % DEMO_SAMPLES.length);
    if (!reducedMotion) {
      simRef.current.genesisTime = 0;
      simRef.current.ceremonyRate = 1.45;
      simRef.current.pulseAge = 0;
    }
  };

  const handleToggleDevices = () => {
    hoveredMoonRef.current = null;
    setHudText(null);
    setDeviceCount((c) => (c === 3 ? 6 : 3));
  };

  const ssrFrame = useMemo(
    () =>
      buildStarChartFrame(
        createStarChartSim(moons.length, { settled: true }),
        {
          pointerTargetX: 0,
          pointerTargetY: 0,
          hoveredMoonIndex: null,
          sealEngaged: false,
          thisDeviceIndex: 0,
          species: celestial.kindName,
          meta: celestial.meta,
        },
        true,
      ),
    [moons.length, celestial],
  );

  const renderMoonVisual = (
    device: DemoDevice,
    i: number,
    layer: "back" | "front",
  ) => {
    const isBack = layer === "back";
    const m0 = ssrFrame.moons[i];
    const initTransform = m0
      ? `translate(${m0.x.toFixed(1)} ${m0.y.toFixed(1)})`
      : undefined;
    const initMarkup = !isBack
      ? buildCompanionNodeMarkup(celestial.kindName, {
          thisDevice: Boolean(device.thisDevice),
          isFull: device.preset === "full",
          dense: denseConstellation,
          index: i,
          runningTime: 0,
          reducedMotion: true,
          tailAngleRad: celestial.meta.cometTailRad,
          tiltDeg: ssrFrame.tiltDeg,
        })
      : "";

    return (
      <g
        key={`${layer}-${device.id}`}
        ref={(node) => {
          if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
          if (isBack) moonRefs.current[i].backGroup = node;
          else moonRefs.current[i].frontGroup = node;
        }}
        style={{ pointerEvents: "none", display: isBack ? "none" : undefined }}
      >
        <path
          ref={(node) => {
            if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
            if (isBack) moonRefs.current[i].backWake = node;
            else moonRefs.current[i].frontWake = node;
          }}
          fill="none"
          stroke="currentColor"
          strokeWidth={device.thisDevice ? 1.9 : 1.35}
          strokeLinecap="round"
          opacity={0}
        />
        <g
          ref={(node) => {
            if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
            if (isBack) moonRefs.current[i].backBody = node;
            else moonRefs.current[i].frontBody = node;
          }}
          transform={initTransform}
          dangerouslySetInnerHTML={
            initMarkup ? { __html: initMarkup } : undefined
          }
        />
      </g>
    );
  };

  return (
    <figure className="not-prose suzent-blog-orrery">
      <style>{STAR_CHART_STYLES}</style>
      <div
        style={{ position: "relative", userSelect: "none", overflow: "hidden" }}
        onPointerEnter={(event) => {
          stageBoundsRef.current = event.currentTarget.getBoundingClientRect();
        }}
        onPointerMove={handleStagePointerMove}
        onPointerLeave={handleStagePointerLeave}
      >
        <svg
          viewBox={`0 0 ${CHART_W} ${CHART_H}`}
          style={{ display: "block", width: "100%", height: "auto" }}
          role="img"
          aria-label="Interactive engraved star chart showing a deterministic celestial identity emblem at the center with user devices as matching celestial companions."
        >
          {/* Layer 1: Star dust */}
          <g ref={dustLayerRef}>
            {DUST.map((dot, i) => (
              <circle
                key={i}
                ref={(node) => {
                  dustCircleRefs.current[i] = node;
                }}
                cx={dot.x}
                cy={dot.y}
                r={dot.r}
                fill="currentColor"
                opacity={0.42}
              />
            ))}
          </g>

          {/* Layer 1b: Species sky guides */}
          {skyGuidesMarkup && (
            <g
              style={{ pointerEvents: "none" }}
              dangerouslySetInnerHTML={{ __html: skyGuidesMarkup }}
            />
          )}

          {/* Layer 2: Far halves of orbital paths */}
          <g>
            {ORBITS.map((_, i) => (
              <path
                key={`back-orbit-${i}`}
                ref={(node) => {
                  orbitBackRefs.current[i] = node;
                }}
                d={ssrFrame.orbits[i]?.backPath}
                fill="none"
                stroke="currentColor"
                strokeWidth={0.9}
                strokeDasharray="3 4"
                opacity={ssrFrame.orbits[i]?.visible ? 0.4 : 0}
              />
            ))}
          </g>

          {/* Layer 2b: Constellation chords */}
          <g ref={chordsLayerRef} style={{ pointerEvents: "none" }} />

          {/* Layer 3: Companions behind the center */}
          <g>{moons.map((device, i) => renderMoonVisual(device, i, "back"))}</g>

          {/* Layer 4: Species-tailored hover connection */}
          <g ref={connLayerRef} style={{ pointerEvents: "none" }} />

          {/* Layer 5: Frameless Living Celestial Centerpiece */}
          <g
            ref={planetGroupRef}
            transform={`translate(${CHART_CX} ${CHART_CY})`}
            style={{ cursor: "pointer" }}
            onPointerEnter={() => {
              planetHoveredRef.current = true;
              simRef.current.pulseAge = 0;
              updateHud(hoveredMoonRef.current, true);
              if (reducedMotion) renderNowRef.current();
            }}
            onPointerLeave={() => {
              planetHoveredRef.current = false;
              updateHud(hoveredMoonRef.current, false);
              if (reducedMotion) renderNowRef.current();
            }}
            onClick={handleNextKey}
          >
            <circle cx={0} cy={0} r={54} fill="transparent" />

            <g
              ref={celestialHostRef}
              data-celestial-kind={celestial.kindName}
              transform={`scale(${MEDALLION_SCALE}) translate(-64 -64)`}
              dangerouslySetInnerHTML={{ __html: celestial.innerMarkup }}
            />
          </g>

          {/* Layer 6: Near halves of orbital paths */}
          <g style={{ pointerEvents: "none" }}>
            {ORBITS.map((_, i) => (
              <path
                key={`front-orbit-${i}`}
                ref={(node) => {
                  orbitFrontRefs.current[i] = node;
                }}
                d={ssrFrame.orbits[i]?.frontPath}
                fill="none"
                stroke="currentColor"
                strokeWidth={1.0}
                strokeDasharray="3 4"
                opacity={ssrFrame.orbits[i]?.visible ? 0.78 : 0}
              />
            ))}
          </g>

          {/* Layer 7: Companions in front */}
          <g>
            {moons.map((device, i) => renderMoonVisual(device, i, "front"))}
          </g>

          {/* Layer 8: Foreground sparkles */}
          <g ref={sparklesLayerRef} style={{ pointerEvents: "none" }}>
            <Sparkle
              x={476}
              y={40}
              s={6}
              className="suzent-starchart-spark-a"
            />
            <Sparkle
              x={42}
              y={262}
              s={5}
              className="suzent-starchart-spark-b"
            />
            <Sparkle
              x={110}
              y={48}
              s={3.2}
              opacity={0.55}
              className="suzent-starchart-spark-b"
            />
          </g>

          {/* Layer 9: Device labels */}
          <g style={{ pointerEvents: "none" }}>
            {moons.map((device, i) => {
              const m0 = ssrFrame.moons[i];
              const sub = device.thisDevice
                ? `This device · ${PRESET_LABEL[device.preset]}`
                : PRESET_LABEL[device.preset];
              return (
                <g
                  key={`label-${device.id}`}
                  ref={(node) => {
                    if (!moonRefs.current[i])
                      moonRefs.current[i] = emptyMoonRefs();
                    moonRefs.current[i].labelGroup = node;
                  }}
                  opacity={m0 ? m0.labelOpacity : 1}
                >
                  <text
                    ref={(node) => {
                      if (!moonRefs.current[i])
                        moonRefs.current[i] = emptyMoonRefs();
                      moonRefs.current[i].nameText = node;
                    }}
                    x={m0 ? m0.labelX : 0}
                    y={m0 ? m0.y - 2 : 0}
                    textAnchor={m0?.labelFlip ? "end" : "start"}
                    fontSize={12.5}
                    fontWeight={700}
                    fill="currentColor"
                    stroke="var(--identity-chart-bg)"
                    strokeWidth={6.5}
                    strokeLinejoin="round"
                    paintOrder="stroke"
                  >
                    {truncateChartLabel(device.name)}
                  </text>
                  <text
                    ref={(node) => {
                      if (!moonRefs.current[i])
                        moonRefs.current[i] = emptyMoonRefs();
                      moonRefs.current[i].subText = node;
                    }}
                    x={m0 ? m0.labelX : 0}
                    y={m0 ? m0.y + 13 : 0}
                    textAnchor={m0?.labelFlip ? "end" : "start"}
                    fontSize={10}
                    fill="currentColor"
                    fillOpacity={0.72}
                    stroke="var(--identity-chart-bg)"
                    strokeWidth={6.5}
                    strokeLinejoin="round"
                    paintOrder="stroke"
                  >
                    {sub}
                  </text>
                </g>
              );
            })}
          </g>

          {/* Layer 10: Stable hit targets */}
          <g>
            {moons.map((device, i) => {
              const m0 = ssrFrame.moons[i];
              return (
                <circle
                  key={`hit-${device.id}`}
                  ref={(node) => {
                    if (!moonRefs.current[i])
                      moonRefs.current[i] = emptyMoonRefs();
                    moonRefs.current[i].hitCircle = node;
                  }}
                  cx={m0 ? m0.x : 0}
                  cy={m0 ? m0.y : 0}
                  r={24}
                  fill="transparent"
                  style={{ cursor: "default" }}
                  onPointerEnter={() => {
                    hoveredMoonRef.current = i;
                    updateHud(i, planetHoveredRef.current);
                    if (reducedMotion) renderNowRef.current();
                  }}
                  onPointerLeave={() => {
                    if (hoveredMoonRef.current === i) {
                      hoveredMoonRef.current = null;
                      updateHud(null, planetHoveredRef.current);
                      if (reducedMotion) renderNowRef.current();
                    }
                  }}
                />
              );
            })}
          </g>
        </svg>
      </div>

      {/* Quiet engraved footer bar: live hover telemetry + try-another-key / device density */}
      <figcaption className="suzent-blog-orrery-bar">
        <span style={{ opacity: 0.72, letterSpacing: "0.06em" }}>
          {hudText ??
            `${celestial.kindName.toUpperCase()} · ${sample.fingerprint} · Hover a device or the centerpiece`}
        </span>
        <span style={{ display: "inline-flex", gap: "8px", flexShrink: 0 }}>
          <button
            type="button"
            className="suzent-blog-orrery-btn"
            onClick={handleNextKey}
          >
            Another key ({sampleIdx + 1}/8)
          </button>
          <button
            type="button"
            className="suzent-blog-orrery-btn"
            onClick={handleToggleDevices}
          >
            {deviceCount === 3 ? "Show 6 devices" : "Show 3 devices"}
          </button>
        </span>
      </figcaption>
    </figure>
  );
}
