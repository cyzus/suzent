import React from 'react';
import {
  COMMAND_ICON_CLASS,
  COMMAND_ICON_PATH,
  MENTION_CHIP_CLASS,
  MENTION_ICON_STROKE,
  MENTION_LABEL_CLASS,
  commandLabel,
} from './mentionChip';

/** A slash command in a sent message, matching its chip in the composer. */
export function CommandChip({ command }: { command: string }): React.ReactElement {
  const label = commandLabel(command);
  return (
    <span className={`${MENTION_CHIP_CLASS} cursor-default`} title={command}>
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
      <span className={MENTION_LABEL_CLASS}>
        {/* Takes no room, but copying the message still copies the whole command. */}
        <span className="text-[0px]">{command.slice(0, -label.length)}</span>
        {label}
      </span>
    </span>
  );
}
