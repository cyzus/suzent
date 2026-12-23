import { afterEach, describe, expect, it, vi } from 'vitest';
import { buildHtmlDocument } from '../../../lib/a2uiHtml';
import { A2UIHtmlComponent } from './A2UIHtmlComponent';

const state = vi.hoisted(() => ({
  source: {},
  setHeight: vi.fn(),
  effects: [] as Array<() => void | (() => void)>,
}));
vi.mock('react', async (original) => ({
  ...(await original<typeof import('react')>()),
  useRef: () => ({ current: { contentWindow: state.source } }),
  useState: () => [160, state.setHeight],
  useMemo: <T,>(factory: () => T) => factory(),
  useEffect: (effect: () => void | (() => void)) => state.effects.push(effect),
}));

afterEach(() => {
  state.effects = [];
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

function mount(height?: number) {
  const listeners = new Map<string, (event: Partial<MessageEvent>) => void>();
  vi.stubGlobal('window', {
    addEventListener: (name: string, handler: (event: Partial<MessageEvent>) => void) =>
      listeners.set(name, handler),
    removeEventListener: (name: string) => listeners.delete(name),
  });
  A2UIHtmlComponent({
    component: { type: 'html', html: '<p>News</p>', height },
    onAction: vi.fn(),
  });
  state.effects.forEach((effect) => effect());
  return (value: number, source = state.source) =>
    listeners.get('message')?.({
      source: source as Window,
      data: { type: 'a2ui:resize', height: value },
    });
}

describe('HTML iframe resize messages', () => {
  it('grows beyond 4000px and shrinks after reflow', () => {
    const resize = mount();
    resize(5766);
    resize(3160);
    expect(state.setHeight.mock.calls).toEqual([[5766], [3160]]);
  });

  it('ignores invalid heights and messages from other frames', () => {
    const resize = mount();
    resize(NaN);
    resize(Infinity);
    resize(-1);
    resize(5766, {});
    expect(state.setHeight).not.toHaveBeenCalled();
  });

  it('leaves explicit heights under the application’s control', () => {
    mount(600)(5766);
    expect(state.setHeight).not.toHaveBeenCalled();
  });

  it('defaults root backgrounds to transparent and blends plain white page wrappers into the host canvas', () => {
    const autoDoc = buildHtmlDocument('<body style="background:#fff"><p>Hi</p></body>', true);
    const fixedDoc = buildHtmlDocument('<body style="background:#fff"><p>Hi</p></body>', false);
    expect(autoDoc).toContain('html, body { background: transparent; }');
    expect(autoDoc).toContain('isPlainLightPaper');
    expect(autoDoc).toContain('SCRIPT|STYLE|LINK|META|TEMPLATE|NOSCRIPT');
    expect(fixedDoc).toContain('html, body { background: transparent; }');
    expect(fixedDoc).toContain('isPlainLightPaper');

    // Execute the injected blend IIFE against a simulated HTML5 body whose
    // children include trailing STYLE/SCRIPT nodes alongside a single wrapper div.
    const setProperty = vi.fn();
    const cardSetProperty = vi.fn();
    const wrapper = {
      tagName: 'DIV',
      hidden: false,
      hasAttribute: () => false,
      style: { setProperty },
      _cs: {
        backgroundImage: 'none',
        backgroundColor: 'rgb(255, 255, 255)',
        borderTopWidth: '0px',
        borderRightWidth: '0px',
        borderBottomWidth: '0px',
        borderLeftWidth: '0px',
        boxShadow: 'none',
        borderTopLeftRadius: '0px',
      },
    };
    const trailingScript = {
      tagName: 'SCRIPT',
      hidden: false,
      hasAttribute: () => false,
      style: { setProperty: cardSetProperty },
    };
    const docEl = {
      hasAttribute: () => false,
      style: { setProperty: vi.fn() },
      _cs: { backgroundImage: 'none', backgroundColor: 'rgba(0, 0, 0, 0)' },
    };
    const body = {
      hasAttribute: () => false,
      children: [wrapper, { tagName: 'STYLE', hidden: false }, trailingScript],
      style: { setProperty: vi.fn() },
      _cs: { backgroundImage: 'none', backgroundColor: 'rgb(250, 250, 250)' },
    };
    const scriptMatch = fixedDoc.match(/<script>\n([\s\S]*?)\n<\/script>/);
    expect(scriptMatch).not.toBeNull();
    const runBlend = new Function('window', 'document', 'getComputedStyle', scriptMatch![1]);
    runBlend(
      { addEventListener: vi.fn() },
      { readyState: 'complete', documentElement: docEl, body },
      (el: { _cs: Record<string, string> }) => el._cs
    );
    expect(body.style.setProperty).toHaveBeenCalledWith(
      'background-color',
      'transparent',
      'important'
    );
    expect(setProperty).toHaveBeenCalledWith('background-color', 'transparent', 'important');
    expect(cardSetProperty).not.toHaveBeenCalled();

    // Explicit opt-in via data-keep-bg preserves even plain #ffffff backgrounds.
    const preservedBodySet = vi.fn();
    runBlend(
      { addEventListener: vi.fn() },
      {
        readyState: 'complete',
        documentElement: docEl,
        body: {
          ...body,
          hasAttribute: (k: string) => k === 'data-keep-bg',
          style: { setProperty: preservedBodySet },
        },
      },
      (el: { _cs: Record<string, string> }) => el._cs
    );
    expect(preservedBodySet).not.toHaveBeenCalled();

    // White content wrapper inside an intentional dark/gradient body must stay opaque.
    const sheetOverDarkSet = vi.fn();
    runBlend(
      { addEventListener: vi.fn() },
      {
        readyState: 'complete',
        documentElement: docEl,
        body: {
          ...body,
          children: [{ ...wrapper, tagName: 'MAIN', style: { setProperty: sheetOverDarkSet } }],
          style: { setProperty: vi.fn() },
          _cs: { backgroundImage: 'none', backgroundColor: 'rgb(17, 17, 17)' },
        },
      },
      (el: { _cs: Record<string, string> }) => el._cs
    );
    expect(sheetOverDarkSet).not.toHaveBeenCalled();

    // Live theme messages update data-theme without reloading, and dark mode preserves explicit light cards.
    const messageListeners: Array<(event: { data: unknown }) => void> = [];
    let currentTheme = 'light';
    const themedDocEl = {
      hasAttribute: () => false,
      getAttribute: (name: string) => (name === 'data-theme' ? currentTheme : null),
      setAttribute: (name: string, value: string) => {
        if (name === 'data-theme') currentTheme = value;
      },
      style: { setProperty: vi.fn() },
      _cs: { backgroundImage: 'none', backgroundColor: 'rgba(0, 0, 0, 0)' },
    };
    const darkBodySet = vi.fn();
    const darkDoc = buildHtmlDocument(
      '<body style="background:#fff"><p>Hi</p></body>',
      false,
      'dark'
    );
    const darkScriptMatch = darkDoc.match(/<script>\n([\s\S]*?)\n<\/script>/);
    const runDark = new Function('window', 'document', 'getComputedStyle', darkScriptMatch![1]);
    runDark(
      {
        addEventListener: (name: string, cb: (event: { data: unknown }) => void) => {
          if (name === 'message') messageListeners.push(cb);
        },
      },
      {
        readyState: 'complete',
        documentElement: themedDocEl,
        body: { ...body, style: { setProperty: darkBodySet } },
      },
      (el: { _cs: Record<string, string> }) => el._cs
    );
    expect(currentTheme).toBe('dark');
    expect(darkBodySet).not.toHaveBeenCalled();

    messageListeners.forEach((cb) => cb({ data: { type: 'a2ui:theme', theme: 'light' } }));
    expect(currentTheme).toBe('light');
    expect(darkBodySet).toHaveBeenCalledWith('background-color', 'transparent', 'important');
  });
});
