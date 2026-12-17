import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  DARK_HEADER_COLOR,
  LIGHT_HEADER_COLOR,
  WINDOWS_TITLE_BAR_HEIGHT,
  resolveNativeThemeSource,
  windowsTitleBarOverlay,
} from '../src/titleBarOverlay';

test('windowsTitleBarOverlay uses opaque header defaults for light and dark themes', () => {
  assert.deepEqual(windowsTitleBarOverlay(false), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: LIGHT_HEADER_COLOR,
    symbolColor: '#18181b',
  });
  assert.deepEqual(windowsTitleBarOverlay(true), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: DARK_HEADER_COLOR,
    symbolColor: '#ffffff',
  });
});

test('windowsTitleBarOverlay accepts valid opaque scheme colors and normalizes casing', () => {
  assert.deepEqual(windowsTitleBarOverlay(true, '#1E222E'), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: '#1e222e',
    symbolColor: '#ffffff',
  });
  assert.deepEqual(windowsTitleBarOverlay(true, '#202622'), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: '#202622',
    symbolColor: '#ffffff',
  });
  assert.deepEqual(windowsTitleBarOverlay(false, '#FFFFFF'), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: '#ffffff',
    symbolColor: '#18181b',
  });
});

test('windowsTitleBarOverlay accepts a fully transparent overlay for page backdrops', () => {
  assert.deepEqual(windowsTitleBarOverlay(true, '#00000000'), {
    height: WINDOWS_TITLE_BAR_HEIGHT,
    color: '#00000000',
    symbolColor: '#ffffff',
  });
});

test('windowsTitleBarOverlay rejects partly transparent or malformed colors', () => {
  assert.equal(windowsTitleBarOverlay(true, '#27272a80').color, DARK_HEADER_COLOR);
  assert.equal(windowsTitleBarOverlay(true, 'transparent').color, DARK_HEADER_COLOR);
  assert.equal(windowsTitleBarOverlay(false, '#fff').color, LIGHT_HEADER_COLOR);
});

test('resolveNativeThemeSource honors explicit theme mode and falls back to dark flag', () => {
  assert.equal(resolveNativeThemeSource(false, 'light'), 'light');
  assert.equal(resolveNativeThemeSource(true, 'dark'), 'dark');
  assert.equal(resolveNativeThemeSource(false, 'system'), 'system');
  assert.equal(resolveNativeThemeSource(true, 'system'), 'system');
  assert.equal(resolveNativeThemeSource(false, undefined), 'light');
  assert.equal(resolveNativeThemeSource(true, undefined), 'dark');
  assert.equal(resolveNativeThemeSource(false, 'invalid'), 'light');
});
