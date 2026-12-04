import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { I18nProvider, setStoredLocale } from '../i18n';
import type { MigrationNotice } from '../lib/desktop';

const hooks = vi.hoisted(() => ({
  useRealHooks: true,
  stateValue: null as MigrationNotice | null,
  setState: vi.fn((next: MigrationNotice | null) => {
    hooks.stateValue = next;
  }),
  effects: [] as Array<() => void | (() => void)>,
}));

vi.mock('react', async (original) => {
  const actual = await original<typeof import('react')>();
  return {
    ...actual,
    useState: (initial: unknown) => {
      if (hooks.useRealHooks) return actual.useState(initial);
      return [hooks.stateValue, hooks.setState];
    },
    useEffect: (effect: () => void | (() => void), deps?: React.DependencyList) => {
      if (hooks.useRealHooks) return actual.useEffect(effect, deps);
      hooks.effects.push(effect);
    },
  };
});

import {
  MigrationNoticeBanner,
  MigrationNoticeCard,
  type MigrationNoticeCardProps,
} from './MigrationNoticeBanner';

function createMemoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key: string) {
      return store.get(key) ?? null;
    },
    key(index: number) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key: string) {
      store.delete(key);
    },
    setItem(key: string, value: string) {
      store.set(key, value);
    },
  };
}

function findElements(
  node: React.ReactNode,
  predicate: (el: React.ReactElement<Record<string, unknown>>) => boolean
): React.ReactElement<Record<string, unknown>>[] {
  const found: React.ReactElement<Record<string, unknown>>[] = [];
  const visit = (current: React.ReactNode): void => {
    if (Array.isArray(current)) {
      current.forEach(visit);
      return;
    }
    if (!React.isValidElement<Record<string, unknown>>(current)) return;
    if (predicate(current)) found.push(current);
    if (current.props && 'children' in current.props) {
      visit(current.props.children as React.ReactNode);
    }
  };
  visit(node);
  return found;
}

const BASE_NOTICE: MigrationNotice = {
  schema: 1,
  old_root: '/Users/suzy/suzent',
  target_tag: 'v0.29.2',
  migrated_at: '2026-12-01T12:00:00Z',
  warnings: [],
};

function renderCard(props: MigrationNoticeCardProps, locale: 'en' | 'zh-CN' = 'en'): string {
  hooks.useRealHooks = true;
  setStoredLocale(locale);
  return renderToStaticMarkup(
    <I18nProvider>
      <MigrationNoticeCard {...props} />
    </I18nProvider>
  );
}

describe('MigrationNoticeCard', () => {
  beforeEach(() => {
    hooks.useRealHooks = true;
    vi.stubGlobal('localStorage', createMemoryStorage());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders upgrade details and old directory without warning controls when warnings are empty', () => {
    const html = renderCard(
      {
        notice: BASE_NOTICE,
        onDismiss: vi.fn(),
        onOpenSettings: vi.fn(),
      },
      'en'
    );

    expect(html).toContain('Upgraded to the desktop app');
    expect(html).toContain('v0.29.2');
    expect(html).toContain('/Users/suzy/suzent');
    expect(html).toContain('remove the old source folder');
    expect(html).not.toContain('keep it until the warnings below are resolved');
    expect(html).toContain('Copy old folder path');
    expect(html).toContain('Got it');
    expect(html).not.toContain('open-service-settings');
    expect(html).not.toContain('Action needed');
  });

  it('renders warnings, withholds removal advice, and shows a button to jump to Background Service settings', () => {
    const notice: MigrationNotice = {
      ...BASE_NOTICE,
      warnings: ['Turn the background service on again in Settings'],
    };
    const html = renderCard(
      {
        notice,
        onDismiss: vi.fn(),
        onOpenSettings: vi.fn(),
      },
      'en'
    );

    expect(html).toContain('Action needed');
    expect(html).toContain('Your old background service was not switched to the new app');
    expect(html).toContain('Technical details');
    expect(html).toContain('Turn the background service on again in Settings');
    expect(html).toContain('keep it until the warnings below are resolved');
    expect(html).not.toContain('remove the old source folder');
    expect(html).toContain('Open Background Service settings');
    expect(html).toContain('open-service-settings');
  });

  it('renders Chinese copy under zh-CN locale', () => {
    const notice: MigrationNotice = {
      ...BASE_NOTICE,
      warnings: ['Turn the background service on again in Settings: exit 1'],
    };
    const html = renderCard(
      {
        notice,
        onDismiss: vi.fn(),
        onOpenSettings: vi.fn(),
      },
      'zh-CN'
    );

    expect(html).toContain('已升级到桌面标准版');
    expect(html).toContain('原有的聊天记录、记忆和配置已保留在数据目录中');
    expect(html).toContain('请先确认并处理下方提示');
    expect(html).not.toContain('可手动删除旧源码目录');
    expect(html).toContain('复制旧目录路径');
    expect(html).toContain('需要注意');
    expect(html).toContain('前往后台服务设置');
    expect(html).toContain('知道了');
  });

  it('explains a shortcut warning in plain words without the service button', () => {
    const notice: MigrationNotice = {
      ...BASE_NOTICE,
      warnings: [
        'Old shortcuts not removed: failed to remove old shortcuts (exit 1): leaving unrecognized launcher intact',
      ],
    };
    const html = renderCard({ notice, onDismiss: vi.fn(), onOpenSettings: vi.fn() }, 'zh-CN');

    expect(html).toContain('有旧的开始菜单或桌面快捷方式没能自动删除');
    expect(html).toContain('技术详情');
    expect(html).not.toContain('open-service-settings');
  });

  it('invokes onOpenSettings("service") and onDismiss from action buttons', () => {
    const onDismiss = vi.fn();
    const onOpenSettings = vi.fn();
    const notice: MigrationNotice = {
      ...BASE_NOTICE,
      warnings: ['Turn the background service on again in Settings'],
    };

    let tree: React.ReactElement | null = null;
    function Capture(): React.ReactElement {
      tree = MigrationNoticeCard({ notice, onDismiss, onOpenSettings });
      return tree;
    }
    renderToStaticMarkup(
      <I18nProvider>
        <Capture />
      </I18nProvider>
    );

    const [settingsBtn] = findElements(
      tree,
      (el) => el.props['data-action'] === 'open-service-settings'
    );
    const [dismissBtn] = findElements(
      tree,
      (el) => el.props['data-action'] === 'dismiss-migration-notice'
    );
    const [closeBtn] = findElements(
      tree,
      (el) => el.props['data-action'] === 'close-migration-notice'
    );

    expect(settingsBtn).toBeDefined();
    expect(dismissBtn).toBeDefined();
    expect(closeBtn).toBeDefined();

    (settingsBtn.props.onClick as () => void)();
    expect(onOpenSettings).toHaveBeenCalledWith('service');

    (dismissBtn.props.onClick as () => void)();
    (closeBtn.props.onClick as () => void)();
    expect(onDismiss).toHaveBeenCalledTimes(2);
  });
});

