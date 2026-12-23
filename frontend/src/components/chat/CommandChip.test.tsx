import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CommandChip } from './CommandChip';

describe('CommandChip', () => {
  it('names the command and keeps what was typed on hover', () => {
    const html = renderToStaticMarkup(<CommandChip command="/goal" />);
    expect(html).toContain('>goal</span>');
    expect(html).toContain('title="/goal"');
  });

  it('names the skill for /skill <name>', () => {
    const html = renderToStaticMarkup(<CommandChip command="/skill writer" />);
    expect(html).toContain('>writer</span>');
    expect(html).toContain('title="/skill writer"');
  });
});
