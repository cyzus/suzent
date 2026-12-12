import { describe, expect, it } from 'vitest';
import { splitMiddleTruncate } from './MiddleTruncateText';

describe('splitMiddleTruncate', () => {
  it('splits long filename labels while keeping the extension and trailing anchor intact', () => {
    const split = splitMiddleTruncate('Editing EnvironmentSummary.tsx');
    expect(split).toEqual({
      head: 'Editing EnvironmentSumm',
      tail: 'ary.tsx',
    });
    expect(`${split?.head}${split?.tail}`).toBe('Editing EnvironmentSummary.tsx');
  });

  it('splits bare filenames with line numbers', () => {
    const split = splitMiddleTruncate('EnvironmentSummary.tsx:142');
    expect(split).not.toBeNull();
    expect(split?.tail).toBe('ary.tsx:142');
    expect(`${split?.head}${split?.tail}`).toBe('EnvironmentSummary.tsx:142');
  });

  it('leaves short filenames and non-filename labels unsplit', () => {
    expect(splitMiddleTruncate('Editing main.ts')).toBeNull();
    expect(splitMiddleTruncate('Running npm test')).toBeNull();
    expect(splitMiddleTruncate('Thinking: Reviewing the result')).toBeNull();
  });
});
