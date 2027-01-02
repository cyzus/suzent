import { createResourceClient } from './resources';
import { isDesktop } from './desktop';
import { resourcePaths } from './resourceAPI.generated';
import {
  AcpAgentDescriptor,
  AcpSessionConfigOption,
  ChatConfig,
  ChatGPTLoginResponse,
  ChatGPTStatusResponse,
  ChatSummary,
  PermissionMode,
  ThinkingEffort,
} from '../types/api';
import type { PermissionPrompt } from '../types/agui';
import socialExampleConfig from '../../../config/social.example.json';

// -----------------------------------------------------------------------------
// Tauri Integration
// -----------------------------------------------------------------------------

// Get backend port injected by Tauri (available in both dev and prod modes)
// IMPORTANT: This is a function, not a constant, because the port may not be
// set in sessionStorage when the module first loads.
/** This computer's own backend, whichever computer the app is showing. */
export function getLocalApiBase(): string {
  // The backend port is injected by the main process into sessionStorage
  if (isDesktop()) {
    const injectedPort = (window as any).__SUZENT_BACKEND_PORT__;
    if (typeof injectedPort === 'number' && Number.isFinite(injectedPort)) {
      return `http://127.0.0.1:${injectedPort}`;
    }

    // Never localStorage: a port remembered from an earlier launch belongs to
    // a backend that has gone or is on its way out.
    let port: string | null = null;
    try {
      port = sessionStorage.getItem('SUZENT_PORT');
    } catch {
      port = null;
    }
    if (port) return `http://127.0.0.1:${port}`;
    // If port is missing in Tauri, we return empty string.
    // App.tsx should handle this by showing a loading screen.
    return '';
  }

  // Web mode. In production the backend serves this bundle itself, so relative
  // URLs are same-origin and keep working behind a reverse proxy or a tunnel.
  // The Vite dev server is a different origin, so it has to name the backend;
  // the backend's CORS policy allows loopback origins for exactly this case.
  //
  // In dev the Vite config finds the backend that is already running -- the
  // service, or the desktop app's -- and bakes its origin in here, so working
  // on the console does not mean starting a second backend that fights it for
  // the channel connections. `VITE_SUZENT_BACKEND` overrides the search.
  if (!import.meta.env.DEV) return '';
  return import.meta.env.VITE_SUZENT_BACKEND || 'http://127.0.0.1:8000';
}

const COMPUTER_KEY = 'suzent-computer';
const COMPUTER_NAME_KEY = 'suzent-computer-name';

/** The other computer of the user's the app is showing, or null for this one. */
export function shownComputer(): string | null {
  try {
    return sessionStorage.getItem(COMPUTER_KEY);
  } catch {
    return null;
  }
}

/** The shown computer's name, as it was when the user picked it. */
export function shownComputerName(): string | null {
  if (!shownComputer()) return null;
  try {
    return sessionStorage.getItem(COMPUTER_NAME_KEY);
  } catch {
    return null;
  }
}

/**
 * Show another of the user's computers, or this one again with null.
 *
 * Every request then goes through this computer's backend, which forwards it
 * with the access the roster gave it. The app reloads so nothing from the
 * previous computer lingers. It lasts for the session, so a restart always
 * comes back to this computer.
 */
export function showComputer(peerId: string | null, name?: string): void {
  try {
    if (peerId) sessionStorage.setItem(COMPUTER_KEY, peerId);
    else sessionStorage.removeItem(COMPUTER_KEY);
    if (peerId && name) sessionStorage.setItem(COMPUTER_NAME_KEY, name);
    else sessionStorage.removeItem(COMPUTER_NAME_KEY);
  } catch {
    return;
  }
  window.location.reload();
}

/**
 * Whether the app can work against another computer: it answers through this
 * one and speaks the same API. Checked before switching and again at startup,
 * so a computer that went away never keeps the app from opening.
 */
export async function computerUsable(peerId: string): Promise<boolean> {
  try {
    const backend = await fetchSystemVersion({
      attempts: 1,
      base: `${getLocalApiBase()}/computers/${encodeURIComponent(peerId)}`,
    });
    return getBackendCompatibilityIssue(backend) === null;
  } catch {
    return false;
  }
}

/** At startup, fall back to this computer when the shown one is not usable. */
export async function confirmShownComputer(): Promise<void> {
  const peerId = shownComputer();
  if (!peerId || (await computerUsable(peerId))) return;
  try {
    sessionStorage.removeItem(COMPUTER_KEY);
  } catch {
    return;
  }
}

/** The backend the app talks to: this computer's, or another one's through it. */
export function getApiBase(): string {
  const local = getLocalApiBase();
  if (isDesktop() && !local) return '';
  const computer = shownComputer();
  return computer ? `${local}/computers/${encodeURIComponent(computer)}` : local;
}

const LOOPBACK_IP_ORIGIN = /^http:\/\/127\.0\.0\.1(?=:\d+)/;

/**
 * The backend base for connections that stay open: event streams and a turn's
 * live stream. Chromium opens at most six connections per host, and these can
 * hold several of them for as long as an agent runs; every other request then
 * queues behind them with no end, which is how a chat sat on its loading screen.
 * `localhost` reaches the same loopback backend under a host name of its own,
 * so the long-lived connections get their own six and ordinary requests keep
 * theirs. Any other backend address is used as is.
 */
export function getStreamApiBase(): string {
  return getApiBase().replace(LOOPBACK_IP_ORIGIN, 'http://localhost');
}

/**
 * A `ws:`/`wss:` URL for a backend socket path. Built from the origin, not the
 * page address: the console routes with `#/...`, and a WebSocket URL that keeps
 * the fragment makes the constructor throw.
 */
export function getWebSocketUrl(path: string): URL {
  const url = new URL(getLocalApiBase() || window.location.origin);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  url.pathname = path;
  url.search = '';
  url.hash = '';
  return url;
}

export interface ServiceRuntimeStatus {
  ready: boolean;
  schedulerRunning: boolean;
  heartbeatRunning: boolean;
  channelsConfigured: number;
  uptimeSeconds: number;
}

export async function fetchServiceRuntimeStatus(): Promise<ServiceRuntimeStatus> {
  const response = await fetch(`${getApiBase()}/service/status`);
  if (!response.ok) {
    throw new Error(`Failed to load service status: ${response.status}`);
  }

  const payload = (await response.json()) as Record<string, unknown>;
  return {
    ready: payload.ready === true,
    schedulerRunning: payload.scheduler_running === true,
    heartbeatRunning: payload.heartbeat_running === true,
    channelsConfigured:
      typeof payload.channels_configured === 'number' ? payload.channels_configured : 0,
    uptimeSeconds: typeof payload.uptime_seconds === 'number' ? payload.uptime_seconds : 0,
  };
}

export interface SystemVersionResponse {
  backendVersion: string;
  apiVersion: number;
  buildCommit: string;
  developmentMode: boolean;
  buildSource?: string;
  runtime?: string;
  installationId?: string | null;
  dataDir?: string | null;
  sourceRoot?: string | null;
}

export const UNKNOWN_COMMIT = 'unknown';

// Eight characters stay unambiguous well past the point where git's default
// seven starts colliding. Mirrors SHORT_COMMIT_LENGTH in suzent/version.py.
const SHORT_COMMIT_LENGTH = 8;

/**
 * Abbreviate a commit for display, or null when there is nothing to show.
 *
 * Matches `suzent --version`, which omits the commit rather than printing the
 * unknown marker when the build carries no git identity.
 */
export function shortCommit(commit: string | null | undefined): string | null {
  if (!commit || commit === UNKNOWN_COMMIT) return null;
  return commit.slice(0, SHORT_COMMIT_LENGTH);
}

export class BackendVersionTimeoutError extends Error {
  constructor() {
    super('Backend version verification timed out');
    this.name = 'BackendVersionTimeoutError';
  }
}

interface FetchSystemVersionOptions {
  attempts?: number;
  timeoutMs?: number;
  retryDelayMs?: number;
  /** Ask this backend instead of the one the app talks to. */
  base?: string;
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError';
}

export async function fetchSystemVersion(
  options: FetchSystemVersionOptions = {}
): Promise<SystemVersionResponse> {
  const attempts = options.attempts ?? 2;
  const timeoutMs = options.timeoutMs ?? 15000;
  const retryDelayMs = options.retryDelayMs ?? 500;
  let response: Response | null = null;

  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      response = await fetch(`${options.base ?? getApiBase()}/system/version`, {
        signal: controller.signal,
      });
      break;
    } catch (error) {
      if (!isAbortError(error)) throw error;
      if (attempt === attempts - 1) throw new BackendVersionTimeoutError();
      await new Promise((resolve) => window.setTimeout(resolve, retryDelayMs));
    } finally {
      window.clearTimeout(timeout);
    }
  }

  if (response === null) throw new BackendVersionTimeoutError();
  if (!response.ok) {
    throw new Error(`Failed to load backend version: ${response.status}`);
  }
  const payload = (await response.json()) as {
    backend_version?: unknown;
    api_version?: unknown;
    build_commit?: unknown;
    development_mode?: unknown;
    build_source?: unknown;
    runtime?: unknown;
    installation_id?: unknown;
    data_dir?: unknown;
    source_root?: unknown;
  };
  return {
    backendVersion:
      typeof payload.backend_version === 'string' ? payload.backend_version : 'unknown',
    apiVersion: typeof payload.api_version === 'number' ? payload.api_version : 0,
    buildCommit: typeof payload.build_commit === 'string' ? payload.build_commit : 'unknown',
    developmentMode: payload.development_mode === true,
    buildSource: typeof payload.build_source === 'string' ? payload.build_source : 'unknown',
    runtime: typeof payload.runtime === 'string' ? payload.runtime : 'unknown',
    installationId: typeof payload.installation_id === 'string' ? payload.installation_id : null,
    dataDir: typeof payload.data_dir === 'string' ? payload.data_dir : null,
    sourceRoot: typeof payload.source_root === 'string' ? payload.source_root : null,
  };
}

export type BackendCompatibilityIssue = {
  kind: 'api' | 'build' | 'version';
  frontend: string;
  backend: string;
};

export function getBackendCompatibilityIssue(
  backend: SystemVersionResponse,
  frontend = {
    version: __FRONTEND_VERSION__,
    apiVersion: __SUZENT_API_VERSION__,
    buildCommit: __FRONTEND_BUILD_COMMIT__,
    // Release identity may differ for backend-only hotfixes. API_VERSION is
    // the compatibility contract; bump it whenever the desktop API breaks.
    enforceBuildCommit: false,
  }
): BackendCompatibilityIssue | null {
  if (backend.apiVersion !== frontend.apiVersion) {
    return {
      kind: 'api',
      frontend: String(frontend.apiVersion),
      backend: String(backend.apiVersion),
    };
  }
  const commitsKnown = backend.buildCommit !== 'unknown' && frontend.buildCommit !== 'unknown';
  const enforceBuildCommit = (frontend.enforceBuildCommit ?? true) && !backend.developmentMode;
  if (enforceBuildCommit && commitsKnown && backend.buildCommit !== frontend.buildCommit) {
    return {
      kind: 'build',
      frontend: frontend.buildCommit.slice(0, 8),
      backend: backend.buildCommit.slice(0, 8),
    };
  }
  if (
    enforceBuildCommit &&
    !commitsKnown &&
    backend.backendVersion !== 'unknown' &&
    frontend.version !== 'unknown' &&
    backend.backendVersion !== frontend.version
  ) {
    return {
      kind: 'version',
      frontend: frontend.version,
      backend: backend.backendVersion,
    };
  }
  return null;
}

export async function saveChatMetadata(
  chatId: string,
  changes: { config: ChatConfig } | { title: string }
): Promise<Response> {
  const response = await fetch(`${getApiBase()}${resourcePaths.chat(chatId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Prefer: 'return=minimal' },
    body: JSON.stringify(changes),
  });
  // Older servers echo the entire conversation. An unread large body can
  // occupy a Chromium connection indefinitely, even after fetch resolves.
  await response.body?.cancel().catch(() => {});
  return response;
}

export interface PermissionModeState {
  mode: PermissionMode;
  prePlanMode?: PermissionMode | null;
  availableModes: PermissionMode[];
  autoModeAvailable: boolean;
  unavailableReasons: Record<string, string>;
}

export async function setChatPermissionMode(
  chatId: string,
  mode: PermissionMode
): Promise<PermissionModeState> {
  const response = await fetch(`${getApiBase()}${resourcePaths.permissionMode(chatId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  });
  if (!response.ok) {
    throw new Error(`Failed to set permission mode: ${response.status}`);
  }
  return response.json();
}

export async function setDefaultPermissionMode(
  mode: PermissionMode
): Promise<{ mode: PermissionMode }> {
  const response = await fetch(`${getApiBase()}/config/default-permission-mode`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  });
  if (!response.ok) {
    throw new Error(`Failed to set default permission mode: ${response.status}`);
  }
  return response.json();
}

export interface PendingPermissionApproval {
  approvalId: string;
  toolCallId: string;
  toolName: string;
  args: Record<string, unknown>;
  decision: PermissionPrompt;
  savedAt?: string;
}

