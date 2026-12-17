import { describe, it, expect } from 'vitest';
import { partsOnAttach } from './useAGUI';
import type { AGUIPart } from '../types/agui';

const seed: AGUIPart[] = [{ type: 'text', text: 'already shown' } as AGUIPart];

describe('partsOnAttach', () => {
  it('shows the parts from before a chat switch while the snapshot loads', () => {
    expect(partsOnAttach(true, [], seed)).toEqual(seed);
  });

  it('copies the seed so the replay cannot mutate the saved parts', () => {
    const shown = partsOnAttach(true, [], seed);
    expect(shown?.[0]).not.toBe(seed[0]);
  });

  it('leaves a buffer that already has parts alone', () => {
    expect(partsOnAttach(true, seed, [{ type: 'text', text: 'other' } as AGUIPart])).toBeNull();
  });

  it('does nothing for a new send or without a seed', () => {
    expect(partsOnAttach(false, [], seed)).toBeNull();
    expect(partsOnAttach(true, [], undefined)).toBeNull();
    expect(partsOnAttach(true, [], [])).toBeNull();
  });
});
