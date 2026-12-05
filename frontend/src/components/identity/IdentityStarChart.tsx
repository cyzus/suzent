import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { PencilSquareIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { useAppearancePreferences } from '../../lib/appearancePreferences';
import type { UserIdentity } from '../../lib/api';
import { isImeComposing } from '../../lib/ime';
import { celestialDigest } from './celestialAvatar';
import { celestialLivingMarkup, type CelestialLivingResult } from './celestialLiving';
import {
  CHART_CX,
  CHART_CY,
  CHART_H,
  CHART_W,
  MAX_MOONS,
  ORBITS,
  PLANET_SIZE,
  buildStarChartFrame,
  createStarChartSim,
  settleStarChartSim,
  stepStarChartSim,
  syncMoonCount,
  truncateChartLabel,
  type StarChartRenderFrame,
  type StarChartSimState,
} from './starChartSim';

const MEDALLION_SCALE = (PLANET_SIZE * 1.1) / 128;
const ROMAN_ORBITS = ['I', 'II', 'III'] as const;

interface DustSpec {
  x: number;
  y: number;
  r: number;
  phase: number;
}

/** Scattered dust, deterministic across renders so the sky never flickers. */
const DUST: readonly DustSpec[] = Array.from({ length: 42 }, (_, i) => {
  const x = ((i * 97 + 31) % (CHART_W - 20)) + 10;
  const y = ((i * 53 + 17) % (CHART_H - 20)) + 10;
  return {
    x,
    y,
    r: 0.7 + ((i * 7) % 3) * 0.3,
    phase: (i * 1.37) % (Math.PI * 2),
  };
}).filter(({ x, y }) => (x - CHART_CX) ** 2 / 225 ** 2 + (y - CHART_CY) ** 2 / 106 ** 2 > 1);

const SEAL_TICKS = Array.from({ length: 36 }, (_, i) => {
  const a = (i * 10 * Math.PI) / 180;
  const major = i % 9 === 0;
  const r1 = major ? 59 : 60.5;
  const r2 = major ? 66 : 64.5;
  return {
    major,
    x1: +(Math.cos(a) * r1).toFixed(2),
    y1: +(Math.sin(a) * r1).toFixed(2),
    x2: +(Math.cos(a) * r2).toFixed(2),
    y2: +(Math.sin(a) * r2).toFixed(2),
  };
});

const SEAL_QUAD_ANGLES = [-45, 45, 135, 225] as const;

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
}): React.ReactElement {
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

/** A filled keyhole: the phrase exists only on the user's paper. */
function PhraseMark(): React.ReactElement {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" className="shrink-0">
      <circle cx="12" cy="12" r="11" fill="currentColor" />
      <circle
        cx="12"
        cy="10"
        r="3"
        fill="none"
        stroke="var(--identity-chart-bg)"
        strokeWidth="1.8"
      />
      <line x1="12" y1="13" x2="12" y2="17.5" stroke="var(--identity-chart-bg)" strokeWidth="1.8" />
    </svg>
  );
}

interface MoonDomRefs {
  backGroup: SVGGElement | null;
  backWake: SVGPathElement | null;
  backBody: SVGGElement | null;
  backCompass: SVGCircleElement | null;
  frontGroup: SVGGElement | null;
  frontWake: SVGPathElement | null;
  frontBody: SVGGElement | null;
  frontCompass: SVGCircleElement | null;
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
    backCompass: null,
    frontGroup: null,
    frontWake: null,
    frontBody: null,
    frontCompass: null,
    labelGroup: null,
    nameText: null,
    subText: null,
    hitCircle: null,
  };
}

