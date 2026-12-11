import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { IdentityDevice, UserIdentity } from '../../lib/api';
import { IdentityStarChart } from './IdentityStarChart';

function makeDevice(index: number, name: string, thisDevice = false): IdentityDevice {
  return {
    device_key: `dev-${index}`,
    fingerprint: `aaaa1111bbbb${String(index).padStart(4, '0')}`,
    name,
    preset: index % 2 === 0 ? 'full' : 'chat',
    can_link: index % 2 === 0,
    added_at: 100 + index * 10,
    hops: thisDevice ? 0 : 1,
    added_by: thisDevice ? null : 'dev-0',
    first: thisDevice,
    this_device: thisDevice,
    platform: null,
  };
}

const sampleIdentity: UserIdentity = {
  user_key: '08011220' + 'ab'.repeat(32),
  fingerprint: '40d86ff441de3bd4',
  version: 1,
  profile: {
    name: 'Suzy',
    avatar: { kind: 'generated', style: 'celestial', version: 1 },
  },
  devices: [makeDevice(0, 'Jessair', true), makeDevice(1, 'MacBook Pro')],
};

describe('IdentityStarChart', () => {
  it('renders the frameless living star chart with device labels and fingerprint metadata', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <IdentityStarChart identity={sampleIdentity} canEdit onRename={() => {}} />
      </I18nProvider>
    );

    expect(html).toContain('data-testid="identity-star-chart"');
    expect(html).toContain('Suzy');
    expect(html).toContain('40d8 6ff4 41de 3bd4');
    expect(html).not.toContain('40D8');
    expect(html).toContain('Jessair');
    expect(html).toContain('MacBook Pro');
    expect(html).not.toContain('more');
  });

  it('shows an overflow badge when devices exceed the 9-moon constellation limit', () => {
    const crowded: UserIdentity = {
      ...sampleIdentity,
      devices: Array.from({ length: 12 }, (_, i) =>
        makeDevice(i, i === 0 ? 'Jessair' : `Device ${i + 1}`, i === 0)
      ),
    };

    const html = renderToStaticMarkup(
      <I18nProvider>
        <IdentityStarChart
          identity={crowded}
          canEdit
          onRename={() => {}}
          onOpenDevices={() => {}}
        />
      </I18nProvider>
    );

    expect(html).toContain('+3 more');
  });

  it('on a touch screen, shows a legend for the core and device states in labels', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <IdentityStarChart
          identity={sampleIdentity}
          canEdit={false}
          onRename={() => {}}
          stageOnly
          onSelectDevice={() => {}}
          deviceStatus={{ 'dev-1': 'offline' }}
        />
      </I18nProvider>
    );

    expect(html).toContain('Your identity is at the center');
    expect(html).toContain('Offline · Chat only');
    expect(html).toContain('This device · Full control');
  });

  it('hides the legend while a device is selected, and keeps it off the desktop', () => {
    const selected = renderToStaticMarkup(
      <I18nProvider>
        <IdentityStarChart
          identity={sampleIdentity}
          canEdit={false}
          onRename={() => {}}
          stageOnly
          onSelectDevice={() => {}}
          selectedDeviceKey="dev-1"
        />
      </I18nProvider>
    );
    const desktop = renderToStaticMarkup(
      <I18nProvider>
        <IdentityStarChart identity={sampleIdentity} canEdit onRename={() => {}} />
      </I18nProvider>
    );

    expect(selected).not.toContain('Your identity is at the center');
    expect(desktop).not.toContain('Your identity is at the center');
  });
});
