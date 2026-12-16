import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { ListSkeleton, PageLoading } from './PageLoading';

describe('PageLoading', () => {
  it('shuffles three settings tiles, one of them yellow', () => {
    const html = renderToStaticMarkup(<PageLoading variant="settings" label="Loading config" />);

    expect(html).toContain('aria-label="Loading config"');
    expect(html.match(/skeleton-shuffle-tile/g)).toHaveLength(3);
    expect(html.match(/skeleton-piece-accent/g)).toHaveLength(1);
  });

  it('rolls conveyor cubes down six plugin rows', () => {
    const html = renderToStaticMarkup(<PageLoading variant="plugins" label="Loading plugins" />);

    expect(html.match(/skeleton-list-row/g)).toHaveLength(6);
    expect(html.match(/skeleton-roll-cube/g)).toHaveLength(3);
  });

  it('cuts the first chat reply into sliding blocks with one gap', () => {
    const html = renderToStaticMarkup(<PageLoading variant="chat" label="Connecting" />);

    expect(html.match(/skeleton-puzzle-piece/g)).toHaveLength(14);
    expect(html).toContain('justify-end');
  });

  it('leaves plain list skeletons still', () => {
    const html = renderToStaticMarkup(<ListSkeleton rows={3} />);

    expect(html).not.toContain('skeleton-roll-cube');
    expect(html).toContain('--row:2');
  });
});
