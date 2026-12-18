import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { UserImageGallery } from './UserMessage';

describe('UserImageGallery', () => {
  it('frames a single image with a minimum stage and no overlaid caption bar', () => {
    const html = renderToStaticMarkup(
      <UserImageGallery
        images={[
          {
            key: '1',
            fullSrc: '/sandbox/serve?path=banner.png',
            mimeType: 'image/png',
            filename: 'banner.png',
          },
        ]}
      />
    );

    expect(html).toContain('min-h-[56px]');
    expect(html).toContain('min-w-[96px]');
    expect(html).not.toContain('absolute bottom-0');
  });

  it('places filename and slideshow controls in a footer below the image stage', () => {
    const html = renderToStaticMarkup(
      <UserImageGallery
        images={[
          {
            key: '1',
            fullSrc: '/sandbox/serve?path=strip-1.png',
            mimeType: 'image/png',
            filename: 'strip-1.png',
          },
          {
            key: '2',
            fullSrc: '/sandbox/serve?path=strip-2.png',
            mimeType: 'image/png',
            filename: 'strip-2.png',
          },
        ]}
      />
    );

    expect(html).toContain('min-w-[220px]');
    expect(html).toContain('min-h-[72px]');
    expect(html).toContain('strip-1.png');
    expect(html).toContain('1 / 2');
    expect(html).toContain('aria-label="Previous image"');
    expect(html).toContain('aria-label="Next image"');
    expect(html).not.toContain('absolute');
    expect(html.indexOf('<img')).toBeLessThan(html.indexOf('strip-1.png'));
  });
});
