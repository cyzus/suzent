import assert from 'node:assert/strict';
import { test } from 'node:test';

import { decideSecondInstance } from '../src/secondInstance';

test('a running app shows its window and makes sure the backend is up', () => {
  assert.equal(decideSecondInstance(false, false), 'reveal');
});

test('opening the app while it quits opens it again once the quit finishes', () => {
  assert.equal(decideSecondInstance(true, false), 'relaunch-after-quit');
});

test('a restart or update already reopens the app, so a launch adds nothing', () => {
  assert.equal(decideSecondInstance(true, true), 'ignore');
  assert.equal(decideSecondInstance(false, true), 'ignore');
});