const STAR_CHART_STYLES = `
.suzent-starchart-spark-a {
  animation: suzentStarSpark 4.6s ease-in-out infinite;
}
.suzent-starchart-spark-b {
  animation: suzentStarSpark 6.4s ease-in-out 1.8s infinite;
}
.suzent-starchart-beacon {
  animation: suzentStarBeacon 4.8s cubic-bezier(0.16, 1, 0.3, 1) infinite;
}
.suzent-cel-spark {
  animation: suzentStarSpark 4.2s ease-in-out infinite;
}
.suzent-cel-star-a {
  animation: suzentCelStarFade 5.2s ease-in-out infinite;
}
.suzent-cel-star-b {
  animation: suzentCelStarFade 6.8s ease-in-out 2.1s infinite;
}
.suzent-cel-librate {
  animation: suzentCelLibrate 7.6s ease-in-out infinite;
}
.suzent-cel-librate-subtle {
  animation: suzentCelLibrateSubtle 6.4s ease-in-out infinite;
}
.suzent-cel-rock {
  animation: suzentCelRock 9.5s ease-in-out infinite;
}
.suzent-cel-sway {
  animation: suzentCelSway 8.4s ease-in-out infinite;
}
.suzent-cel-drift {
  animation: suzentCelDrift 6.2s ease-in-out infinite;
}
.suzent-cel-spin-slow {
  animation: suzentCelSpin 48s linear infinite;
}
.suzent-cel-spin-ccw {
  animation: suzentCelSpinCcw 58s linear infinite;
}
.suzent-cel-spin-glacial {
  animation: suzentCelSpin 76s linear infinite;
}
.suzent-cel-blink {
  animation: suzentCelBlink 6.4s ease-in-out infinite;
}
.suzent-cel-stream {
  animation: suzentCelDash 3.6s linear infinite;
}
.suzent-cel-constellation-pulse {
  animation: suzentCelConstellation 4.8s linear infinite;
}
@keyframes suzentStarSpark {
  0%, 100% { transform: scale(1) rotate(0deg); opacity: 0.92; }
  50% { transform: scale(0.74) rotate(10deg); opacity: 0.44; }
}
@keyframes suzentStarBeacon {
  0% { r: 13.5; opacity: 0.52; stroke-width: 1.3; }
  72%, 100% { r: 27; opacity: 0; stroke-width: 0.45; }
}
@keyframes suzentCelStarFade {
  0%, 100% { opacity: 0.85; }
  50% { opacity: 0.35; }
}
@keyframes suzentCelLibrate {
  0%, 100% { transform: translateX(0px); }
  50% { transform: translateX(2px); }
}
@keyframes suzentCelLibrateSubtle {
  0%, 100% { transform: translateX(0px); }
  50% { transform: translateX(1.2px); }
}
@keyframes suzentCelRock {
  0%, 100% { transform: rotate(-1.8deg); }
  50% { transform: rotate(1.8deg); }
}
@keyframes suzentCelSway {
  0%, 100% { transform: rotate(-2.4deg); }
  50% { transform: rotate(2.4deg); }
}
@keyframes suzentCelDrift {
  0%, 100% { transform: translate(0px, 0px); }
  50% { transform: translate(1.8px, -1.6px); }
}
@keyframes suzentCelSpin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
@keyframes suzentCelSpinCcw {
  from { transform: rotate(360deg); }
  to { transform: rotate(0deg); }
}
@keyframes suzentCelBlink {
  0%, 94%, 100% { transform: scaleY(1); }
  97% { transform: scaleY(0.12); }
}
@keyframes suzentCelDash {
  from { stroke-dashoffset: 0; }
  to { stroke-dashoffset: -15; }
}
@keyframes suzentCelConstellation {
  from { stroke-dashoffset: 154; }
  to { stroke-dashoffset: 0; }
}
.suzent-starchart-reduced *,
:root[data-motion="reduced"] .suzent-starchart-root * {
  animation: none !important;
}
@media (prefers-reduced-motion: reduce) {
  .suzent-starchart-root * {
    animation: none !important;
  }
}
`;

interface IdentityStarChartProps {
  identity: UserIdentity;
  canEdit: boolean;
  onRename: (name: string) => void;
  onOpenDevices?: () => void;
  /** Plays the full unhurried Genesis Ink-Plot ceremony after creating or restoring an identity. */
  justCreated?: boolean;
}

/**
 * The top of the identity page: the user's deterministic celestial avatar as a
 * living engraved medallion, their devices as orbiting 2.5D moons, and beside
 * it who they are and where their recovery phrase is.
 */
