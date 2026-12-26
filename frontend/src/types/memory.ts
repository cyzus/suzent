/**
 * Memory system types for frontend
 */

// Dynamic core memory blocks - supports any number of labels
export type CoreMemoryBlocks = Record<string, string>;

export type CoreMemoryLabel = string;

export interface ProjectContext {
  projectId: string;
  projectName: string;
  projectSlug: string;
  archived: boolean;
  chatCount: number;
  content: string;
  exists: boolean;
}

export interface ProjectContextsResponse {
  projects: ProjectContext[];
}

export interface RepositoryContextProject {
  projectId: string | null;
  projectName: string;
  content: string;
  exists: boolean;
  path: string;
  virtualPath: string;
}

export interface RepositoryInstruction {
  name: string;
  content: string;
  source: 'repository' | 'working';
  path: string;
  virtualPath: string | null;
}

export interface RepositoryContextResponse {
  project: RepositoryContextProject;
  instructions: RepositoryInstruction[];
}

export interface ArchivalMemory {
  id: string;
  content: string;
  created_at: string;
  importance: number;
  access_count: number;
  metadata: Record<string, any>;
  similarity?: number;
}

export interface MemoryStats {
  total_memories: number;
  avg_importance: number;
  max_importance: number;
  min_importance: number;
  total_accesses: number;
  avg_access_count: number;
  importance_distribution: {
    high?: number;
    medium?: number;
    low?: number;
  };
  utilized_memories?: number;
  utilization_rate?: number;
  recently_accessed_memories_7d?: number;
  recent_activity_rate_7d?: number;
  cold_memories?: number;
  cold_memory_ratio?: number;
  access_distribution?: {
    unaccessed?: number;
    light?: number;
    engaged?: number;
  };
}

export interface MemorySearchResponse {
  memories: ArchivalMemory[];
  count: number;
  offset: number;
  limit: number;
  /** Size of the whole matching set. Absent for relevance searches, which have no total. */
  total?: number;
  /** Only returned when facets were asked for — i.e. on the first page. */
  facets?: MemoryFacets;
}

/**
 * Counts the filter UI is drawn from. Computed before metadata filtering, so a
 * count never changes just because you ticked its own box.
 */
export interface MemoryFacets {
  source_types: Record<string, number>;
  categories: Record<string, number>;
  tags: Record<string, number>;
  /** user / experience / world, or `untyped` for records from before typed capture. */
  kinds?: Record<string, number>;
  /** The most common topics, largest first. */
  topics?: Record<string, number>;
}

/** Server-side ordering and filtering for the archival list. */
export interface ArchivalQueryOptions {
  orderBy?: 'created_at' | 'updated_at' | 'accessed_at' | 'importance' | 'access_count';
  orderDesc?: boolean;
  /** Half-open importance band: min inclusive, max exclusive. */
  minImportance?: number;
  maxImportance?: number;
  /** Metadata filters: OR within each list, AND across the three. */
  sourceTypes?: string[];
  categories?: string[];
  tags?: string[];
  kinds?: MemoryKind[];
  topics?: string[];
  /** Ask the server for facet counts; only worth it on the first page. */
  withFacets?: boolean;
}

export type MemoryKind = 'user' | 'experience' | 'world' | 'untyped';

/** Where a daily-log memory was captured; `chat_id` is null once the chat is gone. */
export interface MemoryOrigin {
  date: string;
  time: string | null;
  chat_id: string | null;
  title: string | null;
}

export interface RecentMemoryChanges {
  since: string;
  added: Partial<Record<MemoryKind, number>>;
  revised: { id: string; content: string }[];
  confirmed: { content: string; count: number; last: string }[];
}

/** Something the background tidy-up learned from past work, and where it learned it. */
export interface LearnedLesson {
  id: string;
  content: string;
  /** What was tried and how it went, in Markdown; empty when the page says no more. */
  detail: string;
  /** The vault page it is kept on. */
  page: string;
  learned_at: string;
  /** Conversations it came from that still exist. */
  sources: {
    chat_id: string;
    title: string;
    turn: number | null;
    date: string | null;
    note: string;
  }[];
}

