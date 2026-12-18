import { getApiBase, type PairingAddress } from './api';

export interface MobilePermissions {
  chat_ids: string[];
  all_chats: boolean;
  create_chats: boolean;
  manage_chats?: boolean;
  send: boolean;
  stop: boolean;
  approve_tools?: boolean;
}
export interface MobileDevice {
  device_id: string;
  display_name: string;
  /** Set on the desktop; when present it is shown instead of the phone's reported name. */
  custom_name?: string | null;
  platform: 'ios' | 'android';
  /** Seconds since the epoch when the phone was last paired. */
  approved_at: number;
  permissions: MobilePermissions;
  /** Set once the phone is one of the user's devices in the identity. */
  device_key?: string | null;
}
/** An already paired phone asking to join the user's identity. */
export interface MobileJoinRequest {
  device_id: string;
  name: string;
  platform: 'ios' | 'android';
  preset: 'full' | 'chat' | 'read';
  fingerprint: string;
  expires_at: number;
}
export interface MobilePending {
  pairing_id: string;
  display_name: string;
  platform: 'ios' | 'android';
  expires_at: number;
}
/** How a phone reaches this desktop through the user's relay, end-to-end encrypted. */
export interface MobileRelay {
  version: number;
  url: string;
  channel: string;
  key: string;
}
export interface MobileInvitation {
  tls?: { version: number; ca_certificate: string; fingerprint: string };
  relay?: MobileRelay;
  origins?: string[];
  approval?: 'phone';
  pairing_id: string;
  invitation: string;
  expires_at: number;
}
/** A refused mobile request, with the reason the backend gave, if any. */
export class MobileRequestError extends Error {
  constructor(
    readonly status: number,
    readonly reason?: string
  ) {
    super(`HTTP ${status}`);
  }
}

export async function mobileRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${getApiBase()}/mobile/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  });
  if (!response.ok) {
    const detail: unknown = await response.json().catch(() => null);
    const reason =
      detail &&
      typeof detail === 'object' &&
      'reason' in detail &&
      typeof detail.reason === 'string'
        ? detail.reason
        : undefined;
    throw new MobileRequestError(response.status, reason);
  }
  return response.json() as Promise<T>;
}

function pairingOrigin(origin: string): string {
  const url = new URL(origin);
  if (
    !['http:', 'https:'].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    url.pathname !== '/'
  )
    throw new Error('Invalid backend origin');
  return url.origin;
}

export function mobilePairingOrigins(origin: string, addresses: PairingAddress[] = []): string[] {
  return [
    ...new Set([
      pairingOrigin(origin),
      ...addresses.map((address) => {
        const url = new URL(address.gateway_url);
        if (
          !['ws:', 'wss:'].includes(url.protocol) ||
          url.username ||
          url.password ||
          url.search ||
          url.hash
        )
          throw new Error('Invalid discovery address');
        return `${url.protocol === 'wss:' ? 'https:' : 'http:'}//${url.host}`;
      }),
    ]),
  ].slice(0, 6);
}

export function mobilePairingPayload(
  origin: string,
  invitation: MobileInvitation,
  origins: string[] = []
): string {
  if (invitation.tls && !invitation.origins?.length)
    throw new Error('Missing secure backend addresses');
  const primary = pairingOrigin(invitation.tls ? invitation.origins![0] : origin);
  const candidates = [
    ...new Set([primary, ...(invitation.tls ? invitation.origins! : origins).map(pairingOrigin)]),
  ];
  if (candidates.length > 6) throw new Error('Too many backend addresses');
  if (invitation.tls && candidates.some((candidate) => new URL(candidate).protocol !== 'https:'))
    throw new Error('Device trust requires HTTPS');
  // Phones merge `origin` into `origins`, so repeating it only makes the QR denser.
  // Protocol 3 carries only the CA fingerprint; phones read the CA from the TLS handshake.
  const { origins: _origins, tls, expires_at, ...rest } = invitation;
  const value = JSON.stringify({
    type: 'suzent.mobile',
    pairing_protocol: tls ? 3 : 1,
    origin: primary,
    ...(candidates.length > 1 ? { origins: candidates.slice(1) } : {}),
    ...rest,
    ...(tls ? { tls_fingerprint: tls.fingerprint } : {}),
    expires_at: Math.floor(expires_at),
  });
  if (new TextEncoder().encode(value).length > 4096)
    throw new Error('Pairing invitation too large');
  return value;
}

export async function cancelMobileInvitation(pairingId: string): Promise<void> {
  const response = await fetch(
    `${getApiBase()}/mobile/pairing/${encodeURIComponent(pairingId)}/cancel`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
      keepalive: true,
    }
  );
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
}
