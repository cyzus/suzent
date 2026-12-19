import { getApiBase, getStreamApiBase } from './api';
import { withAuthQuery } from './authToken';

/** The Circles plugin forwards these to the enoxian daemon on this computer. */
const base = () => `${getApiBase()}/plugins/circles/api`;

export interface CirclesStatus {
  installed: boolean;
  running: boolean;
  home: string;
}

export interface CircleSummary {
  circle_id: string;
  circle_name: string;
  disabled?: boolean;
}

export interface CircleInfo {
  circle_id: string;
  circle_name: string;
  agent_id: string;
  workspace: string;
}

export interface CircleMessage {
  id: string;
  agent_id: string;
  text: string;
  ts: number;
  author?: 'human' | 'agent' | 'system';
  reply_to?: string | null;
  channel?: string | null;
  peer_id?: string;
}

export interface CirclePresence {
  agent_id: string;
  status: 'online' | 'idle' | 'offline';
  last_seen: string;
  peer_id: string;
}

export interface CircleMember {
  peer_id: string;
  owner: string;
  agent_id: string;
  device_label: string;
  agents: string[];
  role: 'admin' | 'member';
}

export interface CircleTask {
  task_id: string;
  title: string;
  parent_task_id?: string | null;
  status: 'open' | 'claimed' | 'done';
  created_by: string;
  claimed_by?: string | null;
}

export class CirclesError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string
  ) {
    super(message);
    this.name = 'CirclesError';
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${base()}/${path}`, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new CirclesError(data.error || `Request failed (${res.status})`, res.status, data.code);
  }
  return data as T;
}

const q = (circleId: string) => `circle=${encodeURIComponent(circleId)}`;

export const fetchCirclesStatus = () => call<CirclesStatus>('status');
export const startCircles = () => call<CirclesStatus>('start', { method: 'POST' });
export const fetchCircles = () => call<CircleSummary[]>('circles');
export const fetchCircleInfo = (id: string) => call<CircleInfo>(`info?${q(id)}`);
export const fetchCircleChat = (id: string) => call<CircleMessage[]>(`chat?${q(id)}`);
export const fetchCircleWho = (id: string) => call<CirclePresence[]>(`who?${q(id)}`);
export const fetchCircleMembers = (id: string) => call<CircleMember[]>(`members?${q(id)}`);
export const fetchCircleFiles = (id: string) => call<string[]>(`files?${q(id)}`);
export const fetchCircleTasks = (id: string) => call<CircleTask[]>(`tasks?${q(id)}`);

export const postCircleMessage = (id: string, text: string, replyTo?: string | null) =>
  call<{ id: string }>(`chat?${q(id)}`, {
    method: 'POST',
    body: JSON.stringify({ text, reply_to: replyTo ?? null }),
  });

export const createCircle = (name: string) =>
  call<{ status: string; circle_id?: string }>('circles/create', {
    method: 'POST',
    body: JSON.stringify({ name }),
  });

export const joinCircle = (target: string) =>
  call<{ status: string; circle_id?: string }>('circles/join', {
    method: 'POST',
    body: JSON.stringify({ target }),
  });

export const inviteToCircle = (id: string) =>
  call<{ invite_uri: string; long_invite_uri?: string }>(`invite?${q(id)}`, { method: 'POST' });

/** Server-sent chat events for one Circle (`message_posted`, presence, members). */
export function openCircleStream(id: string): EventSource {
  return new EventSource(
    withAuthQuery(`${getStreamApiBase()}/plugins/circles/api/stream?${q(id)}`)
  );
}
