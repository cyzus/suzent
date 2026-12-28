/**
 * Memory API client functions
 */

import type {
  CoreMemoryBlocks,
  CoreMemoryLabel,
  MemoryStats,
  MemorySearchResponse,
  ArchivalQueryOptions,
  SessionStateResponse,
  MemoryOrigin,
  RecentMemoryChanges,
  LearnedLesson,
  ChatMemoryActivity,
  DailyLogResponse,
  DailyLogListResponse,
  MemoryFileResponse,
  ReindexResponse,
  DreamConsolidateResponse,
  DreamStatus,
  ProjectContext,
  ProjectContextsResponse,
  RepositoryContextResponse,
  VaultFilesResponse,
  VaultPage,
  VaultPageHistory,
  VaultSearchResult,
} from '../types/memory';
import { getApiBase } from './api';

const memoryEndpoint = () => `${getApiBase()}/memory`;

async function errorText(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { error?: string };
    if (data.error) return data.error;
  } catch {
    // Not JSON: fall back to the status line.
  }
  return response.statusText || `HTTP ${response.status}`;
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(await errorText(response));
  return (await response.json()) as T;
}

function recalledMemoryUrl(chatId: string, memoryId: string): string {
  return `${memoryEndpoint()}/chat/${encodeURIComponent(chatId)}/recalled/${encodeURIComponent(memoryId)}`;
}