export interface ChatPermissionState {
  chatId: string;
  mode: PermissionMode;
  prePlanMode?: PermissionMode | null;
  pendingApprovals: PendingPermissionApproval[];
}

export async function getChatPermissionExplanations(
  chatId: string
): Promise<Record<string, string>> {
  const response = await fetch(`${getApiBase()}${resourcePaths.permissionExplanations(chatId)}`);
  if (!response.ok) {
    throw new Error(`Failed to load permission explanations: ${response.status}`);
  }
  const body = (await response.json()) as { explanations?: Record<string, string> };
  return body.explanations ?? {};
}

export async function getChatPermissionState(chatId: string): Promise<ChatPermissionState> {
  const response = await fetch(`${getApiBase()}${resourcePaths.permissionState(chatId)}`);
  if (!response.ok) {
    throw new Error(`Failed to load permission state: ${response.status}`);
  }
  return response.json();
}

// -----------------------------------------------------------------------------
// Types
// -----------------------------------------------------------------------------

export interface ApiField {
  key: string;
  label: string;
  placeholder: string;
  type: 'secret' | 'text';
  value: string;
  isSet: boolean;
  source?: 'env' | 'db' | null;
}

export interface Model {
  id: string;
  name: string;
  description?: string | null;
  context_length?: number | null;
  mode?: string;
  supports_vision?: boolean;
  supports_reasoning?: boolean;
  supports_function_calling?: boolean;
}

export interface UserConfig {
  enabled_models: string[];
  custom_models: string[];
}

export interface ProviderRegion {
  id: string;
  name: string;
  name_zh?: string;
  base_url: string;
  key_url?: string;
}

export interface ApiProvider {
  id: string;
  label: string;
  logo_url?: string;
  key_url?: string;
  user_defined?: boolean;
  /** Endpoint choices, first is the default; picking one sets the *_BASE_URL field. */
  regions?: ProviderRegion[];
  region_label?: 'region' | 'plan';
  /** China and Global accounts don't work at each other's endpoints. */
  split_accounts?: boolean;
  /** Where the provider sits in the Add provider catalog. */
  group?: 'global' | 'china' | 'relay' | 'local';
  default_models: Model[];
  fields: ApiField[];
  models: Model[];
  user_config: UserConfig;
}

interface StdioConfig {
  command: string;
  args?: string[];
  env?: Record<string, string>;
}

/** Why a server is not ready: still installing on first launch, or failing to connect. */
export interface McpServerHealth {
  state: 'warming' | 'error';
  error?: string;
}

interface McpServersResponse {
  urls: Record<string, string>;
  stdio: Record<string, StdioConfig>;
  headers: Record<string, Record<string, string>>;
  enabled: Record<string, boolean>;
  /** Only servers that are not ready appear here. */
  status?: Record<string, McpServerHealth>;
  /** The tools each server offered when it last connected; absent if it never has. */
  tools?: Record<string, McpToolInfo[]>;
}

interface VerifyProviderResponse {
  success: boolean;
  models: Model[];
  used_catalog_fallback?: boolean;
  discovery_error?: string | null;
  message?: string;
  error?: string;
}

// -----------------------------------------------------------------------------
// Tool Approval (Human-in-the-Loop)
// -----------------------------------------------------------------------------

async function postOk(path: string, body: Record<string, unknown>): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export async function deactivateTool(chatId: string, toolName: string): Promise<boolean> {
  return postOk('/chat/deactivate-tool', { chat_id: chatId, tool_name: toolName });
}

// -----------------------------------------------------------------------------
// MCP Server Management
// -----------------------------------------------------------------------------

export async function fetchMcpServers(): Promise<McpServersResponse> {
  const res = await fetch(`${getApiBase()}/mcp_servers`);
  if (!res.ok) throw new Error('Failed to fetch MCP servers');
  return res.json();
}

export interface McpToolInfo {
  name: string;
  description?: string;
}

export interface McpProbeResult {
  ok: boolean;
  count?: number;
  tools?: McpToolInfo[];
  error?: string;
}

export async function addMcpServer(
  name: string,
  url?: string,
  stdio?: StdioConfig,
  headers?: Record<string, string>
): Promise<McpProbeResult | undefined> {
  const body: {
    name: string;
    url?: string;
    stdio?: StdioConfig;
    headers?: Record<string, string>;
  } = { name };
  if (url) body.url = url;
  if (stdio) body.stdio = stdio;
  if (headers && Object.keys(headers).length > 0) body.headers = headers;

  const res = await fetch(`${getApiBase()}/mcp_servers`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error('Failed to add MCP server');
  const data = await res.json();
  return data.probe as McpProbeResult | undefined;
}

export async function updateMcpServer(
  name: string,
  url?: string,
  stdio?: StdioConfig,
  headers?: Record<string, string>
): Promise<McpProbeResult | undefined> {
  const body: {
    name: string;
    url?: string;
    stdio?: StdioConfig;
    headers?: Record<string, string>;
  } = { name };
  if (url) body.url = url;
  if (stdio) body.stdio = stdio;
  if (headers && Object.keys(headers).length > 0) body.headers = headers;

  const res = await fetch(`${getApiBase()}/mcp_servers/update`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error('Failed to update MCP server');
  const data = await res.json();
  return data.probe as McpProbeResult | undefined;
}

export async function testMcpServer(name: string): Promise<McpProbeResult> {
  const res = await fetch(`${getApiBase()}/mcp_servers/test`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) throw new Error('Failed to test MCP server');
  return res.json();
}

export async function removeMcpServer(name: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/mcp_servers/remove`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) throw new Error('Failed to remove MCP server');
}

export async function setMcpServerEnabled(name: string, enabled: boolean): Promise<void> {
  const res = await fetch(`${getApiBase()}/mcp_servers/enabled`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, enabled }),
  });
  if (!res.ok) throw new Error('Failed to update MCP server');
}

// -----------------------------------------------------------------------------
// Mail accounts
// -----------------------------------------------------------------------------

export interface MailProvider {
  id: string;
  label: string;
  imap_host: string;
  imap_port: number;
  smtp_host: string;
  smtp_port: number;
  smtp_security: 'ssl' | 'starttls';
  oauth_provider?: 'google' | 'microsoft' | null;
  oauth_only: boolean;
  password_help_url: string;
  domains: string[];
}

export interface MailAccount {
  id: string;
  email: string;
  display_name: string;
  provider: string;
  auth_type?: 'password' | 'xoauth2';
  oauth_provider?: 'google' | 'microsoft' | null;
  imap_host: string;
  smtp_host: string;
  allow_send: boolean;
  append_sent: boolean;
  watch_inbox: boolean;
  has_password: boolean;
}

export interface MailOAuthSignIn {
  state: 'idle' | 'waiting' | 'signed_in' | 'failed';
  email: string;
  provider: string;
  authorizeUrl?: string | null;
  error?: string | null;
  accountId?: string | null;
}

export interface MailAccountInput {
  email: string;
  password?: string;
  provider: string;
  auth_type?: 'password' | 'xoauth2';
  oauth_provider?: 'google' | 'microsoft';
  display_name?: string;
  imap_host?: string;
  imap_port?: number;
  smtp_host?: string;
  smtp_port?: number;
  smtp_security?: 'ssl' | 'starttls';
}

export interface MailProbeResult {
  ok: boolean;
  folders?: string[];
  error?: string;
}

async function postMail<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${getApiBase()}/plugins/email/api/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data as T;
}

export async function fetchMailProviders(): Promise<MailProvider[]> {
  const res = await fetch(`${getApiBase()}/plugins/email/api/providers`);
  if (!res.ok) throw new Error('Failed to fetch mail providers');
  return (await res.json()).providers;
}

export async function fetchMailState(): Promise<{
  accounts: MailAccount[];
  oauthSignIn?: MailOAuthSignIn | null;
}> {
  const res = await fetch(`${getApiBase()}/plugins/email/api/accounts`);
  if (!res.ok) throw new Error('Failed to fetch mail accounts');
  return await res.json();
}

export async function startMailOAuthSignIn(
  input: Omit<MailAccountInput, 'password'>
): Promise<MailOAuthSignIn> {
  return (
    await postMail<{ oauthSignIn: MailOAuthSignIn }>('accounts/oauth/start', {
      ...input,
      auth_type: 'xoauth2',
    })
  ).oauthSignIn;
}

export async function addMailAccount(input: MailAccountInput): Promise<MailAccount> {
  return (await postMail<{ account: MailAccount }>('accounts', input)).account;
}

export async function updateMailAccount(
  id: string,
  changes: Partial<Pick<MailAccount, 'allow_send' | 'append_sent' | 'watch_inbox'>> & {
    password?: string;
  }
): Promise<MailAccount> {
  return (await postMail<{ account: MailAccount }>('accounts/update', { id, ...changes })).account;
}

export async function testMailAccount(id: string): Promise<MailProbeResult> {
  return postMail<MailProbeResult>('accounts/test', { id });
}

export async function removeMailAccount(id: string): Promise<void> {
  await postMail('accounts/remove', { id });
}

// ─── Agent Client Protocol (ACP) ─────────────────────────────────────

export interface PluginInfo {
  id: string;
  name: string;
  version: string;
  description: string;
  source: 'builtin' | 'directory' | 'package';
  aliases: string[];
  hasCode: boolean;
  enabled: boolean;
  status: 'disabled' | 'enabled' | 'loaded' | 'error';
  error: string | null;
  tools: string[];
  commands: string[];
  missing: string[];
  restartRequired: boolean;
  integrations?: PluginIntegration[];
  /** The plugin's logo as a data URI, when it ships one. */
  icon?: string | null;
  /** The chat app a chat-app plugin provides; set up under Social Channels. */
  channel?: string | null;
  /** `service` for plugins that connect a hosted service. */
  category?: 'service' | null;
  /** Programs the plugin runs on this computer, downloaded after the user agrees. */
  binaries?: PluginBinary[];
}

export interface PluginBinary {
  name: string;
  version: string;
  /** The npm package the program is downloaded from. */
  package: string | null;
  /** False when no build exists for this computer. */
  supported: boolean;
  installed: boolean;
  path: string | null;
  source: 'override' | 'managed' | 'path' | null;
  /** Environment variable that points at a copy the user already has. */
  env: string | null;
  /** The plugin's own warning, shown with the consent prompt. */
  notice: string;
}

export interface PluginIntegration {
  id: string;
  name: string;
  auth: 'oauth' | 'token';
  connected: boolean;
  /** Whether its tools reach the agent; a new connection starts off. */
  enabled?: boolean;
  tokenHelpUrl: string | null;
  /** True when the user must supply their own OAuth client credentials (BYOC). */
  requiresOAuthClient?: boolean;
  /** Whether OAuth client credentials are already available (keychain or env). */
  oauthClientConfigured?: boolean;
  /** Where the active OAuth client credentials come from. */
  oauthClientSource?: 'stored' | 'env' | null;
  /** Setup guide link shown next to the OAuth client fields. */
  oauthHelpUrl?: string | null;
  /** Why the last connection failed, e.g. the sign-in expired. */
  error?: string;
  signIn?: { state: 'waiting' | 'failed'; error: string | null };
  /** The tools it offered when the agent last connected; null until it has. */
  tools?: McpToolInfo[] | null;
  /** Set by connect for OAuth: the page to open so the user can sign in. */
  authorizeUrl?: string | null;
}

export interface ConnectIntegrationOptions {
  token?: string;
  clientId?: string;
  clientSecret?: string;
  clientJson?: string;
}

/** Start a sign-in (OAuth) or save a pasted token for a plugin's service. */
export async function connectPluginIntegration(
  pluginId: string,
  integrationId: string,
  tokenOrOptions?: string | ConnectIntegrationOptions
): Promise<PluginIntegration> {
  const payload =
    typeof tokenOrOptions === 'string'
      ? tokenOrOptions
        ? { token: tokenOrOptions }
        : {}
      : (tokenOrOptions ?? {});
  const res = await fetch(
    `${getApiBase()}/plugins/${encodeURIComponent(pluginId)}/integrations/${encodeURIComponent(integrationId)}/connect`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }
  );
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to connect: ${res.status}`);
  return data;
}

export async function disconnectPluginIntegration(
  pluginId: string,
  integrationId: string,
  options?: { clearClient?: boolean }
): Promise<PluginIntegration> {
  const res = await fetch(
    `${getApiBase()}/plugins/${encodeURIComponent(pluginId)}/integrations/${encodeURIComponent(integrationId)}/disconnect`,
    {
      method: 'POST',
      ...(options?.clearClient
        ? {
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ clearClient: true }),
          }
        : {}),
    }
  );
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to disconnect: ${res.status}`);
  return data;
}

/** Switch a connected service's tools on or off for every chat. */
export async function setPluginIntegrationEnabled(
  pluginId: string,
  integrationId: string,
  enabled: boolean
): Promise<PluginIntegration> {
  const res = await fetch(
    `${getApiBase()}/plugins/${encodeURIComponent(pluginId)}/integrations/${encodeURIComponent(integrationId)}/enabled`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    }
  );
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to update: ${res.status}`);
  return data;
}

export async function fetchPlugins(): Promise<PluginInfo[]> {
  const res = await fetch(`${getApiBase()}/plugins`);
  if (!res.ok) throw new Error(`Failed to load plugins: ${res.status}`);
  return res.json();
}

