import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { IdentityDevice, UserIdentity } from '../../lib/api';
import { PostQuantumCard } from './PostQuantumCard';

function device(name: string, extra: Partial<IdentityDevice> = {}): IdentityDevice {
  return {
    device_key: '08011220' + name.charCodeAt(0).toString(16).padStart(2, '0').repeat(32),
    fingerprint: '0123456789abcdef',
    name,
    preset: 'full',
    can_link: true,
    added_at: 0,
    hops: 1,
    added_by: null,
    first: false,
    this_device: false,
    platform: null,
    ...extra,
  };
}

function identity(extra: Partial<UserIdentity>): UserIdentity {
  return {
    user_key: '08011220' + '00'.repeat(32),
    fingerprint: 'c54de32f95da569b',
    version: 3,
    profile: { name: 'Suzy', avatar: { kind: 'generated', style: 'celestial', version: 1 } },
    devices: [device('Laptop'), device('Old iPhone', { can_link: false, platform: 'ios' })],
    ...extra,
  };
}

function render(value: UserIdentity): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <PostQuantumCard identity={value} onUpgraded={() => {}} onRefreshed={() => {}} />
    </I18nProvider>
  );
}

describe('PostQuantumCard', () => {
  it('names the devices to update before an upgrade can start', () => {
    const html = render(
      identity({ post_quantum: false, upgrade: { blocked: ['Work PC'], classical: [] } })
    );
    expect(html).toContain('Update Suzent on these devices and open it once');
    expect(html).toContain('Work PC');
    expect(html).not.toContain('>Upgrade<');
  });

  it('shows the devices that will stay classic once upgraded', () => {
    const html = render(
      identity({
        post_quantum: true,
        devices: [
          device('Laptop'),
          device('Old iPhone', { can_link: false, platform: 'ios', classical_only: true }),
        ],
      })
    );
    expect(html).toContain('Your identity is post-quantum.');
    expect(html).toContain('Classic signatures only: Old iPhone.');
  });
});
