import React, { useEffect, useState } from 'react';

import { celestialDigest, celestialSvg } from './celestialAvatar';

interface IdentityAvatarProps {
  userKey: string;
  size?: number;
  className?: string;
  label?: string;
}

/** The generated avatar for a user key, drawn as an inline image. */
export function IdentityAvatar({
  userKey,
  size = 48,
  className = '',
  label,
}: IdentityAvatarProps): React.ReactElement {
  const [src, setSrc] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void celestialDigest(userKey).then((digest) => {
      if (cancelled) return;
      setSrc(`data:image/svg+xml;utf8,${encodeURIComponent(celestialSvg(digest))}`);
    });
    return () => {
      cancelled = true;
    };
  }, [userKey]);

  return (
    <span
      className={`inline-block shrink-0 rounded-full ${className}`}
      style={{ width: size, height: size }}
      role="img"
      aria-label={label}
    >
      {src && <img src={src} alt="" width={size} height={size} className="block" />}
    </span>
  );
}