/** Download a program a plugin declares. Call only after the user has agreed. */
export async function installPluginBinary(pluginId: string, binary: string): Promise<PluginBinary> {
  const res = await fetch(
    `${getApiBase()}/plugins/${encodeURIComponent(pluginId)}/binaries/${encodeURIComponent(binary)}/install`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmed: true }),
    }
  );
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to install ${binary}: ${res.status}`);
  return data;
}

/** Install or remove a plugin. Throws with the server's message on failure. */
export async function setPluginInstalled(id: string, installed: boolean): Promise<PluginInfo> {
  const action = installed ? 'install' : 'remove';
  const res = await fetch(`${getApiBase()}/plugins/${encodeURIComponent(id)}/${action}`, {
    method: 'POST',
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to ${action} plugin: ${res.status}`);
  return data;
}

export async function fetchAcpAgents(): Promise<AcpAgentDescriptor[]> {
  const res = await fetch(`${getApiBase()}/acp/agents`);
  if (!res.ok) throw new Error(`Failed to load ACP agents: ${res.status}`);
  const data = await res.json();
  return (data.agents || []).map((a: any) => ({
    id: a.id,
    name: a.name,
    description: a.description,
    install_command: a.install_command,
    login_command: a.login_command,
    docs_url: a.docs_url,
    adapter_package: a.adapter_package,
    // Kept so callers can tell a usable agent from one that isn't installed.
    status: a.status,
    executable_path: a.executable_path,
    builtin: a.builtin,
    auth_status: a.auth_status,
    usage_summary: a.usage_summary,
  }));
}

export async function installAcpAgentAdapter(
  id: string
): Promise<{ status: string; package?: string | null; agent?: AcpAgentDescriptor }> {
  const res = await fetch(`${getApiBase()}/acp/agents/${encodeURIComponent(id)}/install`, {
    method: 'POST',
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Failed to install adapter: ${res.status}`);
  return data;
}

export type ACPAgent = AcpAgentDescriptor & { available?: boolean };

export interface ACPSession {
  id: string;
  agent_id: string;
  chat_id?: string | null;
  title?: string | null;
  cwd?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

function unwrapList<T>(payload: unknown, key: string): T[] {
  if (Array.isArray(payload)) return payload as T[];
  if (payload && typeof payload === 'object') {
    const value = (payload as Record<string, unknown>)[key];
    if (Array.isArray(value)) return value as T[];
  }
  return [];
}

export interface AcpProbeResult {
  status: 'ready' | 'auth_required';
  authMethods: { id: string; name: string; type: string }[];
}

export async function authenticateAcpAgent(id: string, methodId: string): Promise<AcpProbeResult> {
  const res = await fetch(`${getApiBase()}/acp/agents/${encodeURIComponent(id)}/authenticate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method_id: methodId }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Authentication failed: ${res.status}`);
  return data;
}

export async function probeAcpAgent(id: string): Promise<AcpProbeResult> {
  const res = await fetch(`${getApiBase()}/acp/agents/${encodeURIComponent(id)}/probe`, {
    method: 'POST',
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Failed to probe agent: ${res.status}`);
  return data;
}

export interface AcpAgentSessions {
  /** Chats bound to this agent, whether or not a process is running. */
  saved: ACPSession[];
  /** Sessions with a live agent process right now. */
  active: number;
}

export async function fetchAcpSessions(agentId: string): Promise<AcpAgentSessions> {
  const res = await fetch(`${getApiBase()}/acp/sessions?agent_id=${encodeURIComponent(agentId)}`);
  if (!res.ok) throw new Error(`Failed to load ACP sessions: ${res.status}`);
  const payload = await res.json();
  const saved = unwrapList<ACPSession>(payload, 'sessions')
    .map((session) => ({
      ...session,
      id: session.id || (session as ACPSession & { session_id?: string }).session_id || '',
    }))
    .filter((session) => !!session.id);
  return { saved, active: unwrapList<unknown>(payload, 'active').length };
}

export async function discoverAcpSessions(params: {
  agentId?: string;
  query?: string;
  cwd?: string;
  chatId?: string | null;
  projectId?: string | null;
  limit?: number;
}): Promise<{
  sessions: import('../types/api').DiscoveredExternalSession[];
  cwd: string;
}> {
  const qs = new URLSearchParams();
  if (params.agentId) qs.set('agent_id', params.agentId);
  if (params.query) qs.set('query', params.query);
  if (params.cwd) qs.set('cwd', params.cwd);
  if (params.chatId) qs.set('chat_id', params.chatId);
  if (params.projectId) qs.set('project_id', params.projectId);
  if (params.limit) qs.set('limit', String(params.limit));
  const res = await fetch(`${getApiBase()}/acp/sessions/discover?${qs.toString()}`);
  if (!res.ok) return { sessions: [], cwd: '' };
  const data = await res.json();
  return {
    sessions: Array.isArray(data?.sessions) ? data.sessions : [],
    cwd: typeof data?.cwd === 'string' ? data.cwd : '',
  };
}

export async function setAcpSessionConfigOption(params: {
  chatId: string;
  configId: string;
  value: string;
}): Promise<{
  chat_id: string;
  config_id: string;
  value: string;
  config_options: import('../types/api').AcpSessionConfigOption[];
}> {
  const res = await fetch(`${getApiBase()}/acp/sessions/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: params.chatId,
      config_id: params.configId,
      value: params.value,
    }),
  });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      typeof payload?.error === 'string' && payload.error
        ? payload.error
        : `Failed to update ACP session config (${res.status})`
    );
  }
  return payload;
}

export interface AdoptAcpSessionResponse {
  chat_id: string;
  agent_id: string;
  session_id: string;
  cwd: string;
  title?: string;
  imported_messages?: number;
  config_options?: AcpSessionConfigOption[];
  already_adopted?: boolean;
  messages?: any[];
  total_messages?: number;
  message_offset?: number;
  has_more_messages?: boolean;
  config?: Partial<ChatConfig>;
  chat_summary?: ChatSummary;
}

export async function adoptAcpSession(params: {
  agentId: string;
  sessionId: string;
  chatId?: string | null;
  projectId?: string | null;
  cwd?: string;
  title?: string;
  updatedAt?: string;
  mtime?: number;
}): Promise<AdoptAcpSessionResponse> {
  const res = await fetch(`${getApiBase()}/acp/sessions/adopt`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      agent_id: params.agentId,
      session_id: params.sessionId,
      chat_id: params.chatId || undefined,
      project_id: params.projectId || undefined,
      cwd: params.cwd || undefined,
      title: params.title || undefined,
      updated_at: params.updatedAt || undefined,
      mtime: params.mtime || undefined,
    }),
  });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (payload?.code === 'session_in_use' && typeof payload.chat_id === 'string') {
      throw new AcpSessionInUseError(payload.chat_id, String(payload.title || ''));
    }
    throw new Error(
      typeof payload?.error === 'string' && payload.error
        ? payload.error
        : `Failed to adopt session: ${res.status}`
    );
  }
  return payload;
}

/** The external session is already bound to another Suzent chat. */
export class AcpSessionInUseError extends Error {
  constructor(
    readonly chatId: string,
    readonly chatTitle: string
  ) {
    super('This session is already open in another chat');
    this.name = 'AcpSessionInUseError';
  }
}

// ─── Nodes / Devices ─────────────────────────────────────────────────

export interface NodeCapabilityInfo {
  name: string;
  description?: string;
  params_schema?: Record<string, string>;
  /** Which of a peer's devices owns this capability. Present only when the
   *  capabilities were flattened from a remote peer's node list. */
  node?: string;
}

export interface ConnectedNode {
  node_id: string;
  display_name: string;
  platform: string;
  status: string;
  connected_at?: string;
  capabilities: NodeCapabilityInfo[];
}

export interface PendingNode {
  pairing_code: string;
  display_name: string;
  platform: string;
  capabilities: NodeCapabilityInfo[];
  requested_at: string;
}

export interface ApprovedDevice {
  device_id: string;
  display_name: string;
  platform: string;
  scope?: 'node' | 'read' | 'chat' | 'agent' | 'full';
  status?: 'active' | 'paused';
  token_hint?: string;
  callback_url?: string;
  node_identity?: string;
  approved_at: string;
  connected: boolean;
  trigger_count?: number;
  last_triggered_at?: string;
}

export interface PairingAddress {
  label: string;
  host: string;
  gateway_url: string;
}

export interface NodeAuthConfig {
  nodes_enabled: boolean;
  node_lan_bind?: boolean;
  binding_active?: boolean;
  lan_host?: string;
  port?: number;
  gateway_url?: string;
  addresses?: PairingAddress[];
}

export async function fetchNodes(): Promise<ConnectedNode[]> {
  const res = await fetch(`${getApiBase()}/nodes`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.nodes || [];
}

export async function fetchPendingNodes(): Promise<PendingNode[]> {
  const res = await fetch(`${getApiBase()}/nodes/pending`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.pending || [];
}

export async function fetchApprovedDevices(): Promise<ApprovedDevice[]> {
  const res = await fetch(`${getApiBase()}/nodes/devices`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.devices || [];
}

export interface UnauthorizedTrigger {
  at: string;
  client_host: string;
  claimed_id: string;
}

export async function fetchUnauthorizedTriggers(): Promise<UnauthorizedTrigger[]> {
  const res = await fetch(`${getApiBase()}/nodes/unauthorized`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.attempts || [];
}

export async function approvePendingNode(pairingCode: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/pending/${pairingCode}/approve`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to approve');
}

export async function denyPendingNode(pairingCode: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/pending/${pairingCode}/deny`, { method: 'POST' });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to deny');
}

export async function revokeDevice(deviceId: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/devices/${deviceId}/revoke`, { method: 'POST' });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to revoke');
}

/** Pause or resume an inbound grant (a device that can drive us). */
export async function setDeviceStatus(
  deviceId: string,
  status: 'active' | 'paused'
): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/devices/${deviceId}/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to update device status');
}

/** Mint a full-access ("host") token to use this server remotely. Shown once. */
export async function createHostToken(name = ''): Promise<{ token: string; device_id: string }> {
  const res = await fetch(`${getApiBase()}/nodes/host-token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to create host token');
  return await res.json();
}

export interface DiscoveredPeer {
  name: string;
  host: string;
  port: number;
  gateway_url: string;
  source: 'lan' | 'tailscale';
  auth_mode?: string;
  reachable?: boolean;
}

export interface OutboundConnection {
  gateway_url: string;
  display_name: string;
  status: string;
  pairing_code: string | null;
  node_id: string | null;
  error: string | null;
}

export async function discoverNodes(
  timeout = 2.0
): Promise<{ lan: DiscoveredPeer[]; tailscale: DiscoveredPeer[] }> {
  const res = await fetch(`${getApiBase()}/nodes/discover?timeout=${timeout}`);
  if (!res.ok) return { lan: [], tailscale: [] };
  return await res.json();
}

// ─── Peers (computers this one can drive) ────────────────────────────

export interface ControlledPeer {
  peer_id: string;
  name: string;
  base_url: string;
  /** Stable per-install identity, network-independent — the only reliable way
   *  to tell that a LAN address and a tailnet address are the same machine. */
  node_identity?: string;
  mode: 'off' | 'trigger' | 'paused';
  reverse_enabled?: boolean;
  added_at: string;
  online?: boolean;
  outbound_status?: 'ready' | 'revoked' | 'offline';
  /** How it was reached on the last check: directly or through the relay. */
  route?: 'direct' | 'relay' | null;
  /** Set for the user's own computers, linked through the identity roster. */
  device_key?: string;
}

export async function fetchPeers(): Promise<ControlledPeer[]> {
  const res = await fetch(`${getApiBase()}/nodes/peers`);
  if (!res.ok) return [];
  return (await res.json()).peers || [];
}

/** Enable/disable the inbound direction: let this peer trigger our agent. */
export async function removePeer(peerId: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/peers/${peerId}/remove`, { method: 'POST' });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to remove peer');
}

/** Start controlling a peer: request a grant, then poll until approved. */
export async function fetchNodeConfig(): Promise<NodeAuthConfig> {
  const res = await fetch(`${getApiBase()}/nodes/config`);
  if (!res.ok) throw new Error('Failed to load node config');
  return await res.json();
}

export async function saveNodeConfig(updates: {
  node_lan_bind?: boolean;
}): Promise<NodeAuthConfig & { restart_required?: boolean }> {
  const res = await fetch(`${getApiBase()}/nodes/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  if (!res.ok) throw new Error((await res.text()) || 'Failed to save node config');
  return await res.json();
}

export async function saveUserPreferences(preferences: {
  model?: string;
  agent?: string;
  tools?: string[];
  memory_enabled?: boolean;
  thinking?: ThinkingEffort;
  sandbox_enabled?: boolean;
  code_mode?: boolean;
  embedding_model?: string;
  extraction_model?: string;
  EXTRACTION_MODEL?: string;
}): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/preferences`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(preferences),
    });
    if (!res.ok) {
      console.error('Failed to save preferences:', res.status, res.statusText);
      return false;
    }
    return true;
  } catch (error) {
    console.error('Error saving preferences:', error);
    return false;
  }
}

