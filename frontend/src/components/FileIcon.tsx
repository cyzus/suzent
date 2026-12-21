import {
  DocumentTextIcon,
  DocumentIcon,
  FolderIcon,
  TableCellsIcon,
  CodeBracketIcon,
  CommandLineIcon,
  Cog6ToothIcon,
  PhotoIcon,
  VideoCameraIcon,
  MusicalNoteIcon,
  ArchiveBoxIcon,
  CircleStackIcon,
} from '@heroicons/react/24/outline';
import { getFileIconKind } from '../lib/fileUtils';

interface FileExtensionIconProps {
  path: string;
  isFolder?: boolean;
  className?: string;
}

export function FileExtensionIcon({
  path,
  isFolder = false,
  className = 'w-3.5 h-3.5 shrink-0',
}: FileExtensionIconProps) {
  const kind = getFileIconKind(path, isFolder);

  switch (kind) {
    case 'folder':
      return (
        <FolderIcon
          data-file-icon="folder"
          className={`${className} stroke-[1.75] text-amber-600 dark:text-amber-400`}
          aria-hidden="true"
        />
      );
    case 'python':
      return (
        <svg viewBox="0 0 16 16" data-file-icon="python" className={className} aria-hidden="true">
          <path
            className="fill-[#3572A5] dark:fill-sky-400"
            d="M7.9 1.5c-3.1 0-2.9 1.35-2.9 1.35l.01 1.4h3v.42H3.85S1.5 4.4 1.5 7.6s1.8 3.1 1.8 3.1h1.08V9.2s-.06-1.8 1.77-1.8h3.05s1.71.03 1.71-1.65V3.18S11.17 1.5 7.9 1.5zm-1.68.98a.55.55 0 1 1 0 1.1.55.55 0 0 1 0-1.1z"
          />
          <path
            className="fill-[#C99A17] dark:fill-amber-400"
            d="M8.1 14.5c3.1 0 2.9-1.35 2.9-1.35l-.01-1.4h-3v-.42h4.16s2.35.27 2.35-2.93-1.8-3.1-1.8-3.1h-1.08v1.5s.06 1.8-1.77 1.8H6.8s-1.71-.03-1.71 1.65v2.57S4.83 14.5 8.1 14.5zm1.68-.98a.55.55 0 1 1 0-1.1.55.55 0 0 1 0 1.1z"
          />
        </svg>
      );
    case 'typescript':
      return (
        <svg
          viewBox="0 0 16 16"
          data-file-icon="typescript"
          className={className}
          aria-hidden="true"
        >
          <rect
            x="1.5"
            y="1.5"
            width="13"
            height="13"
            className="fill-[#3178C6] dark:fill-sky-500"
          />
          <path
            fill="none"
            stroke="#ffffff"
            strokeWidth="1.35"
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M3.8 6.2H7.8M5.8 6.2V11.5M12.3 6.9C12 6.3 11.3 6.1 10.6 6.2C9.7 6.3 9.2 6.8 9.2 7.5C9.2 8.2 9.8 8.5 10.8 8.8C11.8 9.1 12.4 9.5 12.4 10.3C12.4 11.1 11.7 11.6 10.7 11.6C9.8 11.6 9.2 11.2 9 10.7"
          />
        </svg>
      );
    case 'react':
      return (
        <svg
          viewBox="0 0 16 16"
          data-file-icon="react"
          className={`${className} text-cyan-600 dark:text-cyan-400`}
          aria-hidden="true"
        >
          <circle cx="8" cy="8" r="1.4" fill="currentColor" />
          <g fill="none" stroke="currentColor" strokeWidth="1.15">
            <ellipse cx="8" cy="8" rx="6.2" ry="2.45" />
            <ellipse cx="8" cy="8" rx="6.2" ry="2.45" transform="rotate(60 8 8)" />
            <ellipse cx="8" cy="8" rx="6.2" ry="2.45" transform="rotate(120 8 8)" />
          </g>
        </svg>
      );
    case 'javascript':
      return (
        <svg
          viewBox="0 0 16 16"
          data-file-icon="javascript"
          className={className}
          aria-hidden="true"
        >
          <rect
            x="1.5"
            y="1.5"
            width="13"
            height="13"
            className="fill-[#D4A017] dark:fill-amber-400"
          />
          <path
            fill="none"
            stroke="#171717"
            strokeWidth="1.35"
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M6.8 6.2V10.1C6.8 11 6.2 11.5 5.4 11.5C4.7 11.5 4.2 11.1 4 10.6M12.3 6.9C12 6.3 11.3 6.1 10.6 6.2C9.7 6.3 9.2 6.8 9.2 7.5C9.2 8.2 9.8 8.5 10.8 8.8C11.8 9.1 12.4 9.5 12.4 10.3C12.4 11.1 11.7 11.6 10.7 11.6C9.8 11.6 9.2 11.2 9 10.7"
          />
        </svg>
      );
    case 'json':
      return (
        <svg
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          data-file-icon="json"
          className={`${className} text-amber-600 dark:text-amber-400`}
          aria-hidden="true"
        >
          <path d="M6.2 2.75C5 2.75 4.5 3.3 4.5 4.3V6.3C4.5 7.2 3.9 7.8 3 8C3.9 8.2 4.5 8.8 4.5 9.7V11.7C4.5 12.7 5 13.25 6.2 13.25" />
          <path d="M9.8 2.75C11 2.75 11.5 3.3 11.5 4.3V6.3C11.5 7.2 12.1 7.8 13 8C12.1 8.2 11.5 8.8 11.5 9.7V11.7C11.5 12.7 11 13.25 9.8 13.25" />
        </svg>
      );
    case 'markdown':
      return (
        <svg
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.25"
          strokeLinecap="round"
          strokeLinejoin="round"
          data-file-icon="markdown"
          className={`${className} text-slate-600 dark:text-slate-300`}
          aria-hidden="true"
        >
          <rect x="1.5" y="3" width="13" height="10" />
          <path d="M3.7 10.2V5.8L5.7 8.1L7.7 5.8V10.2M11.3 5.8V10.2M9.8 8.7L11.3 10.2L12.8 8.7" />
        </svg>
      );
    case 'css':
      return (
        <svg
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          data-file-icon="css"
          className={`${className} text-indigo-600 dark:text-indigo-400`}
          aria-hidden="true"
        >
          <path d="M5.75 2.75L4.5 13.25M11.5 2.75L10.25 13.25M2.75 6H13.5M2.5 10H13.25" />
        </svg>
      );
    case 'html':
      return (
        <CodeBracketIcon
          data-file-icon="html"
          className={`${className} stroke-[1.75] text-orange-600 dark:text-orange-400`}
          aria-hidden="true"
        />
      );
    case 'shell':
      return (
        <CommandLineIcon
          data-file-icon="shell"
          className={`${className} stroke-[1.75] text-emerald-600 dark:text-emerald-400`}
          aria-hidden="true"
        />
      );
    case 'config':
      return (
        <Cog6ToothIcon
          data-file-icon="config"
          className={`${className} stroke-[1.75] text-violet-600/85 dark:text-violet-400`}
          aria-hidden="true"
        />
      );
    case 'rust':
      return (
        <CodeBracketIcon
          data-file-icon="rust"
          className={`${className} stroke-[1.75] text-orange-700 dark:text-orange-400`}
          aria-hidden="true"
        />
      );
    case 'go':
      return (
        <CodeBracketIcon
          data-file-icon="go"
          className={`${className} stroke-[1.75] text-cyan-700 dark:text-cyan-400`}
          aria-hidden="true"
        />
      );
    case 'code':
      return (
        <CodeBracketIcon
          data-file-icon="code"
          className={`${className} stroke-[1.75] text-sky-700/85 dark:text-sky-400`}
          aria-hidden="true"
        />
      );
    case 'database':
      return (
        <CircleStackIcon
          data-file-icon="database"
          className={`${className} stroke-[1.75] text-teal-600 dark:text-teal-400`}
          aria-hidden="true"
        />
      );
    case 'spreadsheet':
      return (
        <TableCellsIcon
          data-file-icon="spreadsheet"
          className={`${className} stroke-[1.75] text-emerald-600 dark:text-emerald-400`}
          aria-hidden="true"
        />
      );
    case 'pdf':
      return (
        <DocumentTextIcon
          data-file-icon="pdf"
          className={`${className} stroke-[1.75] text-red-600/85 dark:text-red-400`}
          aria-hidden="true"
        />
      );
    case 'image':
      return (
        <PhotoIcon
          data-file-icon="image"
          className={`${className} stroke-[1.75] text-purple-600/85 dark:text-purple-400`}
          aria-hidden="true"
        />
      );
    case 'video':
      return (
        <VideoCameraIcon
          data-file-icon="video"
          className={`${className} stroke-[1.75] text-pink-600/85 dark:text-pink-400`}
          aria-hidden="true"
        />
      );
    case 'audio':
      return (
        <MusicalNoteIcon
          data-file-icon="audio"
          className={`${className} stroke-[1.75] text-fuchsia-600/85 dark:text-fuchsia-400`}
          aria-hidden="true"
        />
      );
    case 'archive':
      return (
        <ArchiveBoxIcon
          data-file-icon="archive"
          className={`${className} stroke-[1.75] text-amber-700/85 dark:text-amber-400`}
          aria-hidden="true"
        />
      );
    case 'text':
      return (
        <DocumentTextIcon
          data-file-icon="text"
          className={`${className} stroke-[1.75] text-neutral-500 dark:text-zinc-400`}
          aria-hidden="true"
        />
      );
    default:
      return (
        <DocumentIcon
          data-file-icon="file"
          className={`${className} stroke-[1.75] text-neutral-500 dark:text-zinc-400`}
          aria-hidden="true"
        />
      );
  }
}

