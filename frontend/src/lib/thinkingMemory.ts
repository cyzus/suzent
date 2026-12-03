import { normalizeThinkingEffort, type ThinkingEffort, type ThinkingSupport } from '../types/api';

const STORAGE_KEY = 'suzent_thinking_by_model_v1';
const MAX_ENTRIES = 200;

export function readThinkingMemoryMap(): Record<string, ThinkingEffort> {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    const result: Record<string, ThinkingEffort> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (typeof k === 'string' && k) {
        result[k] = normalizeThinkingEffort(v);
      }
    }
    return result;
  } catch {
    return {};
  }
}

export function readThinkingForModel(modelId?: string | null): ThinkingEffort | null {
  if (!modelId) return null;
  const map = readThinkingMemoryMap();
  return Object.prototype.hasOwnProperty.call(map, modelId) ? map[modelId] : null;
}

export function rememberThinkingForModel(
  modelId: string | null | undefined,
  value: ThinkingEffort
): void {
  if (!modelId || typeof window === 'undefined') return;
  try {
    const map = readThinkingMemoryMap();
    // Move to end for simple LRU eviction.
    delete map[modelId];
    if (value !== 'auto') {
      map[modelId] = value;
    }
    const keys = Object.keys(map);
    if (keys.length > MAX_ENTRIES) {
      for (const oldKey of keys.slice(0, keys.length - MAX_ENTRIES)) {
        delete map[oldKey];
      }
    }
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage quota or private-mode errors.
  }
}

/**
 * Clamp a thinking preference to the shape supported by a given model.
 * - `none`: always `auto` (backend drops thinking anyway; avoids misleading UI).
 * - `toggle`: keeps `auto` / `off`, collapses any manual intensity to `medium` ("on").
 * - `effort`: keeps full ramp.
 */
export function normalizeThinkingForSupport(
  effort: ThinkingEffort,
  support: ThinkingSupport = 'effort'
): ThinkingEffort {
  if (support === 'none') return 'auto';
  if (support === 'toggle') {
    if (effort === 'auto' || effort === 'off') return effort;
    return 'medium';
  }
  return effort;
}

/**
 * Resolve what thinking level should become active when switching to `nextModelId`.
 * Uses the per-model remembered value if present, otherwise resets to `auto` so
 * high-effort settings on a reasoning flagship do not bleed onto fast models.
 */
export function resolveThinkingOnModelSwitch(
  nextModelId: string | null | undefined,
  support: ThinkingSupport = 'effort'
): ThinkingEffort {
  const remembered = readThinkingForModel(nextModelId);
  return normalizeThinkingForSupport(remembered ?? 'auto', support);
}
