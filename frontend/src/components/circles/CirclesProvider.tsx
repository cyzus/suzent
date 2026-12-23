import React from 'react';

import {
  CirclesError,
  createCircle,
  fetchCircleChat,
  fetchCircleInfo,
  fetchCircles,
  fetchCirclesStatus,
  joinCircle,
  openCircleStream,
  postCircleMessage,
  startCircles,
  fetchCircleActivity,
  type CircleActivity,
  type CircleMessage,
  type CircleSummary,
  type CirclesStatus,
} from '../../lib/circlesApi';
import { setPluginInstalled } from '../../lib/api';
import {
  countUnread,
  inMainChannel,
  mergeCircleActivity,
  mergeCircleMessages,
  visibleActivity,
} from '../../lib/circlesChat';

const LAST_READ_KEY = 'suzent.circles.lastRead';
const SELECTED_KEY = 'suzent.circles.selected';
const STATUS_POLL_MS = 30_000;
const OTHER_CIRCLES_POLL_MS = 15_000;

/** `off`: the Circles plugin is turned off; `missing`: no enox here; `stopped`: daemon not running. */
export type CirclesPhase = 'loading' | 'off' | 'missing' | 'stopped' | 'ready';

interface CirclesContextValue {
  phase: CirclesPhase;
  error: string | null;
  circles: CircleSummary[];
  selectedId: string | null;
  messages: CircleMessage[];
  selfName: string | null;
  /** What is happening in the open circle now: agents at work, people typing. */
  activity: CircleActivity[];
  /** Circles where an agent is at work, by circle id. */
  working: Record<string, boolean>;
  /** This person's name in each Circle, by circle id. */
  selfNames: Record<string, string>;
  unread: Record<string, number>;
  unreadTotal: number;
  lastMessage: Record<string, CircleMessage | undefined>;
  /** True while the create-or-join screen is shown over a working Circles setup. */
  setupOpen: boolean;
  setSetupOpen: (open: boolean) => void;
  /** CirclesView sets this while it is on screen, so its messages count as read. */
  setActive: (active: boolean) => void;
  select: (id: string) => void;
  send: (text: string) => Promise<void>;
  turnOn: () => Promise<void>;
  create: (name: string) => Promise<void>;
  join: (invite: string) => Promise<void>;
  refresh: () => Promise<void>;
}

const CirclesContext = React.createContext<CirclesContextValue | null>(null);

function loadLastRead(): Record<string, number> {
  if (typeof localStorage === 'undefined') return {};
  try {
    const data = JSON.parse(localStorage.getItem(LAST_READ_KEY) || '{}');
    return data && typeof data === 'object' ? data : {};
  } catch {
    return {};
  }
}

