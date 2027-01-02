import { useState } from 'react';
import { useChatCoreStore } from './useChatStore';
import { useHeartbeatRunning } from './useHeartbeatRunning';
import { disableHeartbeat, enableHeartbeat, fetchHeartbeatStatus } from '../lib/api';

export function useHeartbeatToggle(targetChatId?: string) {
  const { currentChatId, config, setConfig } = useChatCoreStore();
  const chatId = targetChatId ?? currentChatId;
  const chatStatus = useHeartbeatRunning((s) => (chatId ? s.chatStatus[chatId] : undefined));
  const setChatStatus = useHeartbeatRunning((s) => s.setChatStatus);
  const [toggling, setToggling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const enabled =
    chatStatus !== undefined
      ? Boolean(chatStatus.enabled)
      : Boolean(chatId && currentChatId === chatId && config?.heartbeat_enabled);

  const toggle = async (): Promise<boolean> => {
    if (!chatId || toggling) return false;
    const next = !enabled;
    setToggling(true);
    setError(null);
    if (currentChatId === chatId) {
      setConfig((prev) => ({ ...prev, heartbeat_enabled: next }));
    }
    if (chatStatus) {
      setChatStatus(chatId, { ...chatStatus, enabled: next });
    }
    try {
      if (next) {
        await enableHeartbeat(chatId);
      } else {
        await disableHeartbeat(chatId);
      }
      const fresh = await fetchHeartbeatStatus(chatId).catch(() => null);
      if (fresh) setChatStatus(chatId, fresh);
      return true;
    } catch (err) {
      if (currentChatId === chatId) {
        setConfig((prev) => ({ ...prev, heartbeat_enabled: !next }));
      }
      if (chatStatus) {
        setChatStatus(chatId, { ...chatStatus, enabled: !next });
      }
      setError(err instanceof Error ? err.message : String(err));
      return false;
    } finally {
      setToggling(false);
    }
  };

  return { enabled, toggling, error, clearError: () => setError(null), toggle };
}
