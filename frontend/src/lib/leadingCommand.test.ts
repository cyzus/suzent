import { describe, expect, it } from 'vitest';
import type { SlashCommand } from '../hooks/useSlashCommands';
import { leadingCommand } from './leadingCommand';

const command = (
  name: string,
  max_words: number | null = null,
  aliases: string[] = []
): SlashCommand => ({
  name,
  aliases: [`/${name}`, ...aliases],
  description: '',
  usage: `/${name}`,
  surfaces: ['all'],
  category: 'tools',
  max_words,
});

const commands = [command('goal'), command('skill', null, ['/skills']), command('clear', 0)];

describe('leadingCommand', () => {
  it.each([
    ['/goal ship it', '/goal'],
    ['/Goal', '/Goal'],
    ['/goal\nship it', '/goal'],
    ['/skill', '/skill'],
    ['/skill writer draft a note', '/skill writer'],
    ['/skills writer', '/skills writer'],
    ['/clear ', '/clear'],
  ])('finds the command in %j', (text, expected) => {
    expect(leadingCommand(text, commands)).toBe(expected);
  });

  it.each([
    '/goals',
    '/unknown x',
    'set a /goal',
    ' /goal',
    '/workspace/a.md',
    '/clear the table',
    '',
  ])('treats %j as ordinary text', (text) => {
    expect(leadingCommand(text, commands)).toBeNull();
  });
});
