import React from 'react';
import {
  COMMAND_CHIP_CLASS,
  COMMAND_ICON_CLASS,
  COMMAND_ICON_PATH,
  COMMAND_LABEL_CLASS,
  MENTION_ICON_STROKE,
  commandLabel,
} from './mentionChip';

/** A slash command in a sent message, matching its chip in the composer. */
export function CommandChip({ command }: { command: string }): React.ReactElement {
  const label = commandLabel(command);
  return (
    <span className={`${COMMAND_CHIP_CLASS} bg-white cursor-default`} title={command}>
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth={MENTION_ICON_STROKE}
        aria-hidden="true"
        className={COMMAND_ICON_CLASS}
      >
        <path strokeLinecap="round" strokeLinejoin="round" d={COMMAND_ICON_PATH} />
      </svg>
      <span className={COMMAND_LABEL_CLASS}>
        {/* Takes no room, but copying the message still copies the whole command. */}
        <span className="text-[0px]">{command.slice(0, -label.length)}</span>
        {label}
      </span>
    </span>
  );
}
