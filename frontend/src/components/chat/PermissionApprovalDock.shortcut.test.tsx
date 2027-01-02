import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { AGUIPart } from '../../types/agui';
import { PermissionApprovalDock } from './PermissionApprovalDock';

const effects = vi.hoisted(() => [] as Array<() => void>);

vi.mock('react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react')>();
  const useEffect = (effect: () => void): void => {
    effects.push(effect);
  };
  return { ...actual, useEffect, default: { ...actual, useEffect } };
});

const part = {
  type: 'tool',
  toolCallId: 'call-1',
  toolName: 'run_command',
  args: JSON.stringify({ content: 'npm test' }),
  state: 'approval-requested',
  approvalId: 'approval-1',
  permission: {
    behavior: 'ask',
    reason: 'Needs approval',
    reasonCode: 'test',
    risk: 'medium',
    actions: [{ id: 'allow_once', label: 'Allow', behavior: 'allow', scope: 'once' }],
  },
} as unknown as AGUIPart;

const mac = { userAgent: 'Macintosh; Intel Mac OS X', platform: 'MacIntel', language: 'en' };
const windows = { userAgent: 'Windows NT 10.0', platform: 'Win32', language: 'en' };
const linux = { userAgent: 'X11; Linux x86_64', platform: 'Linux x86_64', language: 'en' };

function setup(
  navigator: typeof mac,
  verification?: { retry?: () => void }
): {
  html: string;
  approves: (keys: { metaKey?: boolean; ctrlKey?: boolean }, tagName?: string) => boolean;
} {
  const listeners: Array<(event: unknown) => void> = [];
  vi.stubGlobal('navigator', navigator);
  vi.stubGlobal('window', {
    addEventListener: (type: string, listener: (event: unknown) => void) => {
      if (type === 'keydown') listeners.push(listener);
    },
    removeEventListener: () => undefined,
  });
  const onDecision = vi.fn();
  const html = renderToStaticMarkup(
    <I18nProvider>
      <PermissionApprovalDock parts={[part]} verification={verification} onDecision={onDecision} />
    </I18nProvider>
  );
  vi.stubGlobal('document', { documentElement: {} });
  effects.forEach((effect) => effect());
  expect(listeners).toHaveLength(verification ? 0 : 1);
  return {
    html,
    approves: (keys, tagName = 'BODY') => {
      onDecision.mockClear();
      listeners[0]({
        key: 'Enter',
        metaKey: false,
        ctrlKey: false,
        target: { tagName },
        preventDefault: () => undefined,
        ...keys,
      });
      return onDecision.mock.calls.length === 1 && onDecision.mock.calls[0][2] === true;
    },
  };
}

describe('approval shortcut', () => {
  beforeEach(() => {
    effects.length = 0;
  });
  afterEach(() => vi.unstubAllGlobals());

  it('shows the cached request without registering approval shortcuts during verification', () => {
    const { html } = setup(mac, {});
    expect(html).toContain('npm test');
    expect(html).toContain('Checking whether approval is still needed');
  });

  it('offers a retry instead of enabling shortcuts when verification fails', () => {
    const { html } = setup(windows, { retry: vi.fn() });
    expect(html).toContain('Could not verify approval status');
    expect(html).toContain('Retry');
  });

  it('accepts and shows ⌘+Enter on a Mac, and still accepts Ctrl+Enter', () => {
    const { html, approves } = setup(mac);
    expect(html).toContain('⌘+Enter');
    expect(html).not.toContain('Ctrl+Enter');
    expect(approves({ metaKey: true })).toBe(true);
    expect(approves({ ctrlKey: true })).toBe(true);
    expect(approves({})).toBe(false);
  });

  it.each([windows, linux])('keeps Ctrl+Enter only on $platform', (navigator) => {
    const { html, approves } = setup(navigator);
    expect(html).toContain('Ctrl+Enter');
    expect(approves({ ctrlKey: true })).toBe(true);
    expect(approves({ metaKey: true })).toBe(false);
  });

  it('does not approve while the user is typing', () => {
    const { approves } = setup(mac);
    expect(approves({ metaKey: true }, 'TEXTAREA')).toBe(false);
  });
});