describe('MigrationNoticeBanner', () => {
  beforeEach(() => {
    hooks.useRealHooks = false;
    hooks.stateValue = null;
    hooks.setState.mockClear();
    hooks.effects = [];
  });

  afterEach(() => {
    hooks.useRealHooks = true;
    vi.unstubAllGlobals();
  });

  it('renders nothing when there is no migration marker', async () => {
    const bridge = {
      getMigrationNotice: vi.fn(async () => null),
      dismissMigrationNotice: vi.fn(async () => undefined),
    };
    vi.stubGlobal('window', { suzentDesktop: bridge });

    const initial = MigrationNoticeBanner({ onOpenSettings: vi.fn() });
    expect(initial).toBeNull();

    hooks.effects.forEach((effect) => effect());
    await vi.waitFor(() => expect(bridge.getMigrationNotice).toHaveBeenCalledTimes(1));
    expect(hooks.stateValue).toBeNull();
    expect(MigrationNoticeBanner({ onOpenSettings: vi.fn() })).toBeNull();
  });

  it('silently ignores corrupt or invalid-schema migration markers', async () => {
    const bridge = {
      getMigrationNotice: vi.fn(async () => ({ schema: 99, old_root: '/old' })),
      dismissMigrationNotice: vi.fn(async () => undefined),
    };
    vi.stubGlobal('window', { suzentDesktop: bridge });

    MigrationNoticeBanner({ onOpenSettings: vi.fn() });
    hooks.effects.forEach((effect) => effect());
    await vi.waitFor(() => expect(hooks.setState).toHaveBeenCalledWith(null));
    expect(MigrationNoticeBanner({ onOpenSettings: vi.fn() })).toBeNull();
  });

  it('loads the marker, calls dismissMigrationNotice on dismiss, and hides immediately', async () => {
    const bridge = {
      getMigrationNotice: vi.fn(async () => BASE_NOTICE),
      dismissMigrationNotice: vi.fn(async () => undefined),
    };
    vi.stubGlobal('window', { suzentDesktop: bridge });
    const onOpenSettings = vi.fn();

    MigrationNoticeBanner({ onOpenSettings });
    hooks.effects.forEach((effect) => effect());
    await vi.waitFor(() => expect(hooks.stateValue).toEqual(BASE_NOTICE));

    const rendered = MigrationNoticeBanner({ onOpenSettings });
    expect(rendered).not.toBeNull();
    expect(rendered?.type).toBe(MigrationNoticeCard);

    const cardProps = rendered?.props as MigrationNoticeCardProps;
    cardProps.onDismiss();

    expect(bridge.dismissMigrationNotice).toHaveBeenCalledTimes(1);
    expect(hooks.stateValue).toBeNull();
    expect(MigrationNoticeBanner({ onOpenSettings })).toBeNull();
  });
});
