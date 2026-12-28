import React, { useMemo } from 'react';
import { isDarkMonochromeIcon } from '../../lib/pluginIcon';

/** A plugin's own icon; near-black marks turn light in dark mode so they stay visible. */
export function PluginLogo({
  src,
  className = 'h-5 w-5',
}: {
  src: string;
  className?: string;
}): React.ReactElement {
  const invert = useMemo(() => isDarkMonochromeIcon(src), [src]);
  return (
    <img
      src={src}
      alt=""
      aria-hidden="true"
      className={`${className} shrink-0 object-contain ${invert ? 'dark:invert' : ''}`}
    />
  );
}
