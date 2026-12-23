/** Whether a message is the bare `/fork` command, not a sentence starting with it. */
export function isForkCommand(message: string): boolean {
  return message.trim().toLowerCase() === '/fork';
}
