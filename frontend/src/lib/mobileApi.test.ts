import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  MobileRequestError,
  mobilePairingPayload,
  mobilePairingOrigins,
  mobileRequest,
} from './mobileApi';

const invitation = { pairing_id: 'a'.repeat(32), invitation: 'b'.repeat(43), expires_at: 12345 };

describe('mobile QR payload', () => {
  it('includes the exact invitation and explicit protocol without a durable token', () => {
    expect(JSON.parse(mobilePairingPayload('https://desktop.example:25314/', invitation))).toEqual({
      type: 'suzent.mobile',
      pairing_protocol: 1,
      origin: 'https://desktop.example:25314',
      ...invitation,
    });
  });
  it('carries the relay descriptor so the phone can fall back to it', () => {
    const relay = {
      version: 1,
      url: 'https://relay.example',
      channel: 'c'.repeat(43),
      key: 'k'.repeat(87),
    };
    const payload = JSON.parse(
      mobilePairingPayload('https://desktop.example:25314/', { ...invitation, relay })
    );
    expect(payload.relay).toEqual(relay);
  });
  it.each([
    'file:///etc/passwd',
    'https://user:secret@desktop.example',
    'https://desktop.example/path',
    'https://desktop.example/?token=secret',
    'https://desktop.example/#fragment',
  ])('rejects ambiguous or credential-bearing origin %s', (origin) => {
    expect(() => mobilePairingPayload(origin, invitation)).toThrow();
  });
});

it('includes deduplicated LAN and Tailscale candidates while retaining the legacy origin', () => {
  const payload = JSON.parse(
    mobilePairingPayload('http://192.168.1.2:25314', invitation, [
      'http://192.168.1.2:25314/',
      'http://100.64.1.2:25314',
      'https://desktop.example',
    ])
  );
  expect(payload.origin).toBe('http://192.168.1.2:25314');
  expect(payload.origins).toEqual(['http://100.64.1.2:25314', 'https://desktop.example']);
  expect(() =>
    mobilePairingPayload('https://desktop.example', invitation, [
      'https://user:secret@other.example',
    ])
  ).toThrow();
  expect(() =>
    mobilePairingPayload(
      'https://desktop.example',
      invitation,
      Array.from({ length: 6 }, (_, i) => `https://host${i}.example`)
    )
  ).toThrow();
});

it('collects detected LAN and Tailscale endpoints with the preferred address first', () => {
  expect(
    mobilePairingOrigins('http://192.168.1.2:25314', [
      { label: 'LAN', host: '192.168.1.2', gateway_url: 'ws://192.168.1.2:25314/ws/node' },
      { label: 'Tailscale', host: '100.64.1.2', gateway_url: 'ws://100.64.1.2:25314/ws/node' },
      { label: 'MagicDNS', host: 'desktop.example', gateway_url: 'wss://desktop.example/ws/node' },
    ])
  ).toEqual(['http://192.168.1.2:25314', 'http://100.64.1.2:25314', 'https://desktop.example']);
});

it('keeps the QR sparse by dropping the repeated origin and fractional expiry', () => {
  const payload = JSON.parse(
    mobilePairingPayload('https://desktop.example', { ...invitation, expires_at: 12345.678 }, [
      'https://desktop.example',
    ])
  );
  expect(payload).not.toHaveProperty('origins');
  expect(payload.expires_at).toBe(12345);
});

it('marks phone-confirmed invitations without embedding permissions in the QR', () => {
  const payload = JSON.parse(
    mobilePairingPayload('https://desktop.example', { ...invitation, approval: 'phone' })
  );
  expect(payload.approval).toBe('phone');
  expect(payload).not.toHaveProperty('permissions');
});

it('uses only device-verified HTTPS candidates for local TLS invitations', () => {
  const tls = { version: 1, ca_certificate: 'fixture', fingerprint: 'fixture' };
  const payload = JSON.parse(
    mobilePairingPayload(
      'http://192.168.1.2:25314',
      {
        ...invitation,
        tls,
        origins: ['https://192.168.1.2:25443', 'https://desktop.local:25443'],
      },
      ['http://192.168.1.3:25314']
    )
  );
  expect(payload.pairing_protocol).toBe(3);
  expect(payload.origin).toBe('https://192.168.1.2:25443');
  expect(payload.origins).toEqual(['https://desktop.local:25443']);
  expect(payload.tls_fingerprint).toBe('fixture');
  expect(payload).not.toHaveProperty('tls');
});

describe('mobile requests', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('carries the reason a refused request gives', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Response.json({ error: 'removed', reason: 'revoked' }, { status: 409 }))
    );
    const failure = await mobileRequest('identity/requests/x/decide', {}).catch((e) => e);
    expect(failure).toBeInstanceOf(MobileRequestError);
    expect(failure).toMatchObject({ status: 409, reason: 'revoked' });
  });

  it('has no reason when the body is not JSON', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('down', { status: 502 }))
    );
    const failure = await mobileRequest('devices').catch((e) => e);
    expect(failure).toMatchObject({ status: 502, reason: undefined });
  });
});
