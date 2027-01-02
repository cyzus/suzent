import { describe, expect, it } from 'vitest';
import { StreamCheckpoints, type StreamCheckpoint } from './streamCheckpoints';

function checkpoint(seq: number): StreamCheckpoint {
  return {
    role: 'assistant',
    cursor: { runId: 'run', seq },
    parts: [{ type: 'tool', toolCallId: String(seq), state: 'running' }],
  };
}

describe('stream checkpoints', () => {
  it('keeps steps available during a probe and ignores cleanup from a previous visit', () => {
    const cache = new StreamCheckpoints();
    cache.save('A', checkpoint(1));
    const previous = cache.get('A');
    expect(cache.get('B')).toBeUndefined();
    expect(cache.get('A')).toBe(previous);
    cache.save('A', checkpoint(3));
    cache.discard('A', previous);
    expect(cache.get('A')).toEqual(checkpoint(3));
    cache.discard('A', cache.get('A'));
    expect(cache.get('A')).toBeUndefined();
  });

  it('bounds retained tool output and evicts the least recently saved chat', () => {
    const cache = new StreamCheckpoints();
    for (let i = 0; i < 8; i++) cache.save(String(i), checkpoint(i));
    cache.save('0', checkpoint(42));
    cache.save('8', checkpoint(8));
    expect(cache.get('1')).toBeUndefined();
    expect(cache.get('0')).toEqual(checkpoint(42));
  });
});
