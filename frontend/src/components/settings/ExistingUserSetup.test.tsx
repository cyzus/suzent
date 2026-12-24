import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { IdentityState } from '../../lib/api';
import { IdentityForm } from '../identity/IdentityForm';
import { ExistingUserSetup } from './ExistingUserSetup';

const device = { key: 'k', fingerprint: 'f', name: 'Laptop' };

function renderExisting(identityState: IdentityState | null): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <ExistingUserSetup
        identityState={identityState}
        onIdentity={vi.fn()}
        onBack={vi.fn()}
        onContinue={vi.fn()}
      />
    </I18nProvider>
  );
}

function renderForm(only?: 'create' | 'phrase'): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <IdentityForm
        only={only}
        suggestedDeviceName="Laptop"
        onCreated={vi.fn()}
        onJoinInstead={vi.fn()}
        onBack={only && vi.fn()}
        backLabel={only && 'Later'}
      />
    </I18nProvider>
  );
}

describe('ExistingUserSetup', () => {
  it('offers the ways into an existing identity', () => {
    const html = renderExisting({ device, identity: null });
    expect(html).toContain('Join from another computer');
    expect(html).toContain('Use my recovery phrase');
    expect(html).toContain('Choose memory vault folder');
  });

  it('offers only the memory vault where identities cannot be changed', () => {
    const html = renderExisting(null);
    expect(html).not.toContain('Join from another computer');
    expect(html).toContain('Choose memory vault folder');
  });

  it('confirms the identity once this computer belongs to one', () => {
    const html = renderExisting({
      device,
      identity: {
        user_key: 'u',
        fingerprint: 'f',
        version: 1,
        profile: { name: 'Suzy', avatar: { kind: 'generated', style: 'celestial', version: 1 } },
        devices: [],
      },
    });
    expect(html).toContain('This computer now belongs to Suzy.');
    expect(html).not.toContain('Use my recovery phrase');
  });
});

describe('IdentityForm', () => {
  it('keeps every way in on the settings page', () => {
    const html = renderForm();
    expect(html).toContain('I already have a recovery phrase');
    expect(html).toContain('Join from another device');
  });

  it('asks only for names, and can be skipped, when creating in setup', () => {
    const html = renderForm('create');
    expect(html).toContain('Create my identity');
    expect(html).toContain('value="Laptop"');
    expect(html).toContain('Later');
    expect(html).not.toContain('I already have a recovery phrase');
  });

  it('opens on the phrase when restoring in setup', () => {
    const html = renderForm('phrase');
    expect(html).toContain('24 words, separated by spaces');
    expect(html).not.toContain('Start a new identity instead');
  });
});
