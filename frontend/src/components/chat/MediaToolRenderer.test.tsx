import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { groupActivityChunks } from './ActivityRail';
import { ImageResultGallery, getImageResultPaths } from './ImageResultGallery';
import { getMediaToolPaths, MediaToolRenderer } from './MediaToolRenderer';

vi.mock('../../hooks/useChatStore', () => ({
  useChatStore: () => ({ currentChatId: 'chat-1', config: { sandbox_volumes: [] } }),
}));
vi.mock('../../lib/api', () => ({
  getApiBase: () => 'http://localhost:8000',
  getSandboxParams: (chatId: string, path: string) =>
    new URLSearchParams({ chat_id: chatId, path }).toString(),
  shownComputer: () => null,
}));
vi.mock('../../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock('./MarkdownRenderer', () => ({
  MarkdownRenderer: ({ content }: { content: string }) => <p>{content}</p>,
}));

describe('media tool previews', () => {
  it('renders all generated images through the file endpoint and preserves the result', () => {
    const html = renderToStaticMarkup(
      <MediaToolRenderer
        toolName="generate_image"
        parsedArgs={{ prompt: 'A landscape' }}
        metadata={{ saved_paths: ['C:\\images\\a #1.png', '/workspace/images/b.png'] }}
        output="Generated two images."
      />
    );
    expect(html.match(/<img /g)).toHaveLength(2);
    expect(html).toContain('path=C%3A%5Cimages%5Ca+%231.png');
    expect(html).toContain('chat_id=chat-1');
    expect(html).toContain('Generated two images.');
    expect(html.match(/<button /g)).toHaveLength(2);
    expect(html).not.toContain('target=');
    expect(html).not.toContain('<a ');
  });

  it('prefers the resolved analysis path and falls back for older results', () => {
    const props = { toolName: 'analyze_visual', parsedArgs: { visual_path: 'photo.png' } };
    expect(getMediaToolPaths(props)).toEqual(['photo.png']);
    expect(
      getMediaToolPaths({ ...props, metadata: { visual_path: '/workspace/photo.png' } })
    ).toEqual(['/workspace/photo.png']);
    const html = renderToStaticMarkup(<MediaToolRenderer {...props} output="A cat." />);
    expect(html).toContain('<img ');
    expect(html).toContain('A cat.');

    const videoHtml = renderToStaticMarkup(
      <MediaToolRenderer
        toolName="analyze_visual"
        parsedArgs={{ visual_path: '/workspace/demo.mp4' }}
        output="A short clip."
      />
    );
    expect(videoHtml).toContain('<video');
    expect(videoHtml).toContain('demo.mp4');
    expect(videoHtml).toContain('role="slider"');
    expect(videoHtml).not.toContain('rounded-xl');
    expect(videoHtml).toContain('A short clip.');
  });

  it('handles failed generation and malformed metadata without rendering broken images', () => {
    expect(getMediaToolPaths({ toolName: 'generate_image', parsedArgs: null })).toEqual([]);
    expect(
      getMediaToolPaths({
        toolName: 'generate_image',
        parsedArgs: null,
        metadata: { saved_paths: [null, 1, '', 'a.png', 'a.png'] },
      })
    ).toEqual(['a.png']);
  });
});

it('renders edited outputs rather than source images', () => {
  expect(
    getMediaToolPaths({
      toolName: 'edit_image',
      parsedArgs: { image_paths: ['source.png'] },
      metadata: { saved_paths: ['edited.png'] },
    })
  ).toEqual(['edited.png']);
});

it('shows successful outputs outside tool details, deduplicating paths and ignoring failures', () => {
  const output = JSON.stringify({ success: true, metadata: { saved_paths: ['result.png'] } });
  const html = renderToStaticMarkup(
    <ImageResultGallery
      calls={[
        { toolName: 'generate_image', output },
        { toolName: 'edit_image', output },
        {
          toolName: 'edit_image',
          output: JSON.stringify({ success: false, metadata: { saved_paths: ['failed.png'] } }),
        },
        { toolName: 'analyze_image', output },
        { toolName: 'edit_image', output: '{' },
      ]}
    />
  );
  expect(html.match(/<img /g)).toHaveLength(1);
  expect(html).not.toContain('<details');
  expect(html).not.toContain('failed.png');
});

it('ends a rail at each successful image result while preserving later tool and text order', () => {
  const output = JSON.stringify({
    success: true,
    message: 'Done',
    metadata: { saved_paths: ['a.png'] },
  });
  const parts = [
    { type: 'tool', toolName: 'read_file' },
    { type: 'tool', toolName: 'generate_image', output },
    { type: 'tool', toolName: 'analyze_image' },
    { type: 'tool', toolName: 'edit_image', output },
    { type: 'text', text: 'Final explanation' },
  ];
  const groups = groupActivityChunks(
    parts,
    (part) => part.type === 'tool',
    (part) => getImageResultPaths([part]).length > 0
  );
  expect(groups.map((group) => group.type)).toEqual(['activity', 'activity', 'single']);
  expect(
    groups
      .filter((group) => group.type === 'activity')
      .map((group) => group.chunks.map(({ chunk }) => chunk.toolName))
  ).toEqual([
    ['read_file', 'generate_image'],
    ['analyze_image', 'edit_image'],
  ]);
});

it('deduplicates generated and analyzed images across rails while ignoring videos and failures', async () => {
  const { getRailImagePaths } = await import('./ImageResultGallery');
  const seen = new Set<string>();
  expect(
    getRailImagePaths(
      [
        {
          toolName: 'generate_image',
          output: JSON.stringify({
            success: true,
            metadata: { saved_paths: ['/workspace/a.png'] },
          }),
        },
        {
          toolName: 'analyze_visual',
          output: JSON.stringify({ success: true, metadata: { visual_path: '/workspace/a.png' } }),
        },
      ],
      seen
    )
  ).toEqual(['/workspace/a.png']);
  expect(
    getRailImagePaths(
      [
        {
          toolName: 'analyze_visual',
          args: JSON.stringify({ visual_path: '/workspace/./a.png' }),
          output: 'A picture.',
        },
        {
          toolName: 'analyze_visual',
          args: JSON.stringify({ visual_path: '/workspace/b.png' }),
          output: 'Another picture.',
        },
        {
          toolName: 'analyze_visual',
          args: JSON.stringify({ visual_path: 'movie.mp4' }),
          output: 'A video.',
        },
        {
          toolName: 'analyze_visual',
          args: JSON.stringify({ visual_path: 'failed.png' }),
          output: JSON.stringify({ success: false }),
        },
      ],
      seen
    )
  ).toEqual(['/workspace/b.png']);
});
