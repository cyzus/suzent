import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import { I18nProvider } from '../../i18n';
import { NotebookMoveDialog, type FolderInspection } from './NotebookSection';

vi.mock('react-dom', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-dom')>()),
  createPortal: (node: React.ReactNode) => node,
}));

vi.stubGlobal('document', { body: null });

function render(inspection: FolderInspection, currentIsDefault = true): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <NotebookMoveDialog
        inspection={inspection}
        currentIsDefault={currentIsDefault}
        busy={false}
        onCancel={() => {}}
        onConfirm={() => {}}
      />
    </I18nProvider>
  );
}

const base = {
  path: '/Users/me/OneDrive/Notes',
  pages: 0,
  provider: 'onedrive',
  last_device: null,
};

describe('moving the notebook', () => {
  it('moves into an empty folder without asking how to merge', () => {
    const html = render({ ...base, kind: 'empty' });
    expect(html).toContain('This folder is empty.');
    expect(html).toContain('Move here');
    expect(html).not.toContain('type="radio"');
  });

  it('offers to merge into a notebook another computer made', () => {
    const html = render({ ...base, kind: 'suzent', pages: 212, last_device: 'LAPTOP-TWO' });
    expect(html).toContain('212 pages, last tidied by LAPTOP-TWO');
    expect(html).toContain('Merge in');
    expect(html).toContain('Use only that notebook');
    expect(html).toContain('Nothing in the folder is overwritten.');
  });

  it('uses an Obsidian vault as it is, with no subfolder suggestion', () => {
    const html = render({ ...base, kind: 'obsidian', pages: 1840 }, false);
    expect(html).toContain('Obsidian vault (1840 notes)');
    expect(html).toContain('The whole folder becomes your notebook.');
    expect(html).not.toContain('type="radio"');
    expect(html).toContain('stays where it is');
  });
});
