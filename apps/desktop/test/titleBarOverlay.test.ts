import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  DARK_HEADER_COLOR,
  LIGHT_HEADER_COLOR,
  WINDOWS_TITLE_BAR_HEIGHT,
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

test('windowsTitleBarOverlay rejects transparent or malformed colors', () => {
  assert.equal(windowsTitleBarOverlay(false, '#00000000').color, LIGHT_HEADER_COLOR);
  assert.equal(windowsTitleBarOverlay(true, '#27272a80').color, DARK_HEADER_COLOR);
  assert.equal(windowsTitleBarOverlay(true, 'transparent').color, DARK_HEADER_COLOR);
  assert.equal(windowsTitleBarOverlay(false, '#fff').color, LIGHT_HEADER_COLOR);
});