interface FileIconProps {
  mimeType: string;
  className?: string;
}

export function FileIcon({ mimeType, className = 'w-4 h-4' }: FileIconProps) {
  const getIcon = () => {
    // PDF
    if (mimeType === 'application/pdf') {
      return <DocumentTextIcon className={className} />;
    }

    // Documents
    if (
      mimeType.includes('word') ||
      mimeType.includes('document') ||
      mimeType === 'application/vnd.oasis.opendocument.text'
    ) {
      return <DocumentTextIcon className={className} />;
    }

    // Spreadsheets
    if (mimeType.includes('sheet') || mimeType.includes('excel') || mimeType === 'text/csv') {
      return <TableCellsIcon className={className} />;
    }

    // Presentations
    if (mimeType.includes('presentation') || mimeType.includes('powerpoint')) {
      return <DocumentTextIcon className={className} />;
    }

    // Code files
    if (
      mimeType.includes('javascript') ||
      mimeType.includes('typescript') ||
      mimeType.includes('python') ||
      mimeType.includes('java') ||
      mimeType.includes('c++') ||
      mimeType.includes('rust') ||
      mimeType.includes('go') ||
      mimeType === 'text/html' ||
      mimeType === 'text/css' ||
      mimeType === 'application/xml' ||
      mimeType === 'text/x-python' ||
      mimeType === 'text/x-java' ||
      mimeType === 'text/x-c' ||
      mimeType === 'text/x-rust'
    ) {
      return <CodeBracketIcon className={className} />;
    }

    // JSON
    if (mimeType === 'application/json') {
      return <CodeBracketIcon className={className} />;
    }

    // Images
    if (mimeType.startsWith('image/')) {
      return <PhotoIcon className={className} />;
    }

    // Videos
    if (mimeType.startsWith('video/')) {
      return <VideoCameraIcon className={className} />;
    }

    // Audio
    if (mimeType.startsWith('audio/')) {
      return <MusicalNoteIcon className={className} />;
    }

    // Archives
    if (
      mimeType.includes('zip') ||
      mimeType.includes('rar') ||
      mimeType.includes('tar') ||
      mimeType.includes('7z') ||
      mimeType.includes('gzip') ||
      mimeType.includes('compress')
    ) {
      return <ArchiveBoxIcon className={className} />;
    }

    // Databases
    if (mimeType.includes('sqlite') || mimeType.includes('database')) {
      return <CircleStackIcon className={className} />;
    }

    // Plain text
    if (mimeType.startsWith('text/')) {
      return <DocumentTextIcon className={className} />;
    }

    // Default
    return <DocumentIcon className={className} />;
  };

  return getIcon();
}
