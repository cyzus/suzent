import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CommandChip } from './CommandChip';

describe('CommandChip', () => {
  it('names the command and keeps what was typed on hover', () => {
    const html = renderToStaticMarkup(<CommandChip command="/goal" />);
    expect(html).toContain('</span>goal</span>');
    expect(html).toContain('title="/goal"');
  });

  it('names the skill for /skill <name>', () => {
    const html = renderToStaticMarkup(<CommandChip command="/skill writer" />);
    expect(html).toContain('</span>writer</span>');
    expect(html).toContain('title="/skill writer"');
  });

  it.each(['/goal', '/skill writer', '/skills  writer'])('has all of %j as its text', (command) => {
    const html = renderToStaticMarkup(<CommandChip command={command} />);
    expect(html.replace(/<[^>]*>/g, '')).toBe(command);
  });
});
