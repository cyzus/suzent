import React from 'react';

/** Live-conversation glyph (a waveform), kept apart from the dictation mic. */
export function VoiceModeIcon({
  className = 'h-5 w-5',
}: {
  className?: string;
}): React.ReactElement {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M4 10v4M8 6.5v11M12 9v6M16 4.5v15M20 10v4" />
    </svg>
  );
}
