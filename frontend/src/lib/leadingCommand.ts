import type { SlashCommand } from '../hooks/useSlashCommands';

/**
 * The command a message starts with, as typed, or null when it is ordinary
 * text. `/skill` takes its skill name with it: together they say what runs.
 */
export function leadingCommand(text: string, commands: SlashCommand[]): string | null {
  const word = /^\/\S+/.exec(text)?.[0];
  if (!word) return null;
  const command = commands.find((c) =>
    c.aliases.some((a) => a.toLowerCase() === word.toLowerCase())
  );
  if (!command) return null;
  // More words than the command takes make the message a sentence for the agent.
  const words = text.slice(word.length).split(/\s+/).filter(Boolean);
  if (command.max_words != null && words.length > command.max_words) return null;
  if (command.name === 'skill') return /^\/\S+ +\S+/.exec(text)?.[0] ?? word;
  return word;
}
