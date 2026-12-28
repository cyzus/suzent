import type { AGUIPart } from './agui';
import type { CitationSource } from '../lib/streamEvents';

export interface ImageAttachment {
  id: string;
  data: string; // base64 encoded
  mime_type: string;
  filename: string;
  width?: number;
  height?: number;
}

export interface FileAttachment {
  id: string;
  filename: string;
  path: string; // Virtual path: /workspace/uploads/filename
  size: number; // Bytes
  mime_type: string;
  uploaded_at?: string;
  // Client-only: base64 image data captured at upload time so the optimistic
  // bubble can render instantly instead of flickering while the sandbox-serve
  // URL loads. Not persisted; absent after reload (serve URL is used then).
  preview_data?: string;
}

export interface RunTiming {
  run_id: string;
  started_at: string;
  finished_at: string;
  active_seconds?: number;
  unknown_wait?: boolean;
}

export interface Message {
  role: 'user' | 'assistant' | 'notice' | 'canvas_action' | 'system_triggered';
  content: string;
  timestamp?: string; // ISO 8601 timestamp when the message was created
  metadata?: { kind?: string; stage?: string; source?: string; [key: string]: unknown };
  model?: string; // Model used to produce an assistant message
  stepInfo?: string; // Step metadata like "Step: 1 | Input tokens: 100 | Output tokens: 50"
  parts?: AGUIPart[]; // Structured assistant display parts; content remains as fallback.
  _streaming_draft?: boolean; // Backend recovery snapshot for in-progress streams.
  _streaming_run_id?: string;
  _resumed_tool_call_ids?: string[];
  images?: ImageAttachment[]; // Optional image attachments
  files?: FileAttachment[]; // Optional file attachments
  raw_message_end_index?: number; // End-exclusive backend boundary for this rendered message
  // Latest timestamp of any server row folded into this bubble (tool results and
  // merged follow-up responses). `timestamp` marks when the turn's first model
  // response *began*, so it alone cannot measure how long the turn worked.
  turn_last_activity_at?: string;
  run_started_at?: string;
  run_finished_at?: string;
  run_active_seconds?: number;
  run_timings?: RunTiming[];
}
export interface AcpConfigOptionChoice {
  value: string;
  name: string;
  description?: string;
}

export interface AcpSessionConfigOption {
  id: string;
  name: string;
  category?: string;
  description?: string;
  type?: string;
  currentValue: string;
  options: AcpConfigOptionChoice[];
}

export interface ChatConfig {
  model: string;
  agent: string;
  tools: string[];
  denied_tools?: string[];
  mcp_urls?: string[] | Record<string, string>;
  mcp_enabled?: Record<string, boolean>;
  memory_enabled?: boolean;
  thinking?: ThinkingEffort;
  sandbox_enabled?: boolean;
  sandbox_volumes?: string[];
  tool_approval_policy?: Record<string, string>;
  permission_policies?: Record<string, Record<string, unknown>>;
  permission_mode?: PermissionMode;
  heartbeat_enabled?: boolean;
  heartbeat_interval_minutes?: number;
  heartbeat_instructions?: string;
  heartbeat_last_run_at?: string;
  platform?: string;
  cron_job_id?: number;
  forked_from_chat_id?: string;
  forked_from_chat_title?: string;
  forked_from_message_index?: number;
  acp_agent_id?: string;
  acp_agent_name?: string;
  acp_session_id?: string;
  acp_cwd?: string;
  acp_config_options?: AcpSessionConfigOption[];
  runtime?: 'native' | 'acp';
  isolation?: 'none' | 'worktree';
  worktree_path?: string | null;
  worktree_branch?: string | null;
  worktree_repo_root?: string | null;
  worktree_base_commit?: string | null;
}

export type PermissionMode = 'default' | 'auto' | 'full_access';

export function normalizePermissionMode(value: unknown): PermissionMode {
  return value === 'auto' || value === 'full_access' ? value : 'default';
}

/**
 * How hard the model should think before answering. 'auto' keeps whatever the
 * model does by default; the backend maps the rest onto pydantic-ai's unified
 * `thinking` setting and silently ignores it on models without reasoning.
 */
export type ThinkingEffort = 'auto' | 'off' | 'low' | 'medium' | 'high' | 'xhigh';