// -----------------------------------------------------------------------------
// API Keys
// -----------------------------------------------------------------------------

export async function fetchApiKeys(): Promise<{
  providers: ApiProvider[];
  /** Set when the network looks like mainland China, so China-reachable services come first. */
  china_mode?: boolean;
} | null> {
  try {
    const res = await fetch(`${getApiBase()}/config/api-keys`);
    if (!res.ok) throw new Error('Failed to fetch API keys');
    return await res.json();
  } catch (e) {
    console.error(e);
    return null;
  }
}

export async function saveApiKeys(keys: Record<string, string>): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/config/api-keys`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ keys }),
    });
    if (!res.ok) throw new Error('Failed to save API keys');
    return true;
  } catch (e) {
    console.error(e);
    return false;
  }
}

export async function verifyProvider(
  providerId: string,
  config: Record<string, string>
): Promise<VerifyProviderResponse> {
  try {
    const res = await fetch(`${getApiBase()}/config/providers/${providerId}/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    });
    return await res.json();
  } catch (e) {
    console.error(e);
    return { success: false, models: [], error: String(e) };
  }
}

export interface RefreshProviderModelsResponse {
  success: boolean;
  models?: string[];
  starredModels?: string[];
  defaultModel?: string | null;
  contextWindows?: Record<string, number>;
  modelThinkingSupport?: Record<string, 'effort' | 'toggle' | 'none'>;
  providers?: Record<string, number>;
  error?: string;
}

export async function refreshAllProviderModels(): Promise<RefreshProviderModelsResponse> {
  try {
    const result = await createResourceClient(getApiBase).refreshModels({});
    return { ...result, success: true };
  } catch (e) {
    console.error(e);
    return { success: false, error: String(e) };
  }
}

export async function toggleStarredModel(
  model: string,
  starred?: boolean
): Promise<{
  success: boolean;
  model?: string;
  starred?: boolean;
  starredModels?: string[];
  error?: string;
}> {
  try {
    const api = createResourceClient(getApiBase);
    const intended = starred ?? !(await api.models()).starredModels.includes(model);
    const result = await api.starModel({ model, starred: intended });
    return { success: true, model, starred: intended, starredModels: result.starredModels };
  } catch (e) {
    console.error(e);
    return { success: false, error: String(e) };
  }
}

export interface CustomProviderPayload {
  id: string;
  label: string;
  api_type: string;
  base_url?: string;
  env_keys?: string[];
  fields?: Array<{ key: string; label: string; placeholder: string; type: 'secret' | 'text' }>;
  default_models?: Model[];
  logo_url?: string;
  api_key_optional?: boolean;
}

export async function saveCustomProvider(
  payload: CustomProviderPayload
): Promise<{ success: boolean; error?: string }> {
  try {
    const res = await fetch(`${getApiBase()}/config/providers/custom`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return await res.json();
  } catch (e) {
    return { success: false, error: String(e) };
  }
}

export async function deleteCustomProvider(
  providerId: string
): Promise<{ success: boolean; error?: string }> {
  try {
    const res = await fetch(`${getApiBase()}/config/providers/custom/${providerId}`, {
      method: 'DELETE',
    });
    return await res.json();
  } catch (e) {
    return { success: false, error: String(e) };
  }
}

// -----------------------------------------------------------------------------
// ChatGPT Subscription
// -----------------------------------------------------------------------------

export async function fetchChatGPTStatus(): Promise<ChatGPTStatusResponse | null> {
  try {
    const res = await fetch(`${getApiBase()}/chatgpt/status`);
    if (!res.ok) return null;
    return await res.json();
  } catch (e) {
    console.error('Error fetching ChatGPT status:', e);
    return null;
  }
}

export async function startChatGPTLogin(): Promise<ChatGPTLoginResponse> {
  try {
    const res = await fetch(`${getApiBase()}/chatgpt/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    return await res.json();
  } catch (e) {
    return { success: false, error: String(e) };
  }
}

export async function logoutChatGPT(): Promise<{ success: boolean; error?: string }> {
  try {
    const res = await fetch(`${getApiBase()}/chatgpt/logout`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    return await res.json();
  } catch (e) {
    return { success: false, error: String(e) };
  }
}

// -----------------------------------------------------------------------------
// Role Models
// -----------------------------------------------------------------------------

export async function fetchRoleSuggestions(): Promise<Record<string, string[]>> {
  try {
    const res = await fetch(`${getApiBase()}/config/role-suggestions`);
    if (!res.ok) return {};
    return await res.json();
  } catch (e) {
    console.error('Error fetching role suggestions:', e);
    return {};
  }
}

export async function fetchRoleModels(): Promise<Record<string, string[]>> {
  try {
    const res = await fetch(`${getApiBase()}/config/role-models`);
    if (!res.ok) return {};
    const data = await res.json();
    return data.roles || {};
  } catch (e) {
    console.error('Error fetching role models:', e);
    return {};
  }
}

export async function saveRoleModels(roles: Record<string, string[]>): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/config/role-models`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ roles }),
    });
    return res.ok;
  } catch (e) {
    console.error('Error saving role models:', e);
    return false;
  }
}

// -----------------------------------------------------------------------------
// Sandbox
// -----------------------------------------------------------------------------

/** Where a workspace path lives on this computer. */
export async function resolveHostFilePath(
  path: string,
  chatId?: string | null,
  volumes?: string[]
): Promise<string> {
  const response = await fetch(getApiBase() + '/system/host_path', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path, chat_id: chatId, volumes }),
  });
  if (!response.ok) throw new Error('Could not resolve file location');
  const data = await response.json();
  if (typeof data.path !== 'string' || !data.path) throw new Error('Missing file location');
  return data.path;
}

export async function copyHostFilePath(
  path: string,
  chatId?: string | null,
  volumes?: string[]
): Promise<void> {
  await navigator.clipboard.writeText(await resolveHostFilePath(path, chatId, volumes));
}

export interface SandboxServeOptions {
  version?: string;
  snapshot?: string;
  download?: boolean;
}

/**
 * Helper to generate sandbox query parameters, including volumes from config.
 * @param chatId The current chat ID
 * @param path The path to access
 * @param volumes Optional list of volume strings from config
 */
export function getSandboxParams(
  chatId: string,
  path: string,
  volumes?: string[],
  options?: SandboxServeOptions
): string {
  const params = new URLSearchParams();
  if (chatId) params.append('chat_id', chatId);
  if (path) params.append('path', path);
  if (volumes && volumes.length > 0) {
    params.append('volumes', JSON.stringify(volumes));
  }
  if (options?.snapshot) {
    params.append('snapshot', options.snapshot);
  } else if (options?.version) {
    params.append('v', options.version);
  }
  if (options?.download) {
    params.append('download', '1');
  }
  return params.toString();
}

export function getSandboxServeUrl(
  chatId: string,
  path: string,
  volumes?: string[],
  options?: SandboxServeOptions
): string {
  return `${getApiBase()}/sandbox/serve?${getSandboxParams(chatId, path, volumes, options)}`;
}

export async function downloadFileFromUrl(url: string, filename: string): Promise<void> {
  const suggestedName = filename.trim() || 'file';
  const picker = window as Window & {
    showSaveFilePicker?: (options: { suggestedName: string }) => Promise<FileSystemFileHandle>;
  };
  if (picker.showSaveFilePicker) {
    let handle: FileSystemFileHandle;
    try {
      handle = await picker.showSaveFilePicker({ suggestedName });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      throw error;
    }
    const response = await fetch(url);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    const stream = await handle.createWritable();
    await stream.write(blob);
    await stream.close();
    return;
  }

  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = suggestedName;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
}

// -----------------------------------------------------------------------------
// Social Configuration
// -----------------------------------------------------------------------------

export interface SocialConfig {
  /**
   * Deprecated global allowlist. Kept only so an existing social.json round-trips
   * unchanged; the backend fans it out to every platform and warns. Authorization
   * is per-platform — see each platform's own `allowed_users`.
   */
  allowed_users?: string[];
  model?: string;
  memory_enabled?: boolean;
  tools?: string[] | null;
  mcp_enabled?: Record<string, boolean> | null;
  [key: string]: any;
}

function getSocialConfigDefaults(): SocialConfig {
  const defaults: SocialConfig = {};
  for (const [key, value] of Object.entries(socialExampleConfig)) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) continue;

    const platformDefaults = { ...(value as Record<string, unknown>) };
    if ('enabled' in platformDefaults) {
      platformDefaults.enabled = false;
    }
    defaults[key] = platformDefaults;
  }
  return defaults;
}

function withSocialConfigDefaults(config: SocialConfig): SocialConfig {
  const defaults = getSocialConfigDefaults();
  return {
    ...defaults,
    ...config,
    ...Object.fromEntries(
      Object.entries(defaults)
        .filter(([, value]) => value && typeof value === 'object' && !Array.isArray(value))
        .map(([key, value]) => [
          key,
          {
            ...(value as Record<string, unknown>),
            ...(config[key] || {}),
          },
        ])
    ),
  };
}

export interface PairingRequest {
  token: string;
  sender_id: string;
  sender_name: string;
  platform: string;
  intro: string;
  state: string;
  requested_at: number;
  expires_at: number;
}

export async function fetchPairings(): Promise<PairingRequest[]> {
  try {
    const res = await fetch(`${getApiBase()}/social/pairing`);
    if (!res.ok) return [];
    const data = await res.json();
    return data.pairings || [];
  } catch {
    return [];
  }
}

export async function approvePairing(token: string): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/social/pairing/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export async function denyPairing(token: string): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/social/pairing/deny`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export interface WeChatLoginSession {
  session_id: string;
  status: string;
  qrcode: string;
  qrcode_img_content?: string | null;
  qrcode_url?: string | null;
  base_url: string;
  expires_at: number;
}

export interface WeChatLoginStatus extends WeChatLoginSession {
  bot_token?: string | null;
  authorized_user_id?: string | null;
  bot_id?: string | null;
}

export async function startWeChatLogin(baseUrl?: string): Promise<WeChatLoginSession> {
  const res = await fetch(`${getApiBase()}/social/wechat/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ base_url: baseUrl }),
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    if (res.status === 404) {
      throw new Error(
        'WeChat login is not available in the running backend. Restart Suzent after updating.'
      );
    }
    throw new Error(error.error || 'Failed to start WeChat login');
  }
  return res.json();
}

export async function pollWeChatLogin(sessionId: string): Promise<WeChatLoginStatus> {
  const res = await fetch(`${getApiBase()}/social/wechat/login/${sessionId}`);
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    if (res.status === 404) {
      throw new Error(
        'WeChat login is not available in the running backend. Restart Suzent after updating.'
      );
    }
    throw new Error(error.error || 'Failed to poll WeChat login');
  }
  return res.json();
}

export interface BotSetup {
  bot_name: string;
  link: string;
  owner_id: string | null;
  reads_messages: boolean;
  claim?: { id: string; code: string };
}

export interface BotClaim {
  status: 'connecting' | 'waiting' | 'claimed' | 'expired';
  user_id?: string;
}

/** `code` is a reason the backend names, such as `invalid_token`. */
export class BotSetupError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}

