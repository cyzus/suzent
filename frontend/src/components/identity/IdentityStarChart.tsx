import React, { useEffect, useState } from 'react';
import { PencilSquareIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import type { UserIdentity } from '../../lib/api';
import { isImeComposing } from '../../lib/ime';
import { celestialDigest, celestialSvg } from './celestialAvatar';

const W = 520;
const H = 300;
const CX = 250;
const CY = 150;
const TILT = -12;
const PLANET = 116;
const ORBITS: [number, number][] = [
  [112, 50],
  [160, 72],
  [208, 94],
];
const MAX_MOONS = 6;

function onOrbit(ring: number, degrees: number): [number, number] {
  const [rx, ry] = ORBITS[ring];
  const a = (degrees * Math.PI) / 180;
  const t = (TILT * Math.PI) / 180;
  const x = rx * Math.cos(a);
  const y = ry * Math.sin(a);
  return [CX + x * Math.cos(t) - y * Math.sin(t), CY + x * Math.sin(t) + y * Math.cos(t)];
}

/** Scattered dust, the same on every render so the sky does not flicker. */
const DUST = Array.from({ length: 40 }, (_, i): [number, number, number] => {
  const x = (i * 97 + 31) % (W - 20);
  const y = (i * 53 + 17) % (H - 20);
  return [x + 10, y + 10, 0.7 + ((i * 7) % 3) * 0.3];
}).filter(([x, y]) => (x - CX) ** 2 / 230 ** 2 + (y - CY) ** 2 / 110 ** 2 > 1);

function Sparkle({ x, y, s }: { x: number; y: number; s: number }): React.ReactElement {
  const a = s * 0.22;
  return (
    <path
      d={`M${x} ${y - s} L${x + a} ${y - a} L${x + s} ${y} L${x + a} ${y + a} L${x} ${y + s} L${x - a} ${y + a} L${x - s} ${y} L${x - a} ${y - a} Z`}
      fill="currentColor"
    />
  );
}

function PhraseMark({ kept }: { kept: boolean }): React.ReactElement {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" className="shrink-0">
      <circle
        cx="12"
        cy="12"
        r="10.5"
        fill={kept ? 'none' : 'currentColor'}
        stroke="currentColor"
        strokeWidth="2"
        strokeDasharray={kept ? '3 2.5' : undefined}
      />
      <circle
        cx="12"
        cy="10"
        r="3"
        fill="none"
        stroke={kept ? 'currentColor' : 'var(--identity-chart-bg)'}
        strokeWidth="1.8"
      />
      <line
        x1="12"
        y1="13"
        x2="12"
        y2="17.5"
        stroke={kept ? 'currentColor' : 'var(--identity-chart-bg)'}
        strokeWidth="1.8"
      />
    </svg>
  );
}

interface IdentityStarChartProps {
  identity: UserIdentity;
  canEdit: boolean;
  onRename: (name: string) => void;
  onOpenDevices?: () => void;
}

/**
 * The top of the identity page: the user's avatar as a planet, their devices
 * as its moons, and beside it who they are and where their recovery phrase is.
 */