export type ThinkingSupport = 'effort' | 'toggle' | 'none';

/** Ordered low-to-high; 'auto' leads as the "no opinion" end of the ramp. */
export const THINKING_EFFORTS: ThinkingEffort[] = ['auto', 'off', 'low', 'medium', 'high', 'xhigh'];

export function normalizeThinkingEffort(value: unknown): ThinkingEffort {
  return THINKING_EFFORTS.includes(value as ThinkingEffort) ? (value as ThinkingEffort) : 'auto';
}

export interface ChatOutlineEntry {
  /** Raw end index, matching `Message.raw_message_end_index` once loaded. */
  index: number;
  role: 'user' | 'assistant' | 'trigger' | 'notice';
  text: string;
  reply?: string;
  timestamp?: string;
  files?: number;
  images?: number;
}

export interface Chat {
  projectId?: string | null;
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messages: Message[];
  totalMessages?: number;
  messageOffset?: number;
  hasMoreMessages?: boolean;
  earlierCitationSources?: CitationSource[];
  /** One entry per minimap tick for turns before the loaded page (initial tail load only). */
  earlierOutline?: ChatOutlineEntry[];
  config: ChatConfig;
  contextTokens?: number;
  contextUsage?: {
    input_tokens?: number;
    output_tokens?: number;
    total_tokens?: number;
    context_tokens?: number | null;
    context_limit?: number | null;
    cache_write_tokens?: number;
    cache_read_tokens?: number;
    requests?: number;
    details?: Record<string, number>;
    context_breakdown?: import('./contextUsage').ContextBreakdown | null;
  };
}

export interface ChatSummary {
  pinned?: boolean;
  archived?: boolean;
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
  lastMessage?: string;
  platform?: string;
  heartbeatEnabled?: boolean;
  lastResultAt?: string;
  isRunning?: boolean;
  unreadCount?: number;
  projectId?: string | null;
  projectSlug?: string | null;
  projectName?: string | null;
  parentChatId?: string | null;
  forkedFromChatId?: string | null;
  forkedFromChatTitle?: string | null;
  forkedFromMessageIndex?: number | null;
  acpAgentId?: string | null;
  acpAgentName?: string | null;
  acpSessionId?: string | null;
  /** Who started a chat that came from outside; absent for the user's own chats. */
  source?: ChatSource | null;
}

export type ChatSourceKind = 'chat_app' | 'circle' | 'editor' | 'suzent' | 'a2a';

export interface ChatSource {
  kind: ChatSourceKind;
  /** The circle, the ACP client or the chat app; empty for other Suzents and A2A. */
  group: string;
  /** Stable key for the group when its name can change (a circle's id). */
  group_id?: string;
}

export interface ChatKindCounts {
  you: number;
  scheduled: number;
  all: number;
}

export interface Project {
  id: string;
  name: string;
  slug: string;
  createdAt: string;
  lastActivityAt?: string;
  archived: boolean;
  chatCount: number;
  unreadChatCounts?: Record<string, number>;
  /** Default working directory for the project's chats, if set. */
  workingDirectory?: string | null;
  /** More folders mounted for every chat in the project. */
  extraFolders?: string[];
  /** True when workingDirectory belongs to a Git repository. */
  isGitRepo?: boolean;
}

export type GoalStatus = 'active' | 'paused' | 'completed' | 'cancelled';
// 'blocked' includes explicit waits and pending tasks with dependencies.
export type TaskStatus = 'pending' | 'in_progress' | 'completed' | 'blocked' | 'cancelled';

export interface Goal {
  id: number;
  projectId: string;
  chatId?: string | null;
  objective: string;
  status: GoalStatus;
  subgoals: string[];
  maxTurns?: number | null;
  turnsElapsed: number;
  createdAt?: string;
  updatedAt?: string;
  completedAt?: string | null;
}

export interface Task {
  id: number;
  projectId: string;
  chatId?: string | null;
  /** `step` is an item on one chat's own checklist; `task` is durable project work. */
  kind?: 'step' | 'task';
  title: string;
  description: string;
  activeForm?: string | null;
  waitingKind?: 'user' | 'dependency' | 'paused' | 'error' | null;
  waitingReason?: string | null;
  nextAction?: string | null;
  resultSummary?: string | null;
  resultPath?: string | null;
  status: TaskStatus;
  assignee?: string | null;
  blocks: number[];
  blockedBy: number[];
  createdAt?: string;
  updatedAt?: string;
  completedAt?: string | null;
  /** Present on the all-projects board, which labels each task by project and session. */
  projectName?: string;
  projectSlug?: string;
  chatTitle?: string | null;
  chatRunning?: boolean;
}