export async function setUpBot(
  platform: string,
  tokens: Record<string, string>
): Promise<BotSetup> {
  const res = await fetch(`${getApiBase()}/social/setup/${platform}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(tokens),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new BotSetupError(body.error || 'failed');
  }
  return res.json();
}

export async function getBotClaim(claimId: string): Promise<BotClaim> {
  const res = await fetch(`${getApiBase()}/social/setup/claims/${claimId}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export interface FeishuLoginSession {
  session_id: string;
  status: 'pending' | 'confirmed' | 'denied' | 'expired';
  qr_url: string;
  expires_at: number;
  app_id?: string;
  app_secret?: string;
  domain?: string;
  authorized_user_id?: string | null;
}

async function requestFeishuLogin(path: string, init?: RequestInit): Promise<FeishuLoginSession> {
  const res = await fetch(`${getApiBase()}/social/feishu/login${path}`, init);
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw new Error(error.error || `HTTP ${res.status}`);
  }
  return res.json();
}

export function startFeishuLogin(): Promise<FeishuLoginSession> {
  return requestFeishuLogin('', { method: 'POST' });
}

export function pollFeishuLogin(sessionId: string): Promise<FeishuLoginSession> {
  return requestFeishuLogin(`/${sessionId}`);
}

export async function fetchSocialConfig(): Promise<SocialConfig> {
  try {
    const res = await fetch(`${getApiBase()}/config/social`);
    if (!res.ok) return withSocialConfigDefaults({});
    const data = await res.json();
    return withSocialConfigDefaults(data.config || {});
  } catch (e) {
    console.error('Error fetching social config:', e);
    return withSocialConfigDefaults({});
  }
}

// -----------------------------------------------------------------------------
// Cron Jobs / Automation
// -----------------------------------------------------------------------------

export type ScheduleKind = 'cron' | 'interval' | 'once' | 'webhook';
export type ContextMode = 'isolated' | 'bound';
export type TaskSource = 'user' | 'agent' | 'preset' | 'heartbeat';

export interface CronJob {
  id: number;
  name: string;
  cron_expr: string;
  prompt: string;
  active: boolean;
  delivery_mode: 'announce' | 'none';
  model_override: string | null;
  retry_count: number;
  /** How next_run_at is computed: a cron expression, a fixed gap, a single run_at,
   *  or never, for a webhook task that runs when its URL is called. */
  schedule_kind: ScheduleKind;
  interval_minutes: number | null;
  run_at: string | null;
  /** IANA name; null means the machine's local time. */
  timezone: string | null;
  jitter_seconds: number;
  catch_up: 'skip' | 'run_once';
  /** Set when the task runs inside an existing conversation. */
  chat_id: string | null;
  context_mode: ContextMode;
  /** Roll a bound turn back out of the chat when it has nothing to report. */
  suppress_ok: boolean;
  source: TaskSource;
  chat_title: string | null;
  last_run_at: string | null;
  next_run_at: string | null;
  last_result: string | null;
  last_error: string | null;
  chat_updated_at: string | null;
  last_run_finished_at: string | null;
  is_running: boolean;
  unread_count: number;
  created_at: string;
  updated_at: string;
}

/** A freshly minted webhook: its path on this machine, and its address
 *  through the relay when one is set up. Never returned again. */
export interface WebhookUrls {
  webhook_path?: string;
  webhook_relay_url?: string;
}

/** A saved task, plus its webhook URLs when this save minted one. */
export interface CronJobSaveResult extends WebhookUrls {
  job: CronJob;
}

/** The full URL for a webhook path the backend returned. */
export function webhookUrl(path: string): string {
  return `${getApiBase() || window.location.origin}${path}`;
}

export interface CronNotification {
  job_id: number | null;
  /** The chat a click on the notification opens. */
  chat_id?: string | null;
  /** The Mailbox item a click on a Mailbox notification focuses. */
  mailbox_item_id?: number | null;
  job_name: string;
  result: string;
  source?: string;
  timestamp: string;
}

export interface BindableChat {
  id: string;
  title: string;
}

/** Chats a scheduled task can be bound to.
 *
 * Cron's own isolated chats are filtered out: binding a task to another task's
 * chat is never what someone means, and it would make the list mostly noise.
 */
export async function fetchBindableChats(limit = 100): Promise<BindableChat[]> {
  const res = await fetch(`${getApiBase()}${resourcePaths.chats()}?limit=${limit}`);
  if (!res.ok) throw new Error('Failed to fetch chats');
  const data = await res.json();
  return (data.chats || [])
    .filter((chat: { platform?: string }) => (chat.platform || '').toLowerCase() !== 'cron')
    .map((chat: { id: string; title?: string }) => ({
      id: chat.id,
      title: chat.title || chat.id.slice(0, 8),
    }));
}

export async function fetchCronJobs(): Promise<CronJob[]> {
  const res = await fetch(`${getApiBase()}/cron/jobs`);
  if (!res.ok) throw new Error('Failed to fetch cron jobs');
  const data = await res.json();
  return data.jobs || [];
}

export async function createCronJob(job: {
  name: string;
  prompt: string;
  cron_expr?: string;
  active?: boolean;
  delivery_mode?: string;
  model_override?: string | null;
  schedule_kind?: ScheduleKind;
  interval_minutes?: number | null;
  run_at?: string | null;
  timezone?: string | null;
  jitter_seconds?: number;
  catch_up?: 'skip' | 'run_once';
  chat_id?: string | null;
  context_mode?: ContextMode;
  suppress_ok?: boolean;
}): Promise<CronJobSaveResult> {
  const res = await fetch(`${getApiBase()}/cron/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(job),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || 'Failed to create cron job');
  }
  return res.json();
}

export async function updateCronJob(
  jobId: number,
  updates: Partial<CronJob>
): Promise<CronJobSaveResult> {
  const res = await fetch(`${getApiBase()}/cron/jobs/${jobId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || 'Failed to update cron job');
  }
  return res.json();
}

/** Issue a new URL for a webhook task; the old one stops working. */
export async function regenerateWebhook(jobId: number): Promise<WebhookUrls> {
  const res = await fetch(`${getApiBase()}/cron/jobs/${jobId}/webhook/regenerate`, {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || 'Failed to issue a new webhook URL');
  }
  return res.json();
}

export async function deleteCronJob(jobId: number): Promise<void> {
  const res = await fetch(`${getApiBase()}/cron/jobs/${jobId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete cron job');
}

export async function triggerCronJob(jobId: number): Promise<void> {
  const res = await fetch(`${getApiBase()}/cron/jobs/${jobId}/trigger`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to trigger cron job');
}

export async function fetchCronStatus(): Promise<{
  scheduler_running: boolean;
  total_jobs: number;
  active_jobs: number;
}> {
  const res = await fetch(`${getApiBase()}/cron/status`);
  if (!res.ok) throw new Error('Failed to fetch cron status');
  return res.json();
}

export interface MailboxDestination {
  /** `regent`, `user`, `none` or `project:<id>`. */
  value: string;
  kind: 'regent' | 'project' | 'user' | 'none';
  project: string | null;
}

export interface MailboxPresentation {
  threadKey: string;
  title: string;
  source: string;
  context: string | null;
  icon: string;
  activity: string | null;
  detail: string | null;
}

export interface MailboxItem {
  presentation?: MailboxPresentation;
  id: number;
  source_kind: 'webhook' | 'email' | 'peer' | 'schedule' | string;
  source_name: string;
  event_type: string;
  signature: string;
  summary: string;
  headers: Record<string, string>;
  payload: string;
  /** The list carries only the start of a long payload; fetchMailboxItem has it whole. */
  payload_truncated?: boolean;
  route_status: 'routed' | 'unrouted' | 'error' | 'queued' | 'notified';
  target_chat_id: string | null;
  target_label: string | null;
  rule_origin: 'learned' | 'pinned' | 'manual' | string;
  reason: string | null;
  inbox_message_id: string | null;
  spooled_at: string | null;
  read_at: string | null;
  created_at: string | null;
}

export type MailboxCadence = 'now' | 'digest';

export interface MailboxRule {
  id: number;
  signature: string;
  name: string;
  source_kind: string;
  /** A MailboxDestination value, or `session:<id>` for an older rule. */
  destination: string;
  target_label: string | null;
  cadence: MailboxCadence;
  digest_minutes: number;
  prompt: string | null;
  origin: 'learned' | 'pinned';
  reason: string | null;
  hit_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface MailboxListResponse {
  items: MailboxItem[];
  has_more?: boolean;
  counts: { all: number; routed: number; unrouted: number; unread: number };
  destinations: MailboxDestination[];
  endpoint: WebhookUrls;
}

/** Fired after notifications are marked read, so the sidebar badge refreshes. */
export const MAILBOX_UNREAD_EVENT = 'suzent:mailbox-unread';

export async function fetchMailboxUnread(): Promise<number> {
  try {
    const res = await fetch(`${getApiBase()}/mailbox/unread`);
    if (!res.ok) return 0;
    return (await res.json()).unread ?? 0;
  } catch {
    return 0;
  }
}

export async function markMailboxRead(ids?: number[]): Promise<number> {
  const { unread } = await createResourceClient(getApiBase).readMailbox(
    ids ? { ids } : { all: true }
  );
  window.dispatchEvent(new CustomEvent(MAILBOX_UNREAD_EVENT, { detail: unread }));
  return unread;
}

export async function markMailboxUnread(ids: number[]): Promise<number> {
  const res = await fetch(`${getApiBase()}/mailbox/unread`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  });
  if (!res.ok) throw new Error('Failed to mark mailbox notifications unread');
  const { unread } = (await res.json()) as { marked: number; unread: number };
  window.dispatchEvent(new CustomEvent(MAILBOX_UNREAD_EVENT, { detail: unread }));
  return unread;
}

export async function fetchMailboxItems(params?: {
  route_status?: string;
  source_kind?: string;
  exclude_source_kind?: string;
  unread_only?: boolean;
  offset?: number;
  limit?: number;
}): Promise<MailboxListResponse> {
  const q = new URLSearchParams();
  if (params?.route_status && params.route_status !== 'all')
    q.set('route_status', params.route_status);
  if (params?.source_kind) q.set('source_kind', params.source_kind);
  if (params?.exclude_source_kind) q.set('exclude_source_kind', params.exclude_source_kind);
  if (params?.unread_only) q.set('unread_only', '1');
  if (params?.offset) q.set('offset', String(params.offset));
  if (params?.limit) q.set('limit', String(params.limit));
  const qs = q.toString();
  const res = await fetch(`${getApiBase()}/mailbox/items${qs ? `?${qs}` : ''}`);
  if (!res.ok) throw new Error('Failed to fetch mailbox items');
  return res.json();
}

export async function fetchMailboxItem(itemId: number): Promise<MailboxItem> {
  const res = await fetch(`${getApiBase()}/mailbox/items/${itemId}`);
  if (!res.ok) throw new Error('Failed to fetch mailbox item');
  return ((await res.json()) as { item: MailboxItem }).item;
}

export async function routeMailboxItem(
  itemId: number,
  body: { action: 'route' | 'none'; target_chat_id?: string | null; pin_rule?: boolean }
): Promise<{ item: MailboxItem }> {
  const res = await fetch(`${getApiBase()}/mailbox/items/${itemId}/route`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error('Failed to route mailbox item');
  return res.json();
}

export async function deleteMailboxItem(itemId: number): Promise<void> {
  const res = await fetch(`${getApiBase()}/mailbox/items/${itemId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete mailbox item');
}

export async function fetchMailboxRules(): Promise<{
  rules: MailboxRule[];
  destinations: MailboxDestination[];
}> {
  const res = await fetch(`${getApiBase()}/mailbox/rules`);
  if (!res.ok) throw new Error('Failed to fetch mailbox rules');
  return res.json();
}

export async function updateMailboxRule(
  ruleId: number,
  body: {
    destination: string;
    cadence?: MailboxCadence;
    digest_minutes?: number;
    prompt?: string | null;
    reason?: string;
  }
): Promise<{ rule: MailboxRule }> {
  const res = await fetch(`${getApiBase()}/mailbox/rules/${ruleId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error('Failed to update mailbox rule');
  return res.json();
}

export async function deleteMailboxRule(ruleId: number): Promise<void> {
  const res = await fetch(`${getApiBase()}/mailbox/rules/${ruleId}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete mailbox rule');
}

export async function rotateMailboxEndpoint(): Promise<WebhookUrls> {
  const res = await fetch(`${getApiBase()}/mailbox/endpoint/rotate`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to rotate mailbox endpoint');
  return res.json();
}

const pendingReadRequests = new Map<string, Promise<void>>();

export function markChatRead(chatId: string): Promise<void> {
  const pending = pendingReadRequests.get(chatId);
  if (pending) return pending;
  const request = postChatRead(chatId).finally(() => pendingReadRequests.delete(chatId));
  pendingReadRequests.set(chatId, request);
  return request;
}

async function postChatRead(chatId: string): Promise<void> {
  try {
    await fetch(`${getApiBase()}${resourcePaths.markRead(chatId)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
  } catch {
    // Read status is best effort.
  }
}

export interface GitRepositoryFileStatus {
  path: string;
  status: string;
}

export interface GitPullRequestStatus {
  number: number;
  title: string;
  state: 'OPEN' | 'MERGED' | 'CLOSED' | string;
  is_draft?: boolean;
  url: string;
  head_branch?: string;
  owner?: string;
  repo?: string;
  review_status?: 'APPROVED' | 'CHANGES_REQUESTED' | 'REVIEW_REQUIRED' | 'NONE' | string;
  merge_state?: string;
  ci_status?: 'PASSING' | 'FAILING' | 'PENDING' | 'NONE' | string;
  ci_passed?: number;
  ci_failed?: number;
  ci_pending?: number;
  ci_total?: number;
}

export interface GitRepositoryStatus {
  name: string;
  path: string;
  primary: boolean;
  branch: string;
  commit: string;
  detached: boolean;
  ahead: number;
  behind: number;
  staged: number;
  modified: number;
  untracked: number;
  conflicted: number;
  additions: number;
  deletions: number;
  clean: boolean;
  total_changed: number;
  files: GitRepositoryFileStatus[];
  is_worktree?: boolean;
  worktree_slug?: string | null;
  main_repo_path?: string | null;
  merged?: boolean;
  pr?: GitPullRequestStatus | null;
}

export interface ChatGitStatusResponse {
  repositories: GitRepositoryStatus[];
  pull_requests?: GitPullRequestStatus[];
}

export interface PullRequestLookupRef {
  owner: string;
  repo: string;
  number: number;
}

export interface PullRequestStatusBatchResponse {
  pull_requests: GitPullRequestStatus[];
  unavailable: string[];
}

export async function fetchChatGitStatus(
  chatId: string,
  options?: { refresh?: boolean; signal?: AbortSignal }
): Promise<ChatGitStatusResponse> {
  const query = options?.refresh ? '?refresh=1' : '';
  const response = await fetch(
    `${getApiBase()}${resourcePaths.chatGitStatus(chatId)}${query}`,
    options?.signal ? { signal: options.signal } : undefined
  );
  if (!response.ok) throw new Error('Failed to load git status');
  return response.json();
}

export async function fetchPullRequestStatuses(
  pullRequests: PullRequestLookupRef[],
  options?: { refresh?: boolean; signal?: AbortSignal }
): Promise<PullRequestStatusBatchResponse> {
  const response = await fetch(`${getApiBase()}/api/git/pull-requests/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      pull_requests: pullRequests,
      refresh: Boolean(options?.refresh),
    }),
    ...(options?.signal ? { signal: options.signal } : {}),
  });
  if (!response.ok) {
    throw new Error(`Failed to load pull request statuses: ${response.status}`);
  }
  return response.json();
}

export interface ForkChatResponse {
  new_chat_id: string;
  restored_files_count: number;
  chat_summary?: ChatSummary;
  config?: Partial<ChatConfig>;
}

export interface ForkChatOptions {
  messageIndex?: number;
  title?: string;
  targetRuntime?: 'native' | 'acp';
  targetModel?: string;
  targetAcpAgentId?: string;
  targetAcpAgentName?: string;
}

export async function forkChat(
  chatId: string,
  messageIndexOrOptions?: number | ForkChatOptions
): Promise<ForkChatResponse> {
  const opts: ForkChatOptions =
    typeof messageIndexOrOptions === 'number'
      ? { messageIndex: messageIndexOrOptions }
      : messageIndexOrOptions || {};
  const payload: Record<string, unknown> = {};
  if (opts.messageIndex !== undefined) payload.message_index = opts.messageIndex;
  if (opts.title !== undefined) payload.title = opts.title;
  if (opts.targetRuntime !== undefined) payload.target_runtime = opts.targetRuntime;
  if (opts.targetModel !== undefined) payload.target_model = opts.targetModel;
  if (opts.targetAcpAgentId !== undefined) payload.target_acp_agent_id = opts.targetAcpAgentId;
  if (opts.targetAcpAgentName !== undefined) {
    payload.target_acp_agent_name = opts.targetAcpAgentName;
  }
  const response = await fetch(`${getApiBase()}${resourcePaths.forkChat(chatId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || 'Failed to fork conversation');
  return body;
}

export async function drainCronNotifications(): Promise<CronNotification[]> {
  try {
    const res = await fetch(`${getApiBase()}/cron/notifications`);
    if (!res.ok) return [];
    const data = await res.json();
    return data.notifications || [];
  } catch {
    return [];
  }
}

export interface CronRun {
  id: number;
  job_id: number;
  started_at: string;
  finished_at: string | null;
  status: 'running' | 'success' | 'error';
  result: string | null;
  error: string | null;
}

export async function fetchCronJobRuns(jobId: number, limit = 20): Promise<CronRun[]> {
  const res = await fetch(`${getApiBase()}/cron/jobs/${jobId}/runs?limit=${limit}`);
  if (!res.ok) return [];
  const data = await res.json();
  return data.runs || [];
}

// -----------------------------------------------------------------------------
// Heartbeat
// -----------------------------------------------------------------------------

export type HeartbeatOutcome = 'ok' | 'alert' | 'skipped' | 'busy' | 'error';

export interface HeartbeatStatus {
  enabled: boolean;
  running: boolean;
  runner_enabled?: boolean;
  is_running?: boolean;
  chat_busy?: boolean;
  interval_minutes: number;
  polling_interval?: number;
  heartbeat_instructions?: string;
  last_run_at: string | null;
  next_run_at?: string | null;
  last_result: string | null;
  last_error: string | null;
  last_outcome?: HeartbeatOutcome | null;
  last_outcome_reason?: string | null;
  heartbeat_due?: boolean;
  active_sessions?: Array<{
    chat_id: string;
    title: string;
    interval_minutes: number;
    last_run_at: string | null;
    next_run_at?: string | null;
    last_outcome?: HeartbeatOutcome | null;
    last_error?: string | null;
    is_running: boolean;
    unread_count: number;
  }>;
}

export interface HeartbeatTriggerResult {
  success: boolean;
  status: 'started' | 'busy' | 'already_running' | 'not_found' | string;
  error?: string;
}

export async function fetchHeartbeatStatus(chatId?: string): Promise<HeartbeatStatus> {
  const url = chatId
    ? `${getApiBase()}/heartbeat/status?chat_id=${encodeURIComponent(chatId)}`
    : `${getApiBase()}/heartbeat/status`;
  const res = await fetch(url);
  if (!res.ok) throw new Error('Failed to fetch heartbeat status');
  return res.json();
}

export async function enableHeartbeat(chatId?: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/heartbeat/enable`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(chatId ? { chat_id: chatId } : {}),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || 'Failed to enable heartbeat');
  }
}

export async function disableHeartbeat(chatId?: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/heartbeat/disable`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(chatId ? { chat_id: chatId } : {}),
  });
  if (!res.ok) throw new Error('Failed to disable heartbeat');
}

export async function triggerHeartbeat(chatId?: string): Promise<HeartbeatTriggerResult> {
  const res = await fetch(`${getApiBase()}/heartbeat/trigger`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(chatId ? { chat_id: chatId } : {}),
  });
  const data = (await res.json().catch(() => ({}))) as Partial<HeartbeatTriggerResult>;
  if (!res.ok) {
    throw new Error(data.error || 'Failed to trigger heartbeat');
  }
  return {
    success: data.success !== false,
    status: data.status || (data.success !== false ? 'started' : 'error'),
    error: data.error,
  };
}

export async function setHeartbeatInterval(minutes: number, chatId?: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/heartbeat/interval`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ interval_minutes: minutes, chat_id: chatId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error || 'Failed to set heartbeat interval');
  }
}

