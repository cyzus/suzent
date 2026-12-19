import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { formatVideoTime, VideoPlayer } from './VideoPlayer';

vi.mock('../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));

describe('formatVideoTime', () => {
  it('formats minutes, seconds, and hours deterministically', () => {
    expect(formatVideoTime(0)).toBe('0:00');
    expect(formatVideoTime(5.9)).toBe('0:05');
    expect(formatVideoTime(65)).toBe('1:05');
    expect(formatVideoTime(3661)).toBe('1:01:01');
    expect(formatVideoTime(Number.NaN)).toBe('0:00');
    expect(formatVideoTime(-3)).toBe('0:00');
  });
});

describe('VideoPlayer', () => {
  it('renders a sharp-cornered calm neo-brutalist card with docked controls and caption', () => {
    const html = renderToStaticMarkup(
      <VideoPlayer src="/sandbox/serve?path=clip.mp4" title="clip.mp4" caption="clip.mp4" />
    );
    expect(html).toContain('<video');
    expect(html).not.toContain('rounded-xl');
    expect(html).not.toContain(' controls');
    expect(html).toContain('role="slider"');
    expect(html).toContain('0:00 / 0:00');
    expect(html).toContain('speech.play');
    expect(html).toContain('videoPlayer.mute');
    expect(html).toContain('clip.mp4');
  });

  it('supports compact sidebar cards and full-height preview stages', () => {
    const compactHtml = renderToStaticMarkup(
      <VideoPlayer src="/sandbox/serve?path=clip.mp4" compact />
    );
    expect(compactHtml).toContain('>0:00</span>');
    expect(compactHtml).not.toContain('>0:00 / 0:00</span>');

    const stageHtml = renderToStaticMarkup(
      <VideoPlayer src="/sandbox/serve?path=clip.mp4" variant="stage" title="demo.mp4" />
    );
    expect(stageHtml).toContain('h-full w-full flex-col');
    expect(stageHtml).toContain('role="slider"');
  });
});
