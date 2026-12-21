import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { FileExtensionIcon } from './FileIcon';
import { getFileIconKind, isKnownExtensionlessFile } from '../lib/fileUtils';

describe('FileExtensionIcon & getFileIconKind', () => {
  it.each([
    ['src/suzent/acp/registry.py', 'python'],
    ['frontend/src/McpServeCard.tsx', 'react'],
    ['frontend/src/i18n/en.ts', 'typescript'],
    ['scripts/build.mjs', 'javascript'],
    ['package.json', 'json'],
    ['README.md', 'markdown'],
    ['frontend/src/styles.css', 'css'],
    ['index.html', 'html'],
    ['scripts/release.sh', 'shell'],
    ['pyproject.toml', 'config'],
    ['docker-compose.yml', 'config'],
    ['.env.local', 'config'],
    ['Dockerfile', 'config'],
    ['Makefile', 'shell'],
    ['src/main.rs', 'rust'],
    ['cmd/server.go', 'go'],
    ['schema.sql', 'database'],
    ['metrics.csv', 'spreadsheet'],
    ['paper.pdf', 'pdf'],
    ['diagram.png', 'image'],
    ['demo.mp4', 'video'],
    ['voice.wav', 'audio'],
    ['bundle.tar.gz', 'archive'],
    ['notes.txt', 'text'],
    ['README', 'text'],
    ['unknown.xyz', 'file'],
  ])('maps %s to %s icon kind', (path, expected) => {
    expect(getFileIconKind(path)).toBe(expected);
    const html = renderToStaticMarkup(<FileExtensionIcon path={path} />);
    expect(html).toContain(`data-file-icon="${expected}"`);
  });

  it('renders folder icon when isFolder is true and recognizes extensionless filenames', () => {
    expect(getFileIconKind('src/suzent/acp', true)).toBe('folder');
    expect(renderToStaticMarkup(<FileExtensionIcon path="src/suzent/acp" isFolder />)).toContain(
      'data-file-icon="folder"'
    );
    expect(isKnownExtensionlessFile('d:/repo/Dockerfile')).toBe(true);
    expect(isKnownExtensionlessFile('d:/repo/Makefile')).toBe(true);
    expect(isKnownExtensionlessFile('d:/repo/src/acp')).toBe(false);
  });
});
