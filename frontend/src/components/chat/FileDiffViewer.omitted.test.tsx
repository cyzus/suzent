import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { FileDiffViewer } from './FileDiffViewer';
import { ToolDetailContext, type ToolMetadataLoader } from './toolDetailContext';

function render(
  metadata: Record<string, unknown>,
  loader: ToolMetadataLoader | null,
  toolCallId: string | null = 'call-1'
): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <ToolDetailContext.Provider value={loader}>
        <FileDiffViewer
          toolName="write_file"
          parsedArgs={{ path: 'notes.md' }}
          metadata={metadata}
          toolCallId={toolCallId ?? undefined}
        />
      </ToolDetailContext.Provider>
    </I18nProvider>
  );
}

describe('FileDiffViewer with omitted file snapshots', () => {
  it('waits for the full result instead of showing the slimmed one', () => {
    const loader = vi.fn<ToolMetadataLoader>(() => new Promise(() => {}));
    const html = render({ file_path: 'notes.md', contents_omitted: true }, loader);
    expect(html).toContain('Loading viewer...');
    expect(html).not.toContain('no preview available');
  });

  it('renders what it was given when nothing can fetch the full result', () => {
    const metadata = { file_path: 'notes.md', contents_omitted: true, new_content: 'kept text' };
    expect(render(metadata, null)).toContain('kept text');
    expect(render(metadata, vi.fn<ToolMetadataLoader>(), null)).toContain('kept text');
  });

  it('renders snapshots that came with the result without fetching', () => {
    const loader = vi.fn<ToolMetadataLoader>();
    const html = render({ file_path: 'notes.md', new_content: 'inline text' }, loader);
    expect(html).toContain('inline text');
    expect(loader).not.toHaveBeenCalled();
  });
});
