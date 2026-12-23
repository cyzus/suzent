/**
 * File utility functions and constants
 */

// File type categories
export const FILE_TYPES = {
  IMAGE: ['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp'],
  PDF: ['pdf'],
  VIDEO: ['mp4', 'mov', 'webm', 'm4v'],
  AUDIO: ['mp3', 'wav', 'ogg', 'm4a', 'aac', 'flac', 'opus'],
  HTML: ['html', 'htm'],
  MARKDOWN: ['md'],
  MERMAID: ['mermaid'],
  CODE: ['js', 'jsx', 'ts', 'tsx', 'py', 'json', 'yml', 'yaml', 'css', 'xml', 'sh'],
} as const;

// Combined file types for specific use cases
export const BINARY_SERVED_FILES = [
  ...FILE_TYPES.PDF,
  ...FILE_TYPES.IMAGE,
  ...FILE_TYPES.VIDEO,
  ...FILE_TYPES.AUDIO,
  ...FILE_TYPES.HTML,
] as const;

/**
 * Extract file extension from filename
 */
export function getFileExtension(filename: string): string {
  return filename.split('.').pop()?.toLowerCase() || '';
}

/**
 * Check if file is an image
 */
export function isImageFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.IMAGE.includes(ext as any);
}

/**
 * Check if file is a video the webview can play
 */
export function isVideoFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.VIDEO.includes(ext as any);
}

/**
 * Check if file is audio the webview can play
 */
export function isAudioFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.AUDIO.includes(ext as any);
}

/**
 * Check if file is a PDF
 */
export function isPdfFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.PDF.includes(ext as any);
}

/**
 * Check if file is HTML
 */
export function isHtmlFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.HTML.includes(ext as any);
}

/**
 * Check if file is Markdown
 */
export function isMarkdownFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.MARKDOWN.includes(ext as any);
}

/**
 * Check if file is Mermaid diagram
 */
export function isMermaidFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.MERMAID.includes(ext as any);
}

/**
 * Check if file is a code file
 */
export function isCodeFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return FILE_TYPES.CODE.includes(ext as any);
}

/**
 * Check if file should be served directly (not fetched as text)
 * Includes: images, PDFs, HTML
 */
export function isBinaryServedFile(filename: string): boolean {
  const ext = getFileExtension(filename);
  return BINARY_SERVED_FILES.includes(ext as any);
}

/**
 * Get programming language for syntax highlighting
 */
export const getLanguageForFile = (filePath: string): string => {
  const ext = filePath.split('.').pop()?.toLowerCase();
  switch (ext) {
    case 'py':
      return 'python';
    case 'ts':
    case 'tsx':
      return 'typescript';
    case 'js':
    case 'jsx':
      return 'javascript';
    case 'htm':
    case 'html':
      return 'html';
    case 'css':
      return 'css';
    case 'json':
      return 'json';
    case 'md':
      return 'markdown';
    case 'sh':
    case 'bash':
      return 'shell';
    case 'yml':
    case 'yaml':
      return 'yaml';
    case 'toml':
      return 'toml';
    case 'sql':
      return 'sql';
    case 'rs':
      return 'rust';
    case 'go':
      return 'go';
    case 'c':
      return 'c';
    case 'xml':
      return 'xml';
    case 'cpp':
      return 'cpp';
    default:
      return 'plaintext';
  }
};

export type FileIconKind =
  | 'folder'
  | 'python'
  | 'typescript'
  | 'react'
  | 'javascript'
  | 'json'
  | 'markdown'
  | 'css'
  | 'html'
  | 'shell'
  | 'config'
  | 'rust'
  | 'go'
  | 'code'
  | 'database'
  | 'spreadsheet'
  | 'pdf'
  | 'image'
  | 'video'
  | 'audio'
  | 'archive'
  | 'text'
  | 'file';

const KNOWN_EXTENSIONLESS_FILES = new Set([
  'dockerfile',
  'makefile',
  'justfile',
  'procfile',
  'vagrantfile',
  'gemfile',
  'rakefile',
  'readme',
  'license',
  'licence',
  'changelog',
  'authors',
  'notice',
]);

