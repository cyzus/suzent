import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import type { WebContents } from 'electron';
import { dictate } from '../src/dictation';

const root = path.resolve('resources/TinyASR');
const cache = process.env.SUZENT_TEST_MODELS ?? root;

test('rejects unknown languages before starting a local process', () => {
  assert.throws(() =>
    dictate(root, {} as WebContents, { action: 'start', id: 'a', language: 'invalid' }, cache)
  );
});

test(
  'a native decoder flushes the last short frame and only replies to its owner',
  {
    skip: !existsSync(path.join(cache, 'zh.tzf')),
    timeout: 90000,
  },
  async () => {
    const input = process.env.SUZENT_TEST_PCM;
    const bytes = input ? readFileSync(input) : Buffer.alloc(32512);
    const messages: string[] = [];
    const sender = new EventEmitter() as WebContents;
    sender.isDestroyed = () => false;
    const result = new Promise<string>((resolve, reject) => {
      sender.send = (channel, event, message) => {
        assert.equal(channel, 'suzent:event');
        assert.equal(event, 'dictation');
        assert.equal(message.id, 'a');
        messages.push(message.type);
        if (message.type === 'done') resolve(message.text);
        if (message.type === 'error') reject(new Error('decoder failed'));
      };
    });
    dictate(root, sender, { action: 'start', id: 'a', language: 'zh-Hans' }, cache);
    dictate(root, sender, { action: 'cancel', id: 'stale' }, cache);
    for (let i = 0; i < bytes.length; i += 960) {
      const pcm = Uint8Array.from(bytes.subarray(i, i + 960)).buffer;
      dictate(root, sender, { action: 'audio', id: 'a', pcm }, cache);
    }
    dictate(root, sender, { action: 'stop', id: 'a' }, cache);
    const text = await result;
    assert.equal(messages[0], 'ready');
    assert.equal(messages.at(-1), 'done');
    assert.equal(messages.includes('text'), Boolean(input));
    assert.equal(Boolean(text), Boolean(input));
    if (process.env.SUZENT_TEST_PHRASE) assert.ok(text.includes(process.env.SUZENT_TEST_PHRASE));
    assert.equal(sender.listenerCount('destroyed'), 0);
  }
);