export async function fetchHeartbeatMd(
  chatId?: string
): Promise<{ content: string; exists: boolean }> {
  if (!chatId) return { content: '', exists: false };
  const res = await fetch(`${getApiBase()}/heartbeat/md?chat_id=${encodeURIComponent(chatId)}`);
  if (!res.ok) return { content: '', exists: false };
  return res.json();
}

export async function saveHeartbeatMd(content: string, chatId?: string): Promise<boolean> {
  if (!chatId) return false;
  const res = await fetch(`${getApiBase()}/heartbeat/md`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content, chat_id: chatId }),
  });
  return res.ok;
}

export interface HeartbeatGlobalConfig {
  allowed_tools?: string[];
}

export async function fetchHeartbeatGlobalConfig(): Promise<HeartbeatGlobalConfig> {
  try {
    const res = await fetch(`${getApiBase()}/heartbeat/config`);
    if (!res.ok) return {};
    return res.json();
  } catch {
    return {};
  }
}

export async function saveHeartbeatGlobalConfig(cfg: HeartbeatGlobalConfig): Promise<void> {
  await fetch(`${getApiBase()}/heartbeat/config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cfg),
  });
}

export async function saveResumeAfterRestart(enabled: boolean): Promise<void> {
  const res = await fetch(`${getApiBase()}/config/resume-after-restart`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function saveVectorMemory(enabled: boolean): Promise<void> {
  const res = await fetch(`${getApiBase()}/config/vector-memory`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

// -----------------------------------------------------------------------------
// Cost Tracking
// -----------------------------------------------------------------------------

export function getLocalTzOffsetMinutes(): number {
  return -new Date().getTimezoneOffset();
}

export interface CostPreviousPeriod {
  total_cost_usd: number;
  total_tokens: number;
  total_calls: number;
}

export interface CostGlobal {
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cache_read_tokens?: number;
  total_cache_write_tokens?: number;
  estimated_cache_savings_usd?: number;
  total_calls: number;
  active_days?: number;
  span_days?: number;
  days: number;
  previous?: CostPreviousPeriod | null;
}

export interface CostDaily {
  date: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens?: number;
  cache_write_tokens?: number;
  calls: number;
}

export interface ChatCostSummary {
  chat_id: string;
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cache_write_tokens: number;
  total_cache_read_tokens: number;
  total_calls?: number;
}

export async function fetchGlobalCost(
  days: number | 'all' = 30,
  tzOffsetMinutes = getLocalTzOffsetMinutes()
): Promise<CostGlobal> {
  const daysParam = days === 'all' ? 'all' : String(days);
  const res = await fetch(
    `${getApiBase()}/config/cost/global?days=${daysParam}&tz_offset=${tzOffsetMinutes}`
  );
  if (!res.ok) throw new Error('Failed to fetch global cost');
  return res.json();
}

export async function fetchChatCost(chatId: string): Promise<ChatCostSummary> {
  const res = await fetch(`${getApiBase()}/config/cost/chat/${encodeURIComponent(chatId)}`);
  if (!res.ok) throw new Error('Failed to fetch chat cost');
  return res.json();
}

export async function fetchDailyCost(
  days: number | 'all' = 30,
  tzOffsetMinutes = getLocalTzOffsetMinutes()
): Promise<CostDaily[]> {
  const daysParam = days === 'all' ? 'all' : String(days);
  const res = await fetch(
    `${getApiBase()}/config/cost/daily?days=${daysParam}&tz_offset=${tzOffsetMinutes}`
  );
  if (!res.ok) throw new Error('Failed to fetch daily cost');
  return res.json();
}

export async function fetchHourlyCost(days = 1): Promise<CostDaily[]> {
  const res = await fetch(`${getApiBase()}/config/cost/hourly?days=${days}`);
  if (!res.ok) throw new Error('Failed to fetch hourly cost');
  return res.json();
}

export async function fetchActivityGrid(
  range: string,
  tzOffsetMinutes = getLocalTzOffsetMinutes()
): Promise<CostDaily[]> {
  const res = await fetch(
    `${getApiBase()}/config/cost/activity-grid?range=${encodeURIComponent(range)}&tz_offset=${tzOffsetMinutes}`
  );
  if (!res.ok) throw new Error('Failed to fetch activity grid');
  return res.json();
}

export interface CostModel {
  model: string;
  provider?: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens?: number;
  cache_write_tokens?: number;
  estimated_savings_usd?: number;
  calls: number;
}

export interface CostProvider {
  provider: string;
  model_count: number;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  estimated_savings_usd: number;
  calls: number;
}

export interface CostProject {
  project_id: string;
  project_name: string;
  kind: 'project' | 'system' | 'deleted';
  chat_count: number;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  calls: number;
}

export interface CostChat {
  chat_id: string;
  title: string;
  deleted: boolean;
  project_name: string | null;
  kind: 'chat' | 'subagent' | 'cron' | 'dream' | 'focal';
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  calls: number;
}

export interface CostRole {
  role: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  calls: number;
}

export interface UsageBreakdowns {
  models: CostModel[];
  providers: CostProvider[];
  projects: CostProject[];
  chats: CostChat[];
  roles: CostRole[];
}

export async function fetchModelsCost(days: number | 'all' = 30): Promise<CostModel[]> {
  const daysParam = days === 'all' ? 'all' : String(days);
  const res = await fetch(`${getApiBase()}/config/cost/models?days=${daysParam}`);
  if (!res.ok) throw new Error('Failed to fetch models cost');
  return res.json();
}

export async function fetchUsageBreakdowns(days: number | 'all' = 30): Promise<UsageBreakdowns> {
  const daysParam = days === 'all' ? 'all' : String(days);
  const res = await fetch(`${getApiBase()}/config/cost/breakdowns?days=${daysParam}`);
  if (!res.ok) throw new Error('Failed to fetch usage breakdowns');
  return res.json();
}

export interface ActivityStats {
  cumulative_tokens: number;
  cumulative_cost_usd?: number;
  cumulative_calls?: number;
  active_days?: number;
  peak_tokens: number;
  current_streak: number;
  longest_streak: number;
}

export async function fetchActivityStats(
  tzOffsetMinutes = getLocalTzOffsetMinutes()
): Promise<ActivityStats> {
  const res = await fetch(`${getApiBase()}/config/cost/activity?tz_offset=${tzOffsetMinutes}`);
  if (!res.ok) throw new Error('Failed to fetch activity stats');
  return res.json();
}

export async function saveSocialConfig(config: SocialConfig): Promise<boolean> {
  try {
    const res = await fetch(`${getApiBase()}/config/social`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config }),
    });
    if (!res.ok) throw new Error('Failed to save social config');
    return true;
  } catch (e) {
    console.error(e);
    return false;
  }
}

export async function resolveAcpPermission(
  requestId: string,
  approved: boolean,
  optionId?: string
): Promise<void> {
  const res = await fetch(`${getApiBase()}/acp/permissions/${encodeURIComponent(requestId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ approved, option_id: optionId }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(
      (detail as { error?: string }).error || `Failed to resolve permission: ${res.status}`
    );
  }
}

export type QuickApprovalResolutionStatus = 'resolved' | 'already_resolved' | 'stale';

export interface QuickApprovalResolutionResult {
  status: QuickApprovalResolutionStatus;
  approved?: boolean;
  reason?: string;
}

/**
 * Idempotently resolves a suspended chat's pending native tool approvals
 * (once-scoped). Intended for out-of-window triggers such as native OS
 * notification action buttons.
 */
export async function resolveChatApprovals(
  chatId: string,
  approved: boolean,
  approvals: ReadonlyArray<{ approvalId: string; toolCallId: string }>
): Promise<QuickApprovalResolutionResult> {
  const res = await fetch(`${getApiBase()}/chats/${encodeURIComponent(chatId)}/approvals/resolve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      approved,
      approvals: approvals.map((a) => ({
        approval_id: a.approvalId,
        tool_call_id: a.toolCallId,
      })),
    }),
  });
  const data = (await res.json().catch(() => ({}))) as Partial<QuickApprovalResolutionResult> & {
    error?: string;
  };
  if (res.status === 404 || res.status === 409) {
    return { status: 'already_resolved', reason: data.reason || data.error };
  }
  if (!res.ok) {
    throw new Error(data.error || `Failed to resolve approvals: ${res.status}`);
  }
  const status =
    data.status === 'resolved' || data.status === 'already_resolved' || data.status === 'stale'
      ? data.status
      : 'resolved';
  return { status, approved: data.approved, reason: data.reason };
}

/**
 * Idempotently resolves a parked ACP permission request. Returns
 * `'already_resolved'` silently if the request was already answered or timed out.
 */
export async function resolveAcpPermissionIfPending(
  requestId: string,
  approved: boolean,
  optionId?: string
): Promise<QuickApprovalResolutionStatus> {
  const res = await fetch(`${getApiBase()}/acp/permissions/${encodeURIComponent(requestId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ approved, option_id: optionId }),
  });
  if (res.status === 404) {
    return 'already_resolved';
  }
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(
      (detail as { error?: string }).error || `Failed to resolve permission: ${res.status}`
    );
  }
  return 'resolved';
}