/** The saved model needs a key this computer doesn't have; chats use `using`. */
export interface ModelFallback {
  wanted: string;
  provider: string;
  using: string;
}

// Added: configuration options exposed by backend (derived from suzent.config.Config)
export interface ConfigOptions {
  title: string;
  models: string[];
  starredModels?: string[];
  defaultModel?: string | null; // first model from a provider with credentials; null if none configured
  modelFallback?: ModelFallback | null;
  agents: string[];
  tools: string[]; // full list of tool options
  defaultTools: string[]; // default enabled tools
  builtinTools?: string[]; // always equipped; the picker shows these locked on
  toolCapabilities?: ToolCapabilityOption[];
  codeTag: string; // CODE_TAG (e.g. <code>) so frontend can parse blocks consistently
  userId?: string; // backend-provided user identifier for memory system alignment
  globalSandboxVolumes?: string[]; // global volumes from config file
  sandboxEnabled?: boolean; // global sandbox enable setting
  defaultPermissionMode?: PermissionMode; // default permission mode for new chats
  resumeAfterRestart?: boolean; // continue runs a backend restart interrupted
  vectorMemoryEnabled?: boolean; // embedding-based memory search on this machine
  contextWindows?: Record<string, number>; // context budget per enabled model id
  modelThinkingSupport?: Record<string, ThinkingSupport>; // thinking control shape per model id
  maxContextTokens?: number; // last-resort fallback when the selected model is unknown
  userPreferences?: {
    // saved user preferences from database
    model: string;
    agent: string;
    tools: string[];
    memory_enabled: boolean;
    thinking?: ThinkingEffort;
    sandbox_enabled?: boolean;
    sandbox_volumes?: string[];
    code_mode?: boolean;
    embedding_model?: string;
    extraction_model?: string;
  };
}

export interface ToolOption {
  id: string;
  name: string;
  description: string;
  runtimeName: string;
  requiresApproval: boolean;
  /** Always equipped — the picker renders it checked and non-interactive. */
  builtin?: boolean;
  /**
   * Unchecked, a deferrable tool stays in the ToolSearch pool: the agent can
   * still find and load it mid-task. A non-deferrable one is genuinely off.
   */
  deferrable?: boolean;
}

export interface ToolCapabilityOption {
  id: string;
  label: string;
  description: string;
  tools: ToolOption[];
}

export interface AcpAgentDescriptor {
  id: string;
  name: string;
  description?: string;
  probe?: () => Promise<boolean>;
  install_command?: string[];
  login_command?: string[];
  /** Vendor install documentation — install routes are too plural to hardcode. */
  docs_url?: string | null;
  /** npm adapter this agent is launched through, when it runs via npx. */
  adapter_package?: string | null;
  /** 'ready' when the executable was found on PATH, else 'not_installed'. */
  status?: 'ready' | 'not_installed';
  executable_path?: string | null;
  /** True for agents shipped in the built-in registry. */
  builtin?: boolean;
  /** Auth status reported by the registry or on-disk probe (e.g. 'unknown', 'ok', 'missing'). */
  auth_status?: string;
  /** Non-secret on-disk usage/plan summary (e.g. subscription tier or local session count). */
  usage_summary?: string | null;
}

export interface DiscoveredExternalSession {
  session_id: string;
  agent_id: string;
  title: string;
  cwd?: string;
  updated_at?: string;
  mtime?: number;
}

export interface ChatGPTStatusResponse {
  connected: boolean;
  status: 'connected' | 'not_logged_in' | 'token_expired';
  account_id?: string | null;
  error?: string;
}

export interface ChatGPTLoginResponse {
  success: boolean;
  verify_url?: string;
  user_code?: string;
  device_auth_id?: string;
  interval?: string;
  error?: string;
}

// Note: Stream event types removed — the frontend now uses AG-UI protocol
// via the useAGUI hook instead of manual SSE parsing.
