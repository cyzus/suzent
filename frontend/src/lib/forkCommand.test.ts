import { describe, expect, it } from 'vitest';
import { isForkCommand } from './forkCommand';

describe('isForkCommand', () => {
  it.each(['/fork', ' /Fork '])('takes %j as the command', (message) => {
    expect(isForkCommand(message)).toBe(true);
  });

  it.each(['/fork this repo', '/forks', 'fork', ''])('leaves %j as a message', (message) => {
    expect(isForkCommand(message)).toBe(false);
  });
});