// ─── A2A (Agent2Agent) ───────────────────────────────────────────────
// The open half of the mesh: agents reached by URL and the standard protocol,
// alongside the Suzent-native peers above. See src/suzent/a2a/.

export interface A2ASkill {
  id: string;
  name: string;
  description?: string;
  tags?: string[];
  examples?: string[];
}

export interface A2ACard {
  protocolVersion?: string;
  name: string;
  description?: string;
  url?: string;
  version?: string;
  preferredTransport?: string;
  capabilities?: { streaming?: boolean; pushNotifications?: boolean };
  securitySchemes?: Record<string, { type?: string; scheme?: string; description?: string }>;
  skills?: A2ASkill[];
}

/** This device's own published identity. */
export interface A2AStatus {
  enabled: boolean;
  card_url: string;
  rpc_url: string;
  name: string;
  environment: string;
  node_identity: string;
  version: string;
  card: A2ACard;
}

/** An external agent we may delegate to. */
export interface A2AAgent {
  agent_id: string;
  name: string;
  base_url: string;
  rpc_url: string;
  enabled: boolean;
  has_token: boolean;
  card?: A2ACard | null;
  added_at: string;
}

export type A2ATaskState =
  | 'submitted'
  | 'working'
  | 'input-required'
  | 'auth-required'
  | 'completed'
  | 'canceled'
  | 'failed'
  | 'rejected'
  | 'unknown';

/** Our view of a task we delegated to a remote agent. */
export interface A2AOutboundTask {
  agent_id: string;
  agent_name: string;
  task_id: string;
  context_id: string;
  state: A2ATaskState;
  message: string;
  prompt: string;
  created_at: string;
  updated_at: string;
}

/** A task another agent gave us. */
export interface A2AInboundTask {
  id: string;
  context_id: string;
  state: A2ATaskState;
  timestamp?: string;
  message: string;
}

async function a2aJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    // Route errors carry a JSON `error`; fall back to raw text for anything else.
    let detail = '';
    try {
      detail = ((await res.json()) as { error?: string }).error || '';
    } catch {
      detail = await res.text().catch(() => '');
    }
    throw new Error(detail || fallback);
  }
  return (await res.json()) as T;
}

export interface ExternalAgentAccess {
  memory_read: boolean;
  memory_write: boolean;
  chats_read: boolean;
  notify: boolean;
}

export async function fetchExternalAgentAccess(): Promise<ExternalAgentAccess | null> {
  const res = await fetch(`${getApiBase()}/external-agents/access`);
  if (!res.ok) return null;
  return (await res.json()) as ExternalAgentAccess;
}

export async function saveExternalAgentAccess(
  changes: Partial<ExternalAgentAccess>
): Promise<ExternalAgentAccess> {
  const res = await fetch(`${getApiBase()}/external-agents/access`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  });
  return a2aJson<ExternalAgentAccess>(res, 'Failed to update external agent access');
}

export async function fetchA2AStatus(): Promise<A2AStatus | null> {
  const res = await fetch(`${getApiBase()}/a2a/status`);
  if (!res.ok) return null;
  return (await res.json()) as A2AStatus;
}

export async function saveA2AStatus(updates: {
  enabled?: boolean;
  agent_name?: string;
}): Promise<A2AStatus> {
  const res = await fetch(`${getApiBase()}/a2a/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  return a2aJson<A2AStatus>(res, 'Failed to update A2A settings');
}

export async function fetchA2AAgents(): Promise<A2AAgent[]> {
  const res = await fetch(`${getApiBase()}/a2a/agents`);
  if (!res.ok) return [];
  return ((await res.json()).agents || []) as A2AAgent[];
}

export async function addA2AAgent(url: string, token = ''): Promise<A2AAgent> {
  const res = await fetch(`${getApiBase()}/a2a/agents`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, token }),
  });
  return a2aJson<A2AAgent>(res, 'Could not add that agent');
}

export async function refreshA2AAgent(agentId: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/a2a/agents/${agentId}/refresh`, { method: 'POST' });
  await a2aJson(res, 'Could not refresh that agent card');
}

export async function setA2AAgentEnabled(agentId: string, enabled: boolean): Promise<void> {
  const res = await fetch(`${getApiBase()}/a2a/agents/${agentId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  await a2aJson(res, 'Could not update that agent');
}

export async function removeA2AAgent(agentId: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/a2a/agents/${agentId}`, { method: 'DELETE' });
  await a2aJson(res, 'Could not remove that agent');
}

/**
 * Delegate a task, or answer one that is waiting on `input-required` by passing
 * the `taskId` the remote agent paused on.
 */
export async function sendToA2AAgent(
  agentId: string,
  text: string,
  options: { taskId?: string; contextId?: string } = {}
): Promise<{ kind: 'task' | 'message'; task?: A2AOutboundTask; summary: string }> {
  const res = await fetch(`${getApiBase()}/a2a/agents/${agentId}/send`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, task_id: options.taskId, context_id: options.contextId }),
  });
  return a2aJson(res, 'The remote agent could not be reached');
}

export async function fetchA2AOutboundTasks(): Promise<A2AOutboundTask[]> {
  const res = await fetch(`${getApiBase()}/a2a/outbound`);
  if (!res.ok) return [];
  return ((await res.json()).tasks || []) as A2AOutboundTask[];
}

export async function fetchA2AInboundTasks(): Promise<A2AInboundTask[]> {
  const res = await fetch(`${getApiBase()}/a2a/tasks`);
  if (!res.ok) return [];
  return ((await res.json()).tasks || []) as A2AInboundTask[];
}

export async function refreshA2AOutboundTask(
  agentId: string,
  taskId: string
): Promise<A2AOutboundTask> {
  const res = await fetch(`${getApiBase()}/a2a/outbound/${agentId}/${taskId}/refresh`, {
    method: 'POST',
  });
  return (await a2aJson<{ task: A2AOutboundTask }>(res, 'Could not refresh that task')).task;
}

export async function cancelA2AOutboundTask(
  agentId: string,
  taskId: string
): Promise<A2AOutboundTask> {
  const res = await fetch(`${getApiBase()}/a2a/outbound/${agentId}/${taskId}/cancel`, {
    method: 'POST',
  });
  return (await a2aJson<{ task: A2AOutboundTask }>(res, 'Could not cancel that task')).task;
}

/**
 * Invoke a capability on a connected node (a phone, TV, or any device that
 * joined the mesh). Params are shaped by the capability's own `params_schema`,
 * which the device advertised at handshake — the server rejects anything the
 * device did not offer.
 */
export async function invokeNode(
  nodeId: string,
  command: string,
  params: Record<string, unknown> = {}
): Promise<{ success: boolean; result?: unknown; error?: string | null }> {
  const res = await fetch(`${getApiBase()}/nodes/${nodeId}/invoke`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command, params }),
  });
  if (!res.ok) {
    let detail = '';
    try {
      detail = ((await res.json()) as { error?: string }).error || '';
    } catch {
      detail = await res.text().catch(() => '');
    }
    throw new Error(detail || `Invoke failed (HTTP ${res.status})`);
  }
  return res.json();
}

/**
 * Trigger a Suzent peer's agent with a prompt and stream its reply.
 *
 * Unlike a node capability (one named command), a peer is a whole agent: this
 * runs a turn on that machine and streams AG-UI events back, so `onDelta` fires
 * as the remote agent types. Returns once the stream closes.
 */
export async function triggerPeer(
  peerId: string,
  prompt: string,
  onDelta: (text: string) => void
): Promise<void> {
  const res = await fetch(`${getApiBase()}/nodes/peers/${peerId}/trigger`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt }),
  });
  if (!res.ok) {
    let detail = '';
    try {
      detail = ((await res.json()) as { error?: string }).error || '';
    } catch {
      detail = await res.text().catch(() => '');
    }
    throw new Error(detail || `Trigger failed (HTTP ${res.status})`);
  }
  if (!res.body) throw new Error('The peer returned no stream');

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // SSE frames are separated by a blank line; keep any partial tail buffered.
    const frames = buffer.split('\n\n');
    buffer = frames.pop() ?? '';
    for (const frame of frames) {
      const line = frame.split('\n').find((l) => l.startsWith('data: '));
      if (!line) continue;
      try {
        const event = JSON.parse(line.slice(6));
        if (event.type === 'TEXT_MESSAGE_CONTENT' && event.delta) {
          onDelta(String(event.delta));
        } else if (event.type === 'RUN_ERROR') {
          throw new Error(String(event.message || 'The remote turn failed'));
        }
      } catch (e) {
        if (e instanceof Error && e.message !== 'Unexpected end of JSON input') throw e;
      }
    }
  }
}

/**
 * List the hardware capabilities of a Suzent peer — a live, best-effort fetch
 * of that machine's own nodes through our grant token. Each entry carries the
 * `node` that owns it, since a peer may have several devices attached.
 *
 * This crosses the network, so call it on demand (when a row is expanded),
 * never on the polling loop.
 */
export async function fetchPeerCapabilities(peerId: string): Promise<NodeCapabilityInfo[]> {
  // The server already caps its own call to the peer, but an unreachable peer
  // or a stalled socket must never leave the UI spinning — fail loudly instead.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  let res: Response;
  try {
    res = await fetch(`${getApiBase()}/nodes/peers/${peerId}/capabilities`, {
      signal: controller.signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new Error('Timed out reading capabilities — the device may be offline.');
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = '';
    try {
      detail = ((await res.json()) as { error?: string }).error || '';
    } catch {
      detail = '';
    }
    throw new Error(detail || `Could not read capabilities (HTTP ${res.status})`);
  }
  return ((await res.json()).capabilities || []) as NodeCapabilityInfo[];
}

/** Run a capability on a Suzent peer's device, proxied through our grant. */
export async function invokePeerCapability(
  peerId: string,
  command: string,
  params: Record<string, unknown> = {}
): Promise<{ success: boolean; result?: unknown; error?: string | null }> {
  const res = await fetch(`${getApiBase()}/nodes/peers/${peerId}/invoke`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command, params }),
  });
  if (!res.ok) {
    let detail = '';
    try {
      detail = ((await res.json()) as { error?: string }).error || '';
    } catch {
      detail = await res.text().catch(() => '');
    }
    throw new Error(detail || `Invoke failed (HTTP ${res.status})`);
  }
  return res.json();
}

// -----------------------------------------------------------------------------
// Online MCP Registry
// -----------------------------------------------------------------------------

export interface RegistryProviderHealth {
  provider: string;
  status: 'ok' | 'stale' | 'degraded' | 'disabled';
  from_cache: boolean;
  cached_at?: number | null;
  error?: string | null;
}

export interface RegistryMcpEnvVar {
  name: string;
  description?: string;
  default?: string;
  isRequired?: boolean;
  isSecret?: boolean;
}

export interface RegistryMcpArgSpec {
  type?: 'positional' | 'named';
  name?: string;
  value?: string;
  valueHint?: string;
  description?: string;
  default?: string;
  isRequired?: boolean;
  isRepeated?: boolean;
  choices?: string[];
  variables?: Record<
    string,
    { description?: string; default?: string; isRequired?: boolean; choices?: string[] }
  >;
}

export interface RegistryMcpPackage {
  registryType?: string;
  registry_name?: string;
  identifier?: string;
  name?: string;
  version?: string;
  runtimeHint?: string;
  runtime_hint?: string;
  transport?: { type?: string; url?: string };
  environmentVariables?: RegistryMcpEnvVar[];
  packageArguments?: RegistryMcpArgSpec[];
  runtimeArguments?: RegistryMcpArgSpec[];
}

export interface RegistryMcpRemote {
  type: 'streamable-http' | 'sse';
  url: string;
  headers?: RegistryMcpEnvVar[];
  variables?: Record<
    string,
    { description?: string; default?: string; isRequired?: boolean; choices?: string[] }
  >;
}