export const memoryApi = {
  /**
   * Get all core memory blocks
   */
  async getCoreMemory(
    userId: string = 'default-user',
    chatId?: string | null
  ): Promise<CoreMemoryBlocks> {
    const params = new URLSearchParams({ user_id: userId });
    if (chatId) {
      params.set('chat_id', chatId);
    }
    const response = await fetch(`${memoryEndpoint()}/core?${params}`);
    if (!response.ok) {
      throw new Error(`Failed to fetch core memory: ${response.statusText}`);
    }
    const data = await response.json();
    return data.blocks;
  },

  /**
   * Update a specific core memory block
   */
  async updateCoreMemoryBlock(
    label: CoreMemoryLabel,
    content: string,
    userId: string = 'default-user'
  ): Promise<void> {
    const response = await fetch(`${memoryEndpoint()}/core`, {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        label,
        content,
        user_id: userId,
      }),
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ error: response.statusText }));
      throw new Error(error.error || 'Failed to update core memory block');
    }
  },

  async getProjectContexts(): Promise<ProjectContext[]> {
    const response = await fetch(`${memoryEndpoint()}/project-contexts`);
    if (!response.ok) {
      throw new Error(`Failed to fetch project contexts: ${response.statusText}`);
    }
    const data: ProjectContextsResponse = await response.json();
    return data.projects;
  },

  async updateProjectContext(projectId: string, content: string): Promise<void> {
    const response = await fetch(
      `${memoryEndpoint()}/project-contexts/${encodeURIComponent(projectId)}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      }
    );
    if (!response.ok) {
      const error = await response.json().catch(() => ({ error: response.statusText }));
      throw new Error(error.error || 'Failed to update project context');
    }
  },

  async getRepositoryContext(chatId: string): Promise<RepositoryContextResponse> {
    const response = await fetch(
      `${memoryEndpoint()}/repository-context?chat_id=${encodeURIComponent(chatId)}`
    );
    if (!response.ok) {
      throw new Error(`Failed to fetch repository context: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Search archival memories
   */
  async searchArchivalMemory(
    query: string = '',
    userId: string = 'default-user',
    limit: number = 20,
    offset: number = 0,
    options: ArchivalQueryOptions = {}
  ): Promise<MemorySearchResponse> {
    const params = new URLSearchParams({
      user_id: userId,
      limit: limit.toString(),
      offset: offset.toString(),
    });

    if (query) {
      params.set('query', query);
    }
    if (options.orderBy) {
      params.set('order_by', options.orderBy);
    }
    if (options.orderDesc !== undefined) {
      params.set('order_desc', options.orderDesc ? 'true' : 'false');
    }
    if (options.minImportance !== undefined) {
      params.set('min_importance', options.minImportance.toString());
    }
    if (options.maxImportance !== undefined) {
      params.set('max_importance', options.maxImportance.toString());
    }
    if (options.sourceTypes?.length) {
      params.set('source_types', options.sourceTypes.join(','));
    }
    if (options.categories?.length) {
      params.set('categories', options.categories.join(','));
    }
    if (options.tags?.length) {
      params.set('tags', options.tags.join(','));
    }
    if (options.kinds?.length) {
      params.set('kinds', options.kinds.join(','));
    }
    if (options.topics?.length) {
      params.set('topics', options.topics.join(','));
    }
    if (options.withFacets) {
      params.set('facets', 'true');
    }

    const response = await fetch(`${memoryEndpoint()}/archival?${params}`);
    if (!response.ok) {
      throw new Error(`Failed to search archival memory: ${response.statusText}`);
    }

    return await response.json();
  },

  /**
   * Delete an archival memory by ID
   */
  async deleteArchivalMemory(memoryId: string): Promise<void> {
    const response = await fetch(`${memoryEndpoint()}/archival/${encodeURIComponent(memoryId)}`, {
      method: 'DELETE',
    });

    if (!response.ok) {
      throw new Error(`Failed to delete memory: ${response.statusText}`);
    }
  },

  /**
   * Get memory statistics
   */
  async getMemoryStats(userId: string = 'default-user'): Promise<MemoryStats> {
    const response = await fetch(`${memoryEndpoint()}/stats?user_id=${encodeURIComponent(userId)}`);
    if (!response.ok) {
      throw new Error(`Failed to fetch memory stats: ${response.statusText}`);
    }

    return await response.json();
  },

  // --- Session & Memory File APIs (Phase 6) ---

  /**
   * List all available daily memory log dates
   */
  async listDailyLogs(): Promise<DailyLogListResponse> {
    const response = await fetch(`${memoryEndpoint()}/daily`);
    if (!response.ok) {
      throw new Error(`Failed to list daily logs: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Get a specific daily memory log by date
   */
  async getDailyLog(date: string): Promise<DailyLogResponse> {
    const response = await fetch(`${memoryEndpoint()}/daily/${encodeURIComponent(date)}`);
    if (!response.ok) {
      throw new Error(`Failed to fetch daily log: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Get the curated MEMORY.md content
   */
  async getMemoryFile(): Promise<MemoryFileResponse> {
    const response = await fetch(`${memoryEndpoint()}/file`);
    if (!response.ok) {
      throw new Error(`Failed to fetch MEMORY.md: ${response.statusText}`);
    }
    return await response.json();
  },

  /** The conversation a daily-log memory came from, or null when it cannot be traced. */
  async getMemoryOrigin(memoryId: string): Promise<MemoryOrigin | null> {
    const response = await fetch(
      `${memoryEndpoint()}/archival/${encodeURIComponent(memoryId)}/origin`
    );
    if (response.status === 404) return null;
    if (!response.ok) {
      throw new Error(`Failed to trace memory: ${response.statusText}`);
    }
    return await response.json();
  },

  /** What memory picked up, corrected and had confirmed in the last `days`. */
  async getRecentChanges(days: number = 7): Promise<RecentMemoryChanges> {
    const response = await fetch(`${memoryEndpoint()}/recent?days=${days}`);
    if (!response.ok) {
      throw new Error(`Failed to load recent changes: ${response.statusText}`);
    }
    return await response.json();
  },

  /** What the background tidy-up learned in the last `days`, newest first. */
  async getLearnedLessons(days: number = 7): Promise<LearnedLesson[]> {
    const { lessons } = await getJson<{ lessons: LearnedLesson[] }>(
      `${memoryEndpoint()}/lessons?days=${days}`
    );
    return lessons;
  },

  /** Take a wrong lesson off its page and keep it from being learned again. */
  async withdrawLesson(id: string): Promise<void> {
    const response = await fetch(`${memoryEndpoint()}/lessons/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    if (!response.ok) throw new Error(await errorText(response));
  },

  /**
   * Get mirrored agent state for a session
   */
  async getSessionState(sessionId: string): Promise<SessionStateResponse> {
    const response = await fetch(`${getApiBase()}/session/${encodeURIComponent(sessionId)}/state`);
    if (!response.ok) {
      throw new Error(`Failed to fetch session state: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Trigger re-index of markdown memories into LanceDB
   */
  async reindexMemories(clearExisting: boolean = false): Promise<ReindexResponse> {
    const response = await fetch(`${memoryEndpoint()}/reindex`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ clear_existing: clearExisting }),
    });
    if (!response.ok) {
      throw new Error(`Failed to reindex memories: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Get background dream consolidation status
   */
  async getChatMemoryActivity(chatId: string): Promise<ChatMemoryActivity> {
    const response = await fetch(`${memoryEndpoint()}/chat/${encodeURIComponent(chatId)}`);
    if (!response.ok) {
      throw new Error(`Failed to load chat memory activity: ${response.statusText}`);
    }
    return await response.json();
  },

  /** Correct a fact the latest turn was handed; the old wording stops being recalled. */
  async reviseRecalledMemory(chatId: string, memoryId: string, content: string): Promise<void> {
    const response = await fetch(recalledMemoryUrl(chatId, memoryId), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    });
    if (!response.ok) throw new Error(await errorText(response));
  },

  /** Delete a fact the latest turn was handed and keep it from being saved again. */
  async deleteRecalledMemory(chatId: string, memoryId: string): Promise<void> {
    const response = await fetch(recalledMemoryUrl(chatId, memoryId), { method: 'DELETE' });
    if (!response.ok) throw new Error(await errorText(response));
  },

  async listVaultFiles(): Promise<VaultFilesResponse> {
    return getJson(`${memoryEndpoint()}/notebook/files`);
  },

  async getVaultPage(path: string, includeBacklinks = true): Promise<VaultPage> {
    const params = new URLSearchParams({ path, backlinks: includeBacklinks ? '1' : '0' });
    return getJson(`${memoryEndpoint()}/notebook/page?${params}`);
  },

  async saveVaultPage(
    path: string,
    original: string,
    content: string
  ): Promise<{ status: number; links?: Record<string, string | null>; modified?: number }> {
    const response = await fetch(`${memoryEndpoint()}/notebook/page`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, original, content }),
    });
    if (!response.ok) return { status: response.status };
    const body = (await response.json().catch(() => ({}))) as {
      links?: Record<string, string | null>;
      modified?: number;
    };
    return {
      status: response.status,
      links: body.links,
      modified: body.modified,
    };
  },

  async searchVault(query: string): Promise<VaultSearchResult[]> {
    const data = await getJson<{ results: VaultSearchResult[] }>(
      `${memoryEndpoint()}/notebook/search?q=${encodeURIComponent(query)}`
    );
    return data.results;
  },

  async getVaultPageHistory(path: string): Promise<VaultPageHistory> {
    return getJson(`${memoryEndpoint()}/notebook/history?path=${encodeURIComponent(path)}`);
  },

  async getVaultPageChange(path: string, rev: string): Promise<{ patch: string }> {
    const params = new URLSearchParams({ path, rev });
    return getJson(`${memoryEndpoint()}/notebook/change?${params}`);
  },

  async restoreVaultPage(path: string, rev: string): Promise<void> {
    const response = await fetch(`${memoryEndpoint()}/notebook/restore`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, rev }),
    });
    if (!response.ok) throw new Error(await errorText(response));
  },

  async getDreamStatus(): Promise<DreamStatus> {
    const response = await fetch(`${memoryEndpoint()}/dream/status`);
    if (!response.ok) {
      throw new Error(`Failed to fetch dream status: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Trigger dream consolidation now
   */
  async consolidateMemory(): Promise<DreamConsolidateResponse> {
    const response = await fetch(`${memoryEndpoint()}/consolidate`, {
      method: 'POST',
    });
    if (!response.ok) {
      throw new Error(`Failed to consolidate memory: ${response.statusText}`);
    }
    return await response.json();
  },

  /**
   * Trigger dream lint now
   */
  async lintMemory(): Promise<DreamConsolidateResponse> {
    const response = await fetch(`${memoryEndpoint()}/lint`, {
      method: 'POST',
    });
    if (!response.ok) {
      throw new Error(`Failed to lint memory: ${response.statusText}`);
    }
    return await response.json();
  },
};