export function IdentityStarChart({
  identity,
  canEdit,
  onRename,
  onOpenDevices,
  justCreated = false,
}: IdentityStarChartProps): React.ReactElement {
  const { t } = useI18n();
  const { reducedMotion } = useAppearancePreferences();
  const rawScopeId = useId();
  const scopeId = useMemo(() => `isc${rawScopeId.replace(/[^a-zA-Z0-9]/g, '')}`, [rawScopeId]);

  const [celestial, setCelestial] = useState<CelestialLivingResult | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [hudText, setHudText] = useState<string | null>(null);
  const [displayFingerprint, setDisplayFingerprint] = useState<string | null>(null);

  const formattedFingerprint = useMemo(
    () => identity.fingerprint.match(/.{1,4}/g)?.join(' ') ?? identity.fingerprint,
    [identity.fingerprint]
  );

  const sealHexParts = useMemo(() => {
    const groups = identity.fingerprint.toUpperCase().match(/.{1,4}/g) ?? [];
    return groups.slice(0, 4);
  }, [identity.fingerprint]);

  const moons = useMemo(() => {
    const sorted = [...identity.devices].sort(
      (a, b) => Number(b.this_device) - Number(a.this_device) || a.added_at - b.added_at
    );
    return sorted.slice(0, MAX_MOONS);
  }, [identity.devices]);

  const overflowCount = Math.max(0, identity.devices.length - moons.length);
  const thisDeviceIndex = useMemo(() => moons.findIndex((device) => device.this_device), [moons]);
  const denseConstellation = moons.length >= 4;
  const ultraDenseConstellation = moons.length >= 7;

  useEffect(() => {
    let cancelled = false;
    void celestialDigest(identity.user_key).then((digest) => {
      if (!cancelled) {
        setCelestial(celestialLivingMarkup(digest, scopeId));
      }
    });
    return () => {
      cancelled = true;
    };
  }, [identity.user_key, scopeId]);

  // Brief hex-settle effect on the fingerprint only during a fresh Genesis creation ceremony.
  useEffect(() => {
    if (!justCreated || reducedMotion) {
      setDisplayFingerprint(null);
      return;
    }
    const target = formattedFingerprint;
    const hex = '0123456789abcdef';
    const start = performance.now();
    const duration = 640;
    let raf = 0;

    const step = (now: number): void => {
      const p = Math.min(1, (now - start) / duration);
      if (p >= 1) {
        setDisplayFingerprint(null);
        return;
      }
      let next = '';
      for (let i = 0; i < target.length; i++) {
        if (target[i] === ' ') {
          next += ' ';
        } else if (i / target.length < p) {
          next += target[i];
        } else {
          next += hex[(Math.floor(now / 37) + i * 7) % 16];
        }
      }
      setDisplayFingerprint(next);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [justCreated, reducedMotion, formattedFingerprint]);

  // Direct DOM refs mutated inside requestAnimationFrame so the 60fps loop triggers zero React re-renders.
  const simRef = useRef<StarChartSimState>(
    createStarChartSim(moons.length, { settled: reducedMotion, fastReveal: !justCreated })
  );
  const pointerTargetRef = useRef({ x: 0, y: 0 });
  const hoveredMoonRef = useRef<number | null>(null);
  const planetHoveredRef = useRef(false);
  const fpHoveredRef = useRef(false);
  const stageBoundsRef = useRef<DOMRect | null>(null);
  const renderNowRef = useRef<() => void>(() => {});

  const dustLayerRef = useRef<SVGGElement>(null);
  const dustCircleRefs = useRef<(SVGCircleElement | null)[]>([]);
  const sparklesLayerRef = useRef<SVGGElement>(null);
  const orbitBackRefs = useRef<(SVGPathElement | null)[]>([]);
  const orbitFrontRefs = useRef<(SVGPathElement | null)[]>([]);
  const planetGroupRef = useRef<SVGGElement>(null);
  const sealGroupRef = useRef<SVGGElement>(null);
  const tetherLineRef = useRef<SVGLineElement>(null);
  const tetherPacketRef = useRef<SVGCircleElement>(null);
  const moonRefs = useRef<MoonDomRefs[]>([]);

  // Keep moon ref array & simulation angle count synchronized with device list length.
  while (moonRefs.current.length < moons.length) {
    moonRefs.current.push(emptyMoonRefs());
  }
  if (moonRefs.current.length > moons.length) {
    moonRefs.current.length = moons.length;
  }
  syncMoonCount(simRef.current, moons.length);

  const updateHud = (moonIndex: number | null, planetActive: boolean, fpActive: boolean): void => {
    if (moonIndex !== null && moons[moonIndex]) {
      const device = moons[moonIndex];
      const ring = simRef.current.rings[moonIndex] ?? moonIndex % ORBITS.length;
      const orbitNum = ROMAN_ORBITS[ring];
      const role = device.this_device
        ? `${t('identity.thisDevice')} · ${t(`identity.preset_${device.preset}`)}`
        : t(`identity.preset_${device.preset}`);
      setHudText(`ORBIT ${orbitNum} · ${device.name} · ${role}`);
    } else if (planetActive || fpActive) {
      const kindTag = celestial ? ` · ${celestial.kindName.toUpperCase()}` : '';
      setHudText(`${formattedFingerprint.toUpperCase()}${kindTag}`);
    } else {
      setHudText(null);
    }
  };

  useEffect(() => {
    const applyFrame = (frame: StarChartRenderFrame, runningTime: number): void => {
      if (dustLayerRef.current) {
        dustLayerRef.current.setAttribute(
          'transform',
          `translate(${frame.dustOffsetX.toFixed(2)} ${frame.dustOffsetY.toFixed(2)})`
        );
      }
      for (let i = 0; i < DUST.length; i++) {
        const dot = dustCircleRefs.current[i];
        if (!dot) continue;
        const twinkle = reducedMotion
          ? 0.45
          : 0.28 + 0.22 * (0.5 + 0.5 * Math.sin(runningTime * 1.05 + DUST[i].phase));
        dot.setAttribute('opacity', (twinkle * frame.dustReveal).toFixed(2));
      }
      if (sparklesLayerRef.current) {
        sparklesLayerRef.current.setAttribute(
          'transform',
          `translate(${frame.sparkleOffsetX.toFixed(2)} ${frame.sparkleOffsetY.toFixed(2)})`
        );
      }
      if (planetGroupRef.current) {
        planetGroupRef.current.setAttribute(
          'transform',
          `translate(${frame.planetX.toFixed(2)} ${frame.planetY.toFixed(2)}) scale(${frame.planetScale.toFixed(3)})`
        );
        planetGroupRef.current.setAttribute('opacity', frame.planetOpacity.toFixed(3));
      }
      if (sealGroupRef.current) {
        sealGroupRef.current.setAttribute('opacity', frame.sealOpacity.toFixed(3));
        sealGroupRef.current.setAttribute(
          'transform',
          `scale(${frame.sealScale.toFixed(3)}) rotate(${frame.sealRotationDeg.toFixed(2)})`
        );
      }

      for (let i = 0; i < frame.orbits.length; i++) {
        const orb = frame.orbits[i];
        const backPath = orbitBackRefs.current[i];
        const frontPath = orbitFrontRefs.current[i];
        const dash = orb.focused ? '' : '3 4';
        if (backPath) {
          backPath.setAttribute('d', orb.backPath);
          if (dash) backPath.setAttribute('stroke-dasharray', dash);
          else backPath.removeAttribute('stroke-dasharray');
          backPath.setAttribute('stroke-width', orb.focused ? '1.45' : '0.95');
          backPath.setAttribute('opacity', orb.focused ? '0.68' : orb.dimmed ? '0.18' : '0.42');
        }
        if (frontPath) {
          frontPath.setAttribute('d', orb.frontPath);
          if (dash) frontPath.setAttribute('stroke-dasharray', dash);
          else frontPath.removeAttribute('stroke-dasharray');
          frontPath.setAttribute('stroke-width', orb.focused ? '1.65' : '1.05');
          frontPath.setAttribute('opacity', orb.focused ? '0.95' : orb.dimmed ? '0.3' : '0.8');
        }
      }

      for (let i = 0; i < frame.moons.length; i++) {
        const m = frame.moons[i];
        const refs = moonRefs.current[i];
        if (!refs) continue;
        const bodyTransform = `translate(${m.x.toFixed(1)} ${m.y.toFixed(1)}) scale(${m.scale.toFixed(3)})`;
        const compassTransform = reducedMotion ? '' : `rotate(${(runningTime * 15).toFixed(1)})`;

        if (refs.backGroup) {
          refs.backGroup.style.display = m.isFront ? 'none' : '';
          refs.backGroup.setAttribute('opacity', m.opacity.toFixed(3));
        }
        if (refs.backBody) refs.backBody.setAttribute('transform', bodyTransform);
        if (refs.backWake) {
          refs.backWake.setAttribute('d', m.wakePath);
          refs.backWake.setAttribute('opacity', m.wakeOpacity.toFixed(3));
        }
        if (refs.backCompass && compassTransform) {
          refs.backCompass.setAttribute('transform', compassTransform);
        }

        if (refs.frontGroup) {
          refs.frontGroup.style.display = m.isFront ? '' : 'none';
          refs.frontGroup.setAttribute('opacity', m.opacity.toFixed(3));
        }
        if (refs.frontBody) refs.frontBody.setAttribute('transform', bodyTransform);
        if (refs.frontWake) {
          refs.frontWake.setAttribute('d', m.wakePath);
          refs.frontWake.setAttribute('opacity', m.wakeOpacity.toFixed(3));
        }
        if (refs.frontCompass && compassTransform) {
          refs.frontCompass.setAttribute('transform', compassTransform);
        }

        if (refs.labelGroup) {
          refs.labelGroup.setAttribute('opacity', m.labelOpacity.toFixed(3));
        }
        if (refs.nameText) {
          refs.nameText.setAttribute('x', m.labelX.toFixed(1));
          refs.nameText.setAttribute('y', (m.y - 2).toFixed(1));
          refs.nameText.setAttribute('text-anchor', m.labelFlip ? 'end' : 'start');
        }
        if (refs.subText) {
          refs.subText.setAttribute('x', m.labelX.toFixed(1));
          refs.subText.setAttribute('y', (m.y + 13).toFixed(1));
          refs.subText.setAttribute('text-anchor', m.labelFlip ? 'end' : 'start');
        }
        if (refs.hitCircle) {
          refs.hitCircle.setAttribute('cx', m.x.toFixed(1));
          refs.hitCircle.setAttribute('cy', m.y.toFixed(1));
        }
      }

      if (tetherLineRef.current && tetherPacketRef.current) {
        if (frame.tether.visible) {
          tetherLineRef.current.setAttribute('x1', frame.tether.x1.toFixed(1));
          tetherLineRef.current.setAttribute('y1', frame.tether.y1.toFixed(1));
          tetherLineRef.current.setAttribute('x2', frame.tether.x2.toFixed(1));
          tetherLineRef.current.setAttribute('y2', frame.tether.y2.toFixed(1));
          tetherLineRef.current.setAttribute('opacity', '0.55');
          tetherPacketRef.current.setAttribute('cx', frame.tether.packetX.toFixed(1));
          tetherPacketRef.current.setAttribute('cy', frame.tether.packetY.toFixed(1));
          tetherPacketRef.current.setAttribute('opacity', frame.tether.packetOpacity.toFixed(2));
        } else {
          tetherLineRef.current.setAttribute('opacity', '0');
          tetherPacketRef.current.setAttribute('opacity', '0');
        }
      }
    };

    const currentInput = () => ({
      pointerTargetX: pointerTargetRef.current.x,
      pointerTargetY: pointerTargetRef.current.y,
      hoveredMoonIndex: hoveredMoonRef.current,
      sealEngaged: planetHoveredRef.current || fpHoveredRef.current,
      thisDeviceIndex: thisDeviceIndex >= 0 ? thisDeviceIndex : 0,
    });

    const renderImmediate = () => {
      const frame = buildStarChartFrame(simRef.current, currentInput(), reducedMotion);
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

    const tick = (now: number): void => {
      const dt = last > 0 ? Math.min(0.05, Math.max(0, (now - last) / 1000)) : 0;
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
  }, [reducedMotion, moons.length, thisDeviceIndex]);

  const handleStagePointerMove = (event: React.PointerEvent<HTMLDivElement>): void => {
    if (reducedMotion || event.pointerType !== 'mouse') return;
    const rect = stageBoundsRef.current ?? event.currentTarget.getBoundingClientRect();
    stageBoundsRef.current = rect;
    if (rect.width <= 0 || rect.height <= 0) return;
    pointerTargetRef.current.x = Math.max(
      -1,
      Math.min(1, ((event.clientX - rect.left) / rect.width - 0.5) * 2)
    );
    pointerTargetRef.current.y = Math.max(
      -1,
      Math.min(1, ((event.clientY - rect.top) / rect.height - 0.5) * 2)
    );
  };

  const handleStagePointerLeave = (): void => {
    stageBoundsRef.current = null;
    pointerTargetRef.current.x = 0;
    pointerTargetRef.current.y = 0;
    hoveredMoonRef.current = null;
    planetHoveredRef.current = false;
    updateHud(null, false, fpHoveredRef.current);
    if (reducedMotion) renderNowRef.current();
  };

  const save = (): void => {
    const name = draft.trim();
    setEditing(false);
    if (name && name !== identity.profile.name) onRename(name);
  };

  const renderMoonVisual = (device: (typeof moons)[number], i: number, layer: 'back' | 'front') => {
    const isBack = layer === 'back';
    return (
      <g
        key={`${layer}-${device.device_key}`}
        ref={(node) => {
          if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
          if (isBack) moonRefs.current[i].backGroup = node;
          else moonRefs.current[i].frontGroup = node;
        }}
        style={{ pointerEvents: 'none', display: isBack ? 'none' : undefined }}
      >
        <path
          ref={(node) => {
            if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
            if (isBack) moonRefs.current[i].backWake = node;
            else moonRefs.current[i].frontWake = node;
          }}
          fill="none"
          stroke="currentColor"
          strokeWidth={device.this_device ? 2 : 1.45}
          strokeLinecap="round"
          opacity={0}
        />
        <g
          ref={(node) => {
            if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
            if (isBack) moonRefs.current[i].backBody = node;
            else moonRefs.current[i].frontBody = node;
          }}
        >
          {device.this_device ? (
            <>
              <circle
                cx={0}
                cy={0}
                r={14}
                fill="none"
                stroke="currentColor"
                className="suzent-starchart-beacon"
              />
              <circle
                ref={(node) => {
                  if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
                  if (isBack) moonRefs.current[i].backCompass = node;
                  else moonRefs.current[i].frontCompass = node;
                }}
                cx={0}
                cy={0}
                r={18}
                fill="none"
                stroke="currentColor"
                strokeWidth={1}
                strokeDasharray="4 2.5"
              />
              <circle cx={0} cy={0} r={14} fill="var(--identity-chart-bg)" opacity={0.92} />
              <circle cx={0} cy={0} r={12} fill="#FFE666" stroke="#111111" strokeWidth={2.5} />
            </>
          ) : (
            (() => {
              const r =
                device.preset === 'full'
                  ? ultraDenseConstellation
                    ? 7.4
                    : denseConstellation
                      ? 8.6
                      : 10
                  : ultraDenseConstellation
                    ? 6.4
                    : denseConstellation
                      ? 7.4
                      : 8.5;
              return (
                <>
                  <circle cx={0} cy={0} r={r + 2.4} fill="var(--identity-chart-bg)" opacity={0.9} />
                  <circle
                    cx={0}
                    cy={0}
                    r={r}
                    fill="var(--identity-chart-bg)"
                    stroke="currentColor"
                    strokeWidth={ultraDenseConstellation ? 1.85 : 2.15}
                    strokeDasharray={device.preset === 'full' ? undefined : '3 2'}
                  />
                </>
              );
            })()
          )}
        </g>
      </g>
    );
  };

  return (
    <div
      className={`suzent-starchart-root flex flex-col border-2 border-brutal-black bg-[#FFFDF8] text-brutal-black [--identity-chart-bg:#FFFDF8] dark:border-zinc-500 dark:bg-zinc-800 dark:text-white dark:[--identity-chart-bg:#27272a] md:flex-row md:items-center ${
        reducedMotion ? 'suzent-starchart-reduced' : ''
      }`}
      data-testid="identity-star-chart"
    >
      <style>{STAR_CHART_STYLES}</style>

      <div
        className="relative w-full select-none overflow-hidden md:w-[60%] md:shrink-0"
        onPointerEnter={(event) => {
          stageBoundsRef.current = event.currentTarget.getBoundingClientRect();
        }}
        onPointerMove={handleStagePointerMove}
        onPointerLeave={handleStagePointerLeave}
      >
        <svg
          viewBox={`0 0 ${CHART_W} ${CHART_H}`}
          className="block w-full"
          role="img"
          aria-label={t('identity.chartLabel', {
            name: identity.profile.name,
            count: identity.devices.length,
          })}
        >
          {/* Layer 1: Background star dust (far parallax) */}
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
                opacity={0.45}
              />
            ))}
          </g>

          {/* Layer 2: Far halves of the 3 elliptical orbits (behind central medallion) */}
          <g>
            {ORBITS.map((_, i) => (
              <path
                key={`back-orbit-${i}`}
                ref={(node) => {
                  orbitBackRefs.current[i] = node;
                }}
                fill="none"
                stroke="currentColor"
                strokeWidth={0.95}
                strokeDasharray="3 4"
                opacity={0.42}
              />
            ))}
          </g>

          {/* Layer 3: Device moons currently gliding behind the planet */}
          <g>{moons.map((device, i) => renderMoonVisual(device, i, 'back'))}</g>

          {/* Layer 4: Cryptographic sightline tether (on moon hover) */}
          <g style={{ pointerEvents: 'none' }}>
            <line
              ref={tetherLineRef}
              stroke="currentColor"
              strokeWidth={1.15}
              strokeDasharray="2.5 3"
              opacity={0}
            />
            <circle
              ref={tetherPacketRef}
              r={2.8}
              fill="#FFE666"
              stroke="#111111"
              strokeWidth={1.2}
              opacity={0}
            />
          </g>

          {/* Layer 5: Central Celestial Medallion & Astrolabe Fingerprint Seal */}
          <g
            ref={planetGroupRef}
            transform={`translate(${CHART_CX} ${CHART_CY})`}
            className="cursor-default"
            onPointerEnter={() => {
              planetHoveredRef.current = true;
              updateHud(hoveredMoonRef.current, true, fpHoveredRef.current);
              if (reducedMotion) renderNowRef.current();
            }}
            onPointerLeave={() => {
              planetHoveredRef.current = false;
              updateHud(hoveredMoonRef.current, false, fpHoveredRef.current);
              if (reducedMotion) renderNowRef.current();
            }}
          >
            {/* Unfolding 36-tick Astrolabe Ring with 4-quadrant hex fingerprint */}
            <g ref={sealGroupRef} opacity={0} style={{ pointerEvents: 'none' }}>
              <circle
                cx={0}
                cy={0}
                r={68}
                fill="none"
                stroke="currentColor"
                strokeWidth={0.85}
                strokeDasharray="2 3"
                opacity={0.55}
              />
              {SEAL_TICKS.map((tick, idx) => (
                <line
                  key={idx}
                  x1={tick.x1}
                  y1={tick.y1}
                  x2={tick.x2}
                  y2={tick.y2}
                  stroke="currentColor"
                  strokeWidth={tick.major ? 1.4 : 0.75}
                  opacity={tick.major ? 0.85 : 0.45}
                />
              ))}
              {sealHexParts.map((part, idx) => {
                const rad = (SEAL_QUAD_ANGLES[idx] * Math.PI) / 180;
                const tx = Math.cos(rad) * 77;
                const ty = Math.sin(rad) * 77 + 3;
                return (
                  <text
                    key={`${part}-${idx}`}
                    x={tx.toFixed(1)}
                    y={ty.toFixed(1)}
                    textAnchor="middle"
                    fontSize={8.5}
                    fontWeight={700}
                    letterSpacing="0.08em"
                    className="font-mono"
                    fill="currentColor"
                    stroke="var(--identity-chart-bg)"
                    strokeWidth={3.5}
                    paintOrder="stroke"
                  >
                    {part}
                  </text>
                );
              })}
            </g>

            {/* Invisible circular hit disc so hovering open space around frameless bodies keeps the seal engaged */}
            <circle cx={0} cy={0} r={54} fill="transparent" />

            {/* Living inline celestial body floating frameless in the star chart sky */}
            {celestial ? (
              <g
                data-celestial-kind={celestial.kindName}
                transform={`scale(${MEDALLION_SCALE}) translate(-64 -64)`}
                dangerouslySetInnerHTML={{ __html: celestial.innerMarkup }}
              />
            ) : (
              <circle
                cx={0}
                cy={0}
                r={36}
                fill="none"
                stroke="currentColor"
                strokeWidth={1.5}
                strokeDasharray="3 4"
                opacity={0.25}
              />
            )}
          </g>

          {/* Layer 6: Near halves of the 3 elliptical orbits */}
          <g style={{ pointerEvents: 'none' }}>
            {ORBITS.map((_, i) => (
              <path
                key={`front-orbit-${i}`}
                ref={(node) => {
                  orbitFrontRefs.current[i] = node;
                }}
                fill="none"
                stroke="currentColor"
                strokeWidth={1.05}
                strokeDasharray="3 4"
                opacity={0.8}
              />
            ))}
          </g>

          {/* Layer 7: Device moons currently gliding in front of the planet */}
          <g>{moons.map((device, i) => renderMoonVisual(device, i, 'front'))}</g>

          {/* Layer 8: Foreground sparkles (near parallax) */}
          <g ref={sparklesLayerRef} style={{ pointerEvents: 'none' }}>
            <Sparkle x={470} y={40} s={6} className="suzent-starchart-spark-a" />
            <Sparkle x={40} y={262} s={5} className="suzent-starchart-spark-b" />
            <Sparkle x={106} y={48} s={3.2} opacity={0.55} className="suzent-starchart-spark-b" />
          </g>

          {/* Layer 9: Crisp device labels */}
          <g style={{ pointerEvents: 'none' }}>
            {moons.map((device, i) => {
              const sub = device.this_device
                ? `${t('identity.thisDevice')} · ${t(`identity.preset_${device.preset}`)}`
                : t(`identity.preset_${device.preset}`);
              return (
                <g
                  key={`label-${device.device_key}`}
                  ref={(node) => {
                    if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
                    moonRefs.current[i].labelGroup = node;
                  }}
                >
                  <text
                    ref={(node) => {
                      if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
                      moonRefs.current[i].nameText = node;
                    }}
                    fontSize={13}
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
                      if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
                      moonRefs.current[i].subText = node;
                    }}
                    fontSize={10.5}
                    fill="currentColor"
                    fillOpacity={0.7}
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

          {/* Layer 10: Stable hit targets (never toggled on depth swap, preventing hover flicker) */}
          <g>
            {moons.map((device, i) => (
              <circle
                key={`hit-${device.device_key}`}
                ref={(node) => {
                  if (!moonRefs.current[i]) moonRefs.current[i] = emptyMoonRefs();
                  moonRefs.current[i].hitCircle = node;
                }}
                r={24}
                fill="transparent"
                className={onOpenDevices ? 'cursor-pointer' : 'cursor-default'}
                onPointerEnter={() => {
                  hoveredMoonRef.current = i;
                  updateHud(i, planetHoveredRef.current, fpHoveredRef.current);
                  if (reducedMotion) renderNowRef.current();
                }}
                onPointerLeave={() => {
                  if (hoveredMoonRef.current === i) {
                    hoveredMoonRef.current = null;
                    updateHud(null, planetHoveredRef.current, fpHoveredRef.current);
                    if (reducedMotion) renderNowRef.current();
                  }
                }}
                onClick={() => {
                  if (onOpenDevices) onOpenDevices();
                }}
              />
            ))}
          </g>
        </svg>

        {/* Quiet engraved telemetry readout (only appears on hover) */}
        <div
          aria-hidden="true"
          className={`pointer-events-none absolute bottom-2 left-3 max-w-[75%] truncate font-mono text-[9.5px] uppercase tracking-wider transition-all duration-300 ${
            hudText ? 'translate-y-0 opacity-60' : 'translate-y-0.5 opacity-0'
          }`}
        >
          {hudText ?? ''}
        </div>

        {overflowCount > 0 &&
          (onOpenDevices ? (
            <button
              type="button"
              onClick={onOpenDevices}
              className="absolute bottom-2 right-2.5 border border-brutal-black bg-[var(--identity-chart-bg)] px-1.5 py-0.5 font-mono text-[10px] font-bold tracking-tight transition-colors hover:bg-brutal-yellow hover:text-brutal-black dark:border-zinc-500"
            >
              {t('identity.moreDevices', { count: overflowCount })}
            </button>
          ) : (
            <span className="pointer-events-none absolute bottom-2 right-2.5 border border-brutal-black bg-[var(--identity-chart-bg)] px-1.5 py-0.5 font-mono text-[10px] font-bold tracking-tight dark:border-zinc-500">
              {t('identity.moreDevices', { count: overflowCount })}
            </span>
          ))}
      </div>

      <div className="min-w-0 space-y-4 border-t-2 border-brutal-black p-5 dark:border-zinc-500 md:flex-1 md:border-l-0 md:border-t-0 md:py-6 md:pl-2 md:pr-6">
        <div>
          {editing ? (
            <input
              autoFocus
              value={draft}
              maxLength={64}
              onChange={(event) => setDraft(event.target.value)}
              onBlur={save}
              onKeyDown={(event) => {
                if (isImeComposing(event)) return;
                if (event.key === 'Enter') save();
                if (event.key === 'Escape') setEditing(false);
              }}
              className="w-full border-2 border-brutal-black bg-white px-2 py-1 text-xl font-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-900"
              aria-label={t('identity.name')}
            />
          ) : (
            <div className="flex items-center gap-1">
              <span className="truncate text-2xl font-black">{identity.profile.name}</span>
              {canEdit && (
                <button
                  type="button"
                  className="p-1 opacity-50 hover:opacity-100"
                  onClick={() => {
                    setDraft(identity.profile.name);
                    setEditing(true);
                  }}
                  aria-label={t('identity.rename')}
                  title={t('identity.rename')}
                >
                  <PencilSquareIcon className="h-4 w-4 stroke-2" />
                </button>
              )}
            </div>
          )}
          <div
            className="mt-1 inline-block cursor-default rounded-sm px-1 -mx-1 font-mono text-xs opacity-60 transition-opacity hover:opacity-100"
            title={t('identity.fingerprint')}
            onPointerEnter={() => {
              fpHoveredRef.current = true;
              updateHud(hoveredMoonRef.current, planetHoveredRef.current, true);
              if (reducedMotion) renderNowRef.current();
            }}
            onPointerLeave={() => {
              fpHoveredRef.current = false;
              updateHud(hoveredMoonRef.current, planetHoveredRef.current, false);
              if (reducedMotion) renderNowRef.current();
            }}
          >
            {displayFingerprint ?? formattedFingerprint}
          </div>
        </div>

        <div className="space-y-3 border-t border-neutral-300 pt-4 dark:border-zinc-600">
          <div className="flex items-center gap-3">
            <PhraseMark />
            <div className="min-w-0">
              <div className="text-sm font-bold">{t('identity.phraseTitle')}</div>
              <div className="text-xs opacity-60">{t('identity.phraseOffline')}</div>
            </div>
          </div>
          <div
            className="flex items-center gap-3"
            onPointerEnter={() => {
              if (!reducedMotion) simRef.current.devicesPulse = 1;
            }}
          >
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brutal-black text-[11px] font-black text-white dark:bg-white dark:text-brutal-black">
              {identity.devices.length}
            </span>
            <div className="min-w-0">
              <div className="text-sm font-bold">{t('identity.devicesLabel')}</div>
              {onOpenDevices && (
                <button
                  type="button"
                  onClick={onOpenDevices}
                  className="text-xs underline opacity-60 hover:opacity-100"
                >
                  {t('identity.manageDevices')}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