/** A memory the latest turn was handed. */
export interface RecalledMemory {
  id: string;
  content: string;
  category: string | null;
  kind: string | null;
  /** The vault page it is an excerpt of; null for a fact from a conversation. */
  page: string | null;
  /** A fact that can be corrected or deleted on its own. */
  editable: boolean;
  /** What the turn said or ran shows signs of it. */
  used: boolean;
  /** Set when the excerpt is a lesson the background tidy-up learned. */
  lesson: LearnedLesson | null;
}

/** What one chat did with memory: the latest turn's recall and the facts it saved. */
export interface ChatMemoryActivity {
  recalled: {
    items: RecalledMemory[];
    updated_at: string | null;
  } | null;
  saved: {
    date: string;
    time: string;
    category: string;
    kind: string | null;
    content: string;
    revision: boolean;
  }[];
}

export interface SessionStateResponse {
  session_id: string;
  state: Record<string, unknown>;
}

export interface DailyLogResponse {
  date: string;
  content: string;
  size_bytes: number;
}

export interface DailyLogListResponse {
  dates: string[];
  count: number;
}

export interface MemoryFileResponse {
  content: string;
  size_bytes: number;
}

export interface ReindexResponse {
  success: boolean;
  stats: Record<string, unknown>;
}

export interface DreamRunResult {
  ran?: boolean;
  started?: boolean;
  changed?: boolean;
  advanced?: boolean;
  skipped?: boolean;
  watermark?: string | null;
  target?: string | null;
  reason?: string;
  /** Phase that produced this result ('lint' for the editorial pass). */
  phase?: string;
  /** Lint-phase success flag. */
  ok?: boolean;
  /** The agent's own one-paragraph summary of what it did this run. */
  summary?: string;
}

export interface DreamStatus {
  active: boolean;
  available: boolean;
  enabled: boolean;
  running: boolean;
  phase?:
    'idle' | 'queued' | 'preparing' | 'running_agent' | 'running_lint' | 'finalizing' | string;
  reason?: string;
  watermark?: string | null;
  pending_dates?: string[];
  pending_count?: number;
  pending_facts?: number;
  pending_confirmations?: number;
  archive_count?: number;
  consolidated_count?: number;
  progress_percent?: number;
  next_batch_end?: string | null;
  last_attempt_at?: number | null;
  last_started_at?: string | null;
  last_finished_at?: string | null;
  last_result?: DreamRunResult | null;
  last_ingest_finished_at?: string | null;
  last_ingest_result?: DreamRunResult | null;
  last_lint_finished_at?: string | null;
  last_lint_result?: DreamRunResult | null;
  failures?: Record<string, number>;
  min_facts?: number;
  min_hours?: number;
  max_days?: number;
  lint_enabled?: boolean;
  lint_last_run?: string | null;
  lint_days_since?: number | null;
  lint_due?: boolean;
  lint_min_days?: number;
}

export interface DreamConsolidateResponse {
  success: boolean;
  result: DreamRunResult;
}

/** A visible file in the memory vault (hidden folders are never listed). */
export interface VaultFile {
  path: string;
  size: number;
  modified: number;
  /** A copy a sync app left when two computers changed the same page. */
  conflict: boolean;
  /** Stored only in the cloud drive, not downloaded to this computer. */
  onlineOnly: boolean;
}

export interface VaultFilesResponse {
  files: VaultFile[];
  truncated: boolean;
}

export interface VaultPage {
  path: string;
  /** null when the file is binary or too large to show. */
  content: string | null;
  size: number;
  modified: number;
  /** Each link target written in the page, mapped to the vault file it opens. */
  links: Record<string, string | null>;
  backlinks: string[] | null;
}

export interface VaultSearchResult {
  path: string;
  snippet: string;
}

export interface VaultCommit {
  sha: string;
  subject: string;
  author: string;
  date: string;
  device: string;
  chat: string | null;
}

export interface VaultPageChange extends VaultCommit {
  added: number;
  deleted: number;
}

export interface VaultPageHistory {
  available: boolean;
  changes: VaultPageChange[];
}