export function IdentityStarChart({
  identity,
  canEdit,
  onRename,
  onOpenDevices,
}: IdentityStarChartProps): React.ReactElement {
  const { t } = useI18n();
  const [planet, setPlanet] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');

  useEffect(() => {
    let cancelled = false;
    void celestialDigest(identity.user_key).then((digest) => {
      if (!cancelled) {
        setPlanet(`data:image/svg+xml;utf8,${encodeURIComponent(celestialSvg(digest))}`);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [identity.user_key]);

  const devices = [...identity.devices].sort(
    (a, b) => Number(b.this_device) - Number(a.this_device) || a.added_at - b.added_at
  );
  const moons = devices.slice(0, MAX_MOONS);

  const save = (): void => {
    const name = draft.trim();
    setEditing(false);
    if (name && name !== identity.profile.name) onRename(name);
  };

  return (
    <div
      className="flex flex-col border-2 border-brutal-black bg-[#FFFDF8] text-brutal-black [--identity-chart-bg:#FFFDF8] dark:border-zinc-500 dark:bg-zinc-800 dark:text-white dark:[--identity-chart-bg:#27272a] md:flex-row md:items-center"
      data-testid="identity-star-chart"
    >
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="block w-full md:w-[60%]"
        role="img"
        aria-label={t('identity.chartLabel', {
          name: identity.profile.name,
          count: identity.devices.length,
        })}
      >
        {DUST.map(([x, y, r], i) => (
          <circle key={i} cx={x} cy={y} r={r} fill="currentColor" opacity={0.45} />
        ))}
        <Sparkle x={470} y={40} s={6} />
        <Sparkle x={40} y={262} s={5} />
        {ORBITS.map(([rx, ry], i) => (
          <ellipse
            key={i}
            cx={CX}
            cy={CY}
            rx={rx}
            ry={ry}
            fill="none"
            stroke="currentColor"
            strokeWidth={1}
            strokeDasharray="3 4"
            opacity={0.8}
            transform={`rotate(${TILT} ${CX} ${CY})`}
          />
        ))}
        {planet && (
          <image
            href={planet}
            x={CX - PLANET / 2}
            y={CY - PLANET / 2}
            width={PLANET}
            height={PLANET}
          />
        )}
        {moons.map((device, i) => {
          const [x, y] = onOrbit(i % ORBITS.length, -35 + i * 137);
          const flip = x > W - 120;
          const lx = flip ? x - 20 : x + 20;
          const sub = device.this_device
            ? `${t('identity.thisDevice')} · ${t(`identity.preset_${device.preset}`)}`
            : t(`identity.preset_${device.preset}`);
          return (
            <g key={device.device_key}>
              {device.this_device ? (
                <>
                  <circle cx={x} cy={y} r={18} fill="none" stroke="currentColor" strokeWidth={1} />
                  <circle cx={x} cy={y} r={12} fill="#FFE666" stroke="#111111" strokeWidth={2.5} />
                </>
              ) : (
                <circle
                  cx={x}
                  cy={y}
                  r={device.preset === 'full' ? 10 : 8.5}
                  fill="var(--identity-chart-bg)"
                  stroke="currentColor"
                  strokeWidth={2.2}
                  strokeDasharray={device.preset === 'full' ? undefined : '3 2'}
                />
              )}
              <text
                x={lx}
                y={y - 2}
                textAnchor={flip ? 'end' : 'start'}
                fontSize={13}
                fontWeight={700}
                fill="currentColor"
                stroke="var(--identity-chart-bg)"
                strokeWidth={4}
                paintOrder="stroke"
              >
                {device.name}
              </text>
              <text
                x={lx}
                y={y + 13}
                textAnchor={flip ? 'end' : 'start'}
                fontSize={10.5}
                fill="currentColor"
                fillOpacity={0.6}
                stroke="var(--identity-chart-bg)"
                strokeWidth={4}
                paintOrder="stroke"
              >
                {sub}
              </text>
            </g>
          );
        })}
      </svg>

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
          <div className="mt-1 font-mono text-xs opacity-60" title={t('identity.fingerprint')}>
            {identity.fingerprint.match(/.{1,4}/g)?.join(' ')}
          </div>
        </div>

        <div className="space-y-3 border-t border-neutral-300 pt-4 dark:border-zinc-600">
          <div className="flex items-center gap-3">
            <PhraseMark kept={identity.has_phrase} />
            <div className="min-w-0">
              <div className="text-sm font-bold">{t('identity.phraseTitle')}</div>
              <div className="text-xs opacity-60">
                {identity.has_phrase ? t('identity.phraseOnComputer') : t('identity.phraseOffline')}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-3">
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
