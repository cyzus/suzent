import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { ImageViewer } from './ImageViewer';

vi.mock('../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock('@headlessui/react', () => ({
  Dialog: ({ children }: { children: React.ReactNode }) => <div role="dialog">{children}</div>,
  DialogPanel: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DialogTitle: ({ children }: { children: React.ReactNode }) => <h2>{children}</h2>,
}));

describe('image viewer navigation', () => {
  it('opens at the selected image and shows its position and navigation controls', () => {
    const html = renderToStaticMarkup(
      <ImageViewer
        src="b.png"
        images={['a.png', 'b.png', 'c.png']}
        onNavigate={() => {}}
        onClose={() => {}}
      />
    );
    expect(html).toContain('src="b.png"');
    expect(html).toContain('role="dialog"');
    expect(html).toContain('imageViewer.close');
    expect(html).toContain('2 / 3');
    expect(html).toContain('imageViewer.previous');
    expect(html).toContain('imageViewer.next');
  });

  it('keeps single-image callers compatible without navigation controls', () => {
    const html = renderToStaticMarkup(<ImageViewer src="a.png" onClose={() => {}} />);
    expect(html).toContain('src="a.png"');
    expect(html).toContain('a.png');
    expect(html).toContain('100%');
    expect(html).toContain('imageViewer.zoomIn');
    expect(html).toContain('imageViewer.zoomOut');
    expect(html).toContain('imageViewer.resetZoom');
    expect(html).not.toContain('imageViewer.next');
    expect(renderToStaticMarkup(<ImageViewer src={null} onClose={() => {}} />)).toBe('');
  });

  it('extracts decoded filenames from sandbox serve URLs without displaying raw data URLs', () => {
    const served = renderToStaticMarkup(
      <ImageViewer src="/sandbox/serve?path=%2Fworkspace%2Fdemo%20shot.png" onClose={() => {}} />
    );
    expect(served).toContain('demo shot.png');
    expect(served).toContain('data-no-drag');
    // Visible filename sits in the bottom dock after the image, leaving macOS top-left traffic lights clear.
    expect(served.indexOf('<img')).toBeLessThan(served.indexOf('>demo shot.png</span>'));

    const dataHtml = renderToStaticMarkup(
      <ImageViewer src="data:image/png;base64,AAAA" onClose={() => {}} />
    );
    expect(dataHtml).toContain('imageViewer.fullScreenAlt');
    expect(dataHtml).not.toContain('base64,AAAA</span>');
  });
});
