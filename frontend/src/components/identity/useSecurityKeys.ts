import { useCallback, useEffect, useRef, useState } from 'react';

import { fetchSecurityKeys, type SecurityKeyInfo } from '../../lib/api';

const POLL_MS = 3000;

export interface SecurityKeys {
  /** null until the first answer. */
  available: boolean | null;
  keys: SecurityKeyInfo[];
  refresh: () => Promise<void>;
}

/** The plugged-in YubiKeys, checked again every few seconds while `watch` is on. */
export function useSecurityKeys(watch: boolean): SecurityKeys {
  const [available, setAvailable] = useState<boolean | null>(null);
  const [keys, setKeys] = useState<SecurityKeyInfo[]>([]);
  const inFlight = useRef(false);

  const refresh = useCallback(async (): Promise<void> => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const result = await fetchSecurityKeys();
      setAvailable(result.available);
      setKeys(result.keys);
    } catch {
      setAvailable((value) => value ?? false);
    } finally {
      inFlight.current = false;
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!watch || available === false) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [watch, available, refresh]);

  return { available, keys, refresh };
}

/** A key fingerprint in groups of four, as the identity page shows it. */
export function groupFingerprint(fingerprint: string): string {
  return fingerprint.match(/.{1,4}/g)?.join(' ') ?? fingerprint;
}