export function isKnownExtensionlessFile(path: string): boolean {
  const name = path.replace(/\\/g, '/').replace(/\/+$/, '').split('/').pop()?.toLowerCase() ?? '';
  if (!name) return false;
  if (KNOWN_EXTENSIONLESS_FILES.has(name)) return true;
  return name.startsWith('dockerfile.');
}

export function getFileIconKind(path: string, isFolder = false): FileIconKind {
  if (isFolder) return 'folder';

  const normalized = path.replace(/\\/g, '/').replace(/\/+$/, '');
  const baseName = (normalized.split('/').pop() ?? '').toLowerCase();
  if (!baseName) return 'file';

  if (baseName === 'makefile' || baseName === 'justfile') return 'shell';
  if (
    baseName === 'dockerfile' ||
    baseName.startsWith('dockerfile.') ||
    baseName === '.env' ||
    baseName.startsWith('.env.') ||
    baseName === '.gitignore' ||
    baseName === '.gitattributes' ||
    baseName === '.dockerignore' ||
    baseName === '.editorconfig' ||
    baseName === '.npmrc' ||
    baseName === '.prettierrc' ||
    baseName === '.eslintrc' ||
    baseName.endsWith('.lock')
  ) {
    return 'config';
  }
  if (
    baseName === 'readme' ||
    baseName === 'license' ||
    baseName === 'licence' ||
    baseName === 'changelog'
  ) {
    return 'text';
  }

  const dotIdx = baseName.lastIndexOf('.');
  const ext = dotIdx > 0 ? baseName.slice(dotIdx + 1) : '';

  switch (ext) {
    case 'py':
    case 'pyi':
    case 'pyw':
    case 'ipynb':
      return 'python';
    case 'ts':
    case 'mts':
    case 'cts':
      return 'typescript';
    case 'tsx':
    case 'jsx':
      return 'react';
    case 'js':
    case 'mjs':
    case 'cjs':
      return 'javascript';
    case 'json':
    case 'jsonc':
    case 'jsonl':
      return 'json';
    case 'md':
    case 'mdx':
      return 'markdown';
    case 'css':
    case 'scss':
    case 'sass':
    case 'less':
      return 'css';
    case 'html':
    case 'htm':
    case 'xml':
    case 'xhtml':
      return 'html';
    case 'sh':
    case 'bash':
    case 'zsh':
    case 'fish':
    case 'ps1':
    case 'bat':
    case 'cmd':
      return 'shell';
    case 'yml':
    case 'yaml':
    case 'toml':
    case 'ini':
    case 'cfg':
    case 'conf':
    case 'env':
    case 'properties':
      return 'config';
    case 'rs':
      return 'rust';
    case 'go':
      return 'go';
    case 'c':
    case 'cc':
    case 'cpp':
    case 'cxx':
    case 'h':
    case 'hpp':
    case 'cs':
    case 'java':
    case 'kt':
    case 'kts':
    case 'swift':
    case 'rb':
    case 'php':
    case 'lua':
    case 'dart':
    case 'vue':
    case 'svelte':
    case 'graphql':
    case 'gql':
    case 'proto':
    case 'zig':
    case 'scala':
    case 'r':
      return 'code';
    case 'sql':
    case 'db':
    case 'sqlite':
    case 'sqlite3':
    case 'duckdb':
      return 'database';
    case 'csv':
    case 'tsv':
    case 'xls':
    case 'xlsx':
    case 'ods':
      return 'spreadsheet';
    case 'pdf':
      return 'pdf';
    case 'png':
    case 'jpg':
    case 'jpeg':
    case 'gif':
    case 'webp':
    case 'svg':
    case 'ico':
    case 'bmp':
    case 'avif':
      return 'image';
    case 'mp4':
    case 'mov':
    case 'webm':
    case 'm4v':
    case 'mkv':
    case 'avi':
      return 'video';
    case 'mp3':
    case 'wav':
    case 'ogg':
    case 'm4a':
    case 'aac':
    case 'flac':
    case 'opus':
      return 'audio';
    case 'zip':
    case 'tar':
    case 'gz':
    case 'tgz':
    case 'rar':
    case '7z':
    case 'bz2':
    case 'xz':
      return 'archive';
    case 'txt':
    case 'log':
    case 'rst':
    case 'doc':
    case 'docx':
    case 'rtf':
      return 'text';
    default:
      return 'file';
  }
}
