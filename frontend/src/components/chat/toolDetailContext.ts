import { createContext, useContext } from 'react';

/**
 * Loads a finished tool call's full result metadata by its id, or null when it
 * cannot. A loaded conversation leaves edit_file/write_file's whole-file
 * snapshots out (metadata.contents_omitted), so a diff that needs them asks for
 * the call here. Provided by ChatWindow for the chat it shows.
 */
export type ToolMetadataLoader = (toolCallId: string) => Promise<Record<string, unknown> | null>;

export const ToolDetailContext = createContext<ToolMetadataLoader | null>(null);

export function useToolMetadataLoader(): ToolMetadataLoader | null {
  return useContext(ToolDetailContext);
}
