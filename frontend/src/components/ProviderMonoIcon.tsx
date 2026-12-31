import React from 'react';
import {
  getProviderInitials,
  getProviderVisual,
  normalizeProviderId,
  normalizeProviderLogoUrl,
} from '../lib/providerVisuals';

function isSvgAssetUrl(url: string): boolean {
  return /\.svg(?:$|\?)/i.test(url) || url.startsWith('data:image/svg+xml');
}

export interface ProviderMonoIconProps {
  providerId: string;
  size?: 'xs' | 'sm' | 'md';
  labelFallback?: string;
}

export const ProviderMonoIcon: React.FC<ProviderMonoIconProps> = ({
  providerId,
  size = 'md',
  labelFallback,
}) => {
  const normalized = normalizeProviderId(providerId);
  const visual = getProviderVisual(normalized);
  const logoUrl = normalizeProviderLogoUrl(visual?.logoUrl);
  const dimClass = size === 'xs' ? 'w-3 h-3' : size === 'sm' ? 'w-3.5 h-3.5' : 'w-4 h-4';

  if (logoUrl && isSvgAssetUrl(logoUrl)) {
    return (
      <span
        aria-hidden="true"
        className={`${dimClass} shrink-0 bg-current inline-block`}
        style={{
          WebkitMaskImage: `url("${logoUrl}")`,
          maskImage: `url("${logoUrl}")`,
          WebkitMaskRepeat: 'no-repeat',
          maskRepeat: 'no-repeat',
          WebkitMaskPosition: 'center',
          maskPosition: 'center',
          WebkitMaskSize: 'contain',
          maskSize: 'contain',
        }}
      />
    );
  }

  if (logoUrl) {
    return (
      <img
        src={logoUrl}
        alt=""
        aria-hidden="true"
        className={`${dimClass} shrink-0 object-contain grayscale contrast-125`}
      />
    );
  }

  const label = visual?.label ?? labelFallback ?? (providerId || '?');
  return (
    <span
      aria-hidden="true"
      className={`font-mono font-bold tracking-tight leading-none ${
        size === 'xs' ? 'text-[7px]' : size === 'sm' ? 'text-[8px]' : 'text-[10px]'
      }`}
    >
      {getProviderInitials(label)}
    </span>
  );
};