export interface RegistryMcpServer {
  provider: string;
  uid: string;
  name: string;
  title: string;
  description: string;
  version: string;
  stars?: number | null;
  license?: string | null;
  repository_url?: string | null;
  website_url?: string | null;
  icon_url?: string | null;
  transports: Array<'stdio' | 'streamable-http' | 'sse'>;
  packages: RegistryMcpPackage[];
  remotes: RegistryMcpRemote[];
  trust_badge: 'official' | 'verified' | 'community';
  installed: boolean;
  installed_name?: string | null;
}

export interface RegistryMcpSearchResponse {
  items: RegistryMcpServer[];
  next_cursors: Record<string, string | null>;
  source_health: RegistryProviderHealth[];
  from_cache: boolean;
}

export async function fetchMcpRegistry(params: {
  q?: string;
  source?: string;
  cursor?: string | null;
  limit?: number;
  refresh?: boolean;
}): Promise<RegistryMcpSearchResponse> {
  const qs = new URLSearchParams();
  if (params.q) qs.set('q', params.q);
  if (params.source) qs.set('source', params.source);
  if (params.cursor) qs.set('cursor', params.cursor);
  if (params.limit) qs.set('limit', String(params.limit));
  if (params.refresh) qs.set('refresh', '1');
  const res = await fetch(`${getApiBase()}/registry/mcp?${qs.toString()}`);
  if (!res.ok) throw new Error(`Failed to fetch MCP registry (HTTP ${res.status})`);
  return res.json();
}

export async function installMcpRegistryServer(payload: {
  server: RegistryMcpServer;
  provider: string;
  kind: 'remote' | 'package';
  index: number;
  local_name?: string;
  env?: Record<string, string>;
  headers?: Record<string, string>;
  args?: Record<string, string>;
  variables?: Record<string, string>;
  enable?: boolean;
}): Promise<{ success: boolean; name: string; probe?: McpProbeResult }> {
  const res = await fetch(`${getApiBase()}/registry/mcp/install`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((body as { error?: string }).error || `Install failed (HTTP ${res.status})`);
  }
  return body;
}

export type IdentityPreset = 'full' | 'chat' | 'read';

export interface IdentityDevice {
  device_key: string;
  fingerprint: string;
  name: string;
  preset: IdentityPreset;
  can_link: boolean;
  added_at: number;
  hops: number;
  added_by: string | null;
  first: boolean;
  this_device: boolean;
  /** Set for phones. */
  platform: 'ios' | 'android' | null;
  /** In a post-quantum identity, a device signed in with a classic signature only. */
  classical_only?: boolean;
}

export interface IdentityProfile {
  name: string;
  avatar: { kind: 'generated' | 'image'; style: string; version: number };
}

export interface UserIdentity {
  user_key: string;
  /** The post-quantum fingerprint once the identity has one, else the classic one. */
  fingerprint: string;
  post_quantum?: boolean;
  /** The classic fingerprint, shown smaller while some devices may still compare it. */
  legacy_fingerprint?: string | null;
  /** Before the upgrade: devices that must update first, and ones that stay classic. */
  upgrade?: { blocked: string[]; classical: string[] } | null;
  version: number;
  profile: IdentityProfile;
  devices: IdentityDevice[];
}

export interface IdentityState {
  /** `name` is this computer's own name, suggested for its roster entry. */
  device: { key: string; fingerprint: string; name?: string };
  identity: UserIdentity | null;
  /** Another of the user's devices removed this one from the identity. */
  removed?: boolean;
  /** A restored computer waiting for its other devices, or their offer to take it back. */
  rejoin?: { offer: RejoinOffer | null } | null;
}

export interface RejoinOffer {
  /** The device that answered. */
  by: string;
  /** The devices this computer would rejoin. */
  devices: string[];
}

export interface RejoinRequest {
  device_key: string;
  fingerprint: string;
  name: string;
  seen_at: number;
}

async function identityRequest<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(`${getApiBase()}/identity${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', 'x-suzent-identity': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Identity request failed (${res.status})`);
  return data as T;
}

export function fetchIdentity(): Promise<IdentityState> {
  return identityRequest<IdentityState>('', 'GET');
}

export function createIdentity(
  name: string,
  deviceName?: string,
  phrase?: string
): Promise<IdentityState & { phrase: string | null }> {
  return identityRequest('', 'POST', {
    name,
    device_name: deviceName || null,
    phrase: phrase || null,
  });
}

export class IdentityUpgradeError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly devices: string[] = []
  ) {
    super(message);
  }
}

/** Sign the device list with post-quantum signatures too, from the recovery phrase. */
export async function upgradeIdentity(phrase: string): Promise<IdentityState> {
  const res = await fetch(`${getApiBase()}/identity/upgrade`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'x-suzent-identity': '1' },
    body: JSON.stringify({ phrase }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new IdentityUpgradeError(
      data.error || `Upgrade failed (${res.status})`,
      res.status,
      Array.isArray(data.devices) ? data.devices : []
    );
  }
  return data as IdentityState;
}

export function renameIdentity(name: string): Promise<IdentityState> {
  return identityRequest('/profile', 'POST', { name });
}

export function setIdentityDevicePreset(
  deviceKey: string,
  preset: IdentityPreset
): Promise<IdentityState> {
  return identityRequest(`/devices/${deviceKey}/preset`, 'POST', { preset });
}

export function revokeIdentityDevice(
  deviceKey: string
): Promise<IdentityState & { api_keys_at_risk?: number }> {
  return identityRequest(`/devices/${deviceKey}`, 'DELETE');
}

/** A program on this computer (enoxian) that asked to join the identity. */
export interface LocalAttestAsker {
  device_key: string;
  fingerprint: string;
  label: string;
  at: number;
}

export interface LocalAttestRequests {
  pending: LocalAttestAsker[];
  approved: LocalAttestAsker[];
  denied: LocalAttestAsker[];
}

export function fetchLocalAttestRequests(): Promise<LocalAttestRequests> {
  return identityRequest('/local-attest/requests', 'GET');
}

export function decideLocalAttest(deviceKey: string, allow: boolean): Promise<LocalAttestRequests> {
  return identityRequest('/local-attest/decide', 'POST', { device_key: deviceKey, allow });
}

/** The identity enoxian on this computer already has, which Suzent can join. */
export interface LocalEnoxianIdentity {
  name: string;
  user_key: string;
  fingerprint: string;
  devices: number;
  /** Why enoxian may not add this device, when it may not. */
  refusal: string | null;
}

export async function fetchLocalEnoxianIdentity(): Promise<LocalEnoxianIdentity | null> {
  const data = await identityRequest<{ identity: LocalEnoxianIdentity | null }>('/enoxian', 'GET');
  return data.identity;
}

export function joinLocalEnoxianIdentity(deviceName?: string): Promise<IdentityState> {
  return identityRequest('/enoxian/join', 'POST', { device_name: deviceName || null });
}

export interface SharedApiKey {
  name: string;
  provider: string;
  stored: boolean;
  received: boolean;
  /** The computer that sent it, while nobody changed it here. */
  from_device: string | null;
  local_only: boolean;
}

export function fetchSharedApiKeys(): Promise<{ keys: SharedApiKey[]; received: number }> {
  return identityRequest('/keys/status', 'GET');
}

export function setApiKeyLocalOnly(name: string, localOnly: boolean): Promise<{ ok: boolean }> {
  return identityRequest('/keys/local', 'POST', { name, local_only: localOnly });
}

export type LinkStatus = 'waiting' | 'confirm' | 'sending' | 'done' | 'failed' | 'cancelled';

export interface AddDeviceState {
  status: LinkStatus | null;
  expires_at?: number;
  error?: string | null;
  /** The four words, while waiting for the new device. */
  code?: string | null;
  /** The nearby computer the user picked, by name. */
  nearby?: string | null;
  confirmation?: string;
  device_label?: string;
  device_fingerprint?: string;
  /** Whether other devices on the network can reach this one. */
  reachable: boolean;
  addresses: string[];
  /** The relay address, once the mailbox is open there too. */
  relay?: string | null;
  relay_status?: 'off' | 'opening' | 'ready' | 'failed';
  relay_error?: 'unreachable' | 'key' | 'old' | 'refused' | null;
  /** The public pairing server, when the user turned it on for this code. */
  public_mailbox?: string | null;
}

export interface JoinState extends Partial<IdentityState> {
  status: LinkStatus | null;
  expires_at?: number;
  error?: string | null;
  confirmation?: string | null;
  /** The name this computer joins under. */
  device_label?: string;
  /** The name of the computer asking to add this one, as it calls itself. */
  adder?: string | null;
  /** Waiting to be picked from another computer's nearby list. */
  nearby?: boolean;
  /** Whether the user has answered the number on this computer. */
  confirmed?: boolean;
}

export interface NearbyComputer {
  id: string;
  name: string;
  /** The number both computers show once their keys are exchanged. */
  confirmation: string | null;
  fingerprint: string | null;
}

/** Computers on this network waiting to join, as they announce themselves. */
export async function fetchNearbyComputers(): Promise<NearbyComputer[]> {
  const result = await identityRequest<{ nearby: NearbyComputer[] }>('/link/nearby', 'GET');
  return result.nearby;
}

/** Start adding a device by the four words. */
export function startAddDevice(publicMailbox = false): Promise<AddDeviceState> {
  return identityRequest('/link/add', 'POST', { public_mailbox: publicMailbox });
}

/** Add the nearby computer picked by its number; picking it is the approval. */
export function addNearbyComputer(nearby: string, preset: IdentityPreset): Promise<AddDeviceState> {
  return identityRequest('/link/add', 'POST', { nearby, preset });
}

export function fetchAddDevice(): Promise<AddDeviceState> {
  return identityRequest('/link/add', 'GET');
}

export function decideAddDevice(
  approve: boolean,
  name?: string,
  preset?: IdentityPreset
): Promise<AddDeviceState> {
  return identityRequest('/link/add/decide', 'POST', { approve, name, preset });
}

export function startJoinIdentity(
  words: string,
  deviceName?: string,
  address?: string,
  publicMailbox = false
): Promise<JoinState> {
  return identityRequest('/link/join', 'POST', {
    words,
    device_name: deviceName || null,
    address: address || null,
    public_mailbox: publicMailbox,
  });
}

export function fetchJoinIdentity(): Promise<JoinState> {
  return identityRequest('/link/join', 'GET');
}

export function confirmJoinIdentity(accepted: boolean): Promise<JoinState> {
  return identityRequest('/link/join/confirm', 'POST', { accepted });
}

export function fetchRejoinRequests(): Promise<{ requests: RejoinRequest[] }> {
  return identityRequest('/rejoin/requests', 'GET');
}

/** Take a restored computer back into the identity, or turn it away. */
export function decideRejoinRequest(
  deviceKey: string,
  accept: boolean
): Promise<IdentityState & { requests: RejoinRequest[] }> {
  return identityRequest('/rejoin/requests', 'POST', { device_key: deviceKey, accept });
}

/** On a restored computer: take the device list another device offered, or not. */
export function answerRejoinOffer(accept: boolean): Promise<IdentityState> {
  return identityRequest('/rejoin/offer', 'POST', { accept });
}

export function leaveIdentity(
  forgetKeys = false
): Promise<IdentityState & { forgot_keys?: number }> {
  return identityRequest('/leave', 'POST', { forget_keys: forgetKeys });
}

export interface SecurityKeyInfo {
  serial: number | null;
  version: string;
  /** Whether it can hold an Ed25519 key (YubiKey 5, firmware 5.2.3 or later). */
  supported: boolean;
  holds: 'this' | 'other' | 'empty';
  fingerprint: string | null;
  /** The display name kept on the key, filled in when restoring. */
  name?: string | null;
}

export class SecurityKeyError extends Error {
  constructor(
    message: string,
    readonly code: string | null,
    readonly attempts: number | null
  ) {
    super(message);
  }
}

async function securityKeyRequest<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(`${getApiBase()}/identity/security-key${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', 'x-suzent-identity': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new SecurityKeyError(
      data.error || `Security key request failed (${res.status})`,
      data.code ?? null,
      data.attempts ?? null
    );
  }
  return data as T;
}

export function fetchSecurityKeys(): Promise<{ available: boolean; keys: SecurityKeyInfo[] }> {
  return securityKeyRequest('', 'GET');
}

export function writeSecurityKey(
  phrase: string,
  adminPin: string,
  overwrite: boolean,
  serial?: number | null
): Promise<{ serial: number | null; holds: 'this' }> {
  return securityKeyRequest('/write', 'POST', {
    phrase,
    admin_pin: adminPin,
    overwrite,
    serial: serial ?? null,
  });
}

export function restoreWithSecurityKey(
  name: string,
  deviceName: string | undefined,
  pin: string,
  serial?: number | null
): Promise<IdentityState> {
  return securityKeyRequest('/restore', 'POST', {
    name,
    device_name: deviceName || null,
    pin,
    serial: serial ?? null,
  });
}

export function dismissIdentityRemoved(): Promise<IdentityState> {
  return identityRequest('/removed/dismiss', 'POST');
}

export function cancelJoinIdentity(): Promise<JoinState> {
  return identityRequest('/link/join/cancel', 'POST');
}
