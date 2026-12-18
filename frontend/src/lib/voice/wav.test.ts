import { describe, expect, it } from 'vitest';
import { encodeWav } from './wav';

describe('encodeWav', () => {
  it('writes a 16 kHz mono PCM16 header followed by the samples', async () => {
    const blob = encodeWav([Int16Array.from([1, -1]), Int16Array.from([300])], 16000);
    const view = new DataView(await blob.arrayBuffer());
    const tag = (offset: number) => String.fromCharCode(...new Uint8Array(view.buffer, offset, 4));
    expect(blob.size).toBe(44 + 6);
    expect(tag(0)).toBe('RIFF');
    expect(tag(8)).toBe('WAVE');
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint16(34, true)).toBe(16);
    expect(view.getUint32(40, true)).toBe(6);
    expect([44, 46, 48].map((offset) => view.getInt16(offset, true))).toEqual([1, -1, 300]);
  });
});