export function CirclesProvider({ children }: { children: React.ReactNode }): React.ReactElement {
  const [status, setStatus] = React.useState<CirclesStatus | null>(null);
  const [phase, setPhase] = React.useState<CirclesPhase>('loading');
  const [error, setError] = React.useState<string | null>(null);
  const [circles, setCircles] = React.useState<CircleSummary[]>([]);
  const [selectedId, setSelectedId] = React.useState<string | null>(() =>
    typeof localStorage === 'undefined' ? null : localStorage.getItem(SELECTED_KEY)
  );
  const [transcripts, setTranscripts] = React.useState<Record<string, CircleMessage[]>>({});
  const [activities, setActivities] = React.useState<Record<string, CircleActivity[]>>({});
  const [now, setNow] = React.useState(() => Math.floor(Date.now() / 1000));
  const [selves, setSelves] = React.useState<Record<string, string>>({});
  const [lastRead, setLastRead] = React.useState<Record<string, number>>(loadLastRead);
  const [setupOpen, setSetupOpen] = React.useState(false);
  const [active, setActive] = React.useState(false);

  const readStatus = React.useCallback(async () => {
    try {
      const next = await fetchCirclesStatus();
      setStatus(next);
      setPhase(next.running ? 'ready' : next.installed ? 'stopped' : 'missing');
    } catch (err) {
      setStatus(null);
      setPhase(err instanceof CirclesError && err.status === 404 ? 'off' : 'loading');
    }
  }, []);

  React.useEffect(() => {
    void readStatus();
  }, [readStatus, active]);

  // With Circles off, check again only while its page is open.
  const watching = active || phase === 'ready';
  React.useEffect(() => {
    if (!watching) return;
    const timer = window.setInterval(() => void readStatus(), STATUS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [readStatus, watching]);

  const loadCircles = React.useCallback(async () => {
    const list = (await fetchCircles()).filter((c) => !c.disabled);
    setCircles(list);
    setSelectedId((current) =>
      current && list.some((c) => c.circle_id === current) ? current : (list[0]?.circle_id ?? null)
    );
    await Promise.all(
      list.map(async (c) => {
        const [chat, info] = await Promise.allSettled([
          fetchCircleChat(c.circle_id),
          fetchCircleInfo(c.circle_id),
        ]);
        if (chat.status === 'fulfilled') {
          setTranscripts((prev) => ({
            ...prev,
            [c.circle_id]: mergeCircleMessages(
              prev[c.circle_id] ?? [],
              chat.value.filter(inMainChannel)
            ),
          }));
        }
        if (info.status === 'fulfilled') {
          setSelves((prev) => ({ ...prev, [c.circle_id]: info.value.agent_id }));
        }
      })
    );
  }, []);

  const refresh = React.useCallback(async () => {
    setError(null);
    try {
      await loadCircles();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [loadCircles]);

  React.useEffect(() => {
    if (phase === 'ready') void refresh();
  }, [phase, refresh]);

  const takeActivity = React.useCallback((id: string, list: CircleActivity[], replace = false) => {
    const at = Math.floor(Date.now() / 1000);
    setActivities((prev) => ({
      ...prev,
      [id]: mergeCircleActivity(replace ? [] : (prev[id] ?? []), list, at),
    }));
  }, []);

  const catchUp = React.useCallback(
    (id: string) => {
      void fetchCircleChat(id)
        .then((chat) =>
          setTranscripts((prev) => ({
            ...prev,
            [id]: mergeCircleMessages(prev[id] ?? [], chat.filter(inMainChannel)),
          }))
        )
        .catch(() => undefined);
      void fetchCircleActivity(id)
        .then((list) => takeActivity(id, list, true))
        .catch(() => undefined);
    },
    [takeActivity]
  );

  // One live stream, for the open circle: browsers allow only six connections
  // per host, and the app's own streams need them. Other circles are polled.
  React.useEffect(() => {
    if (phase !== 'ready' || !selectedId) return;
    const id = selectedId;
    const source = openCircleStream(id);
    source.onopen = () => catchUp(id);
    source.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data?.type === 'message_posted' && data.message && inMainChannel(data.message)) {
          setTranscripts((prev) => ({
            ...prev,
            [id]: mergeCircleMessages(prev[id] ?? [], [data.message]),
          }));
        } else if (data?.type === 'chat_activity_changed' && data.activity) {
          takeActivity(id, [data.activity]);
        }
      } catch {
        // A line that is not JSON is a keep-alive.
      }
    };
    return () => source.close();
  }, [phase, selectedId, catchUp, takeActivity]);

  const circleIds = circles.map((c) => c.circle_id).join(',');
  React.useEffect(() => {
    if (phase !== 'ready' || !circleIds) return;
    const others = circleIds.split(',').filter((id) => id !== selectedId);
    if (others.length === 0) return;
    others.forEach(catchUp);
    const timer = window.setInterval(() => others.forEach(catchUp), OTHER_CIRCLES_POLL_MS);
    return () => window.clearInterval(timer);
  }, [phase, circleIds, selectedId, catchUp]);

  const selfName = selectedId ? (selves[selectedId] ?? null) : null;
  const anyActivity = Object.values(activities).some((list) => list.length > 0);
  React.useEffect(() => {
    if (!anyActivity) return;
    const timer = window.setInterval(() => setNow(Math.floor(Date.now() / 1000)), 2000);
    return () => window.clearInterval(timer);
  }, [anyActivity]);

  const activity = React.useMemo(
    () => visibleActivity(selectedId ? (activities[selectedId] ?? []) : [], selfName, now),
    [activities, selectedId, selfName, now]
  );

  const working = React.useMemo(() => {
    const result: Record<string, boolean> = {};
    for (const [id, list] of Object.entries(activities)) {
      result[id] = list.some((a) => a.kind === 'working' && a.expires_at > now);
    }
    return result;
  }, [activities, now]);

  const messages = React.useMemo(
    () => (selectedId ? (transcripts[selectedId] ?? []) : []),
    [selectedId, transcripts]
  );

  const latestTs = messages.length ? messages[messages.length - 1].ts : 0;
  React.useEffect(() => {
    if (!active || !selectedId || !latestTs) return;
    setLastRead((prev) => {
      if ((prev[selectedId] ?? 0) >= latestTs) return prev;
      const next = { ...prev, [selectedId]: latestTs };
      localStorage.setItem(LAST_READ_KEY, JSON.stringify(next));
      return next;
    });
  }, [active, selectedId, latestTs]);

  const unread = React.useMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of circles) {
      const self = selves[c.circle_id];
      const since = lastRead[c.circle_id] ?? 0;
      counts[c.circle_id] = countUnread(transcripts[c.circle_id] ?? [], self, since);
    }
    return counts;
  }, [circles, selves, lastRead, transcripts]);

  const lastMessage = React.useMemo(() => {
    const result: Record<string, CircleMessage | undefined> = {};
    for (const c of circles) {
      const list = transcripts[c.circle_id];
      result[c.circle_id] = list?.[list.length - 1];
    }
    return result;
  }, [circles, transcripts]);

  const select = React.useCallback((id: string) => {
    setSelectedId(id);
    setSetupOpen(false);
    localStorage.setItem(SELECTED_KEY, id);
  }, []);

  const send = React.useCallback(
    async (text: string) => {
      if (!selectedId) return;
      await postCircleMessage(selectedId, text);
      const chat = await fetchCircleChat(selectedId);
      setTranscripts((prev) => ({
        ...prev,
        [selectedId]: mergeCircleMessages(prev[selectedId] ?? [], chat.filter(inMainChannel)),
      }));
    },
    [selectedId]
  );

  const turnOn = React.useCallback(async () => {
    setError(null);
    try {
      if (phase === 'off') await setPluginInstalled('circles', true);
      const next = await startCircles();
      setStatus(next);
      setPhase(next.running ? 'ready' : next.installed ? 'stopped' : 'missing');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      await readStatus();
    }
  }, [phase, readStatus]);

  const afterJoin = React.useCallback(
    async (circleId?: string) => {
      await loadCircles();
      setSetupOpen(false);
      if (circleId) select(circleId);
    },
    [loadCircles, select]
  );

  const create = React.useCallback(
    async (name: string) => {
      const result = await createCircle(name);
      await afterJoin(result.circle_id);
    },
    [afterJoin]
  );

  const join = React.useCallback(
    async (invite: string) => {
      const result = await joinCircle(invite);
      await afterJoin(result.circle_id);
    },
    [afterJoin]
  );

  const unreadTotal = Object.values(unread).reduce((sum, n) => sum + n, 0);

  const value = React.useMemo<CirclesContextValue>(
    () => ({
      phase: status === null && phase === 'loading' ? 'loading' : phase,
      error,
      circles,
      selectedId,
      messages,
      selfName,
      activity,
      working,
      selfNames: selves,
      unread,
      unreadTotal,
      lastMessage,
      setupOpen,
      setSetupOpen,
      setActive,
      select,
      send,
      turnOn,
      create,
      join,
      refresh,
    }),
    [
      status,
      phase,
      error,
      circles,
      selectedId,
      messages,
      selfName,
      activity,
      working,
      selves,
      unread,
      unreadTotal,
      lastMessage,
      setupOpen,
      select,
      send,
      turnOn,
      create,
      join,
      refresh,
    ]
  );

  return <CirclesContext.Provider value={value}>{children}</CirclesContext.Provider>;
}

export function useCircles(): CirclesContextValue {
  const value = React.useContext(CirclesContext);
  if (!value) throw new Error('useCircles must be used inside CirclesProvider');
  return value;
}

/** For the sidebar badge, which may render outside the provider in tests. */
export function useCirclesUnread(): number {
  return React.useContext(CirclesContext)?.unreadTotal ?? 0;
}
