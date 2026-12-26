/**
 * Tolerant, streaming-aware parser for inline ```a2ui fenced blocks in Markdown.
 *
 * Allows an assistant reply to stream structured A2UI components directly inside
 * normal prose with zero tool-call round-trips. While tokens are still arriving,
 * `parseInlineA2UI` auto-closes partial JSON structures and keeps every valid
 * child node that has already arrived so cards, metrics, tables, charts, and
 * timelines assemble progressively on screen.
 */

import type {
  A2UIBadge,
  A2UIButton,
  A2UICallout,
  A2UIChart,
  A2UIChartSeries,
  A2UIComponent,
  A2UIFormField,
  A2UIImage,
  A2UIMetric,
  A2UISurface,
  A2UIText,
  A2UITimelineItem,
} from '../types/a2ui';

const KNOWN_TYPES = new Set([
  'text',
  'badge',
  'button',
  'table',
  'form',
  'list',
  'progress',
  'divider',
  'metric',
  'chart',
  'callout',
  'timeline',
  'kv',
  'image',
  'html',
  'card',
  'columns',
  'stack',
  'tabs',
  'collapsible',
]);

export interface ParsedInlineA2UI {
  surface: A2UISurface;
  /** True when the JSON was repaired mid-stream rather than cleanly closed. */
  partial: boolean;
  /** True when an `html` subtree is still incomplete and should show a placeholder. */
  pendingHtml: boolean;
}

function isPlainObject(v: unknown): v is Record<string, unknown> {
  return Boolean(v) && typeof v === 'object' && !Array.isArray(v);
}

/**
 * Attempt to turn a truncated JSON prefix into valid JSON by closing open
 * strings/containers and trimming trailing incomplete key-value fragments.
 */
export function repairPartialJson(raw: string): unknown | null {
  const input = raw.trim();
  if (!input.startsWith('{')) return null;

  try {
    return JSON.parse(input);
  } catch {
    // Continue to progressive repair below.
  }

  // Try repairing from the full string first, then back off to the last
  // structural delimiter if the tail ends mid-key, mid-colon, or mid-escape.
  const candidates: string[] = [input];
  const lastDelim = Math.max(
    input.lastIndexOf(','),
    input.lastIndexOf('{'),
    input.lastIndexOf('[')
  );
  if (lastDelim > 0 && lastDelim < input.length - 1) {
    candidates.push(input.slice(0, lastDelim));
  }

  for (const candidate of candidates) {
    const repaired = closeOpenJson(candidate);
    if (!repaired) continue;
    try {
      return JSON.parse(repaired);
    } catch {
      // Try trimming trailing incomplete property / comma and closing again.
      const trimmed = candidate.replace(/,\s*("[^"]*"\s*:\s*[^,}\]]*)?$/, '').replace(/,\s*$/, '');
      if (trimmed && trimmed !== candidate) {
        const second = closeOpenJson(trimmed);
        if (second) {
          try {
            return JSON.parse(second);
          } catch {
            // Move to next candidate.
          }
        }
      }
    }
  }
  return null;
}

function closeOpenJson(src: string): string | null {
  const stack: Array<'{' | '['> = [];
  let inString = false;
  let escaped = false;

  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inString = false;
      }
      continue;
    }
    if (ch === '"') {
      inString = true;
    } else if (ch === '{' || ch === '[') {
      stack.push(ch);
    } else if (ch === '}') {
      if (stack.length === 0 || stack[stack.length - 1] !== '{') return null;
      stack.pop();
    } else if (ch === ']') {
      if (stack.length === 0 || stack[stack.length - 1] !== '[') return null;
      stack.pop();
    }
  }

  let out = src;
  if (inString) {
    if (escaped) out = out.slice(0, -1);
    out += '"';
  }

  // Strip dangling colon (`"key":`) or trailing comma before closing containers.
  out = out.replace(/,\s*$/, '');
  out = out.replace(/:\s*$/, ': null');
  // Strip an orphan object key right before closing `}` (e.g. `{"type":"text","content"`).
  if (stack[stack.length - 1] === '{') {
    out = out.replace(/,\s*"[^"]*"\s*$/, '');
  }

  for (let i = stack.length - 1; i >= 0; i--) {
    out += stack[i] === '{' ? '}' : ']';
  }
  return out;
}

function sanitizeChildren(raw: unknown, streaming: boolean): A2UIComponent[] {
  if (!Array.isArray(raw)) return [];
  const result: A2UIComponent[] = [];
  for (const item of raw) {
    const clean = sanitizeComponent(item, streaming);
    if (clean) result.push(clean);
  }
  return result;
}

/**
 * Lossy validation of one A2UI component node so partially streamed trees render
 * every already-valid sibling without crashing on half-typed trailing leaves.
 */
export function sanitizeComponent(raw: unknown, streaming = false): A2UIComponent | null {
  if (!isPlainObject(raw)) return null;
  const type = typeof raw.type === 'string' ? raw.type : '';
  if (!KNOWN_TYPES.has(type)) return null;

  switch (type) {
    case 'text': {
      const content =
        typeof raw.content === 'string'
          ? raw.content
          : typeof raw.text === 'string'
            ? raw.text
            : null;
      if (content === null) return null;
      return {
        type: 'text',
        content,
        variant: typeof raw.variant === 'string' ? (raw.variant as A2UIText['variant']) : undefined,
        markdown: typeof raw.markdown === 'boolean' ? raw.markdown : undefined,
      };
    }
    case 'badge':
      if (typeof raw.label !== 'string' || !raw.label) return null;
      return {
        type: 'badge',
        label: raw.label,
        color: typeof raw.color === 'string' ? (raw.color as A2UIBadge['color']) : undefined,
      };
    case 'button':
      if (typeof raw.label !== 'string' || typeof raw.action !== 'string') return null;
      return {
        type: 'button',
        label: raw.label,
        action: raw.action,
        context: isPlainObject(raw.context) ? raw.context : undefined,
        variant:
          typeof raw.variant === 'string' ? (raw.variant as A2UIButton['variant']) : undefined,
        disabled: typeof raw.disabled === 'boolean' ? raw.disabled : undefined,
      };
    case 'table': {
      if (!Array.isArray(raw.columns)) return null;
      const columns = raw.columns
        .filter(
          (c): c is Record<string, unknown> =>
            isPlainObject(c) && typeof c.key === 'string' && typeof c.label === 'string'
        )
        .map((c) => ({
          key: c.key as string,
          label: c.label as string,
          width: typeof c.width === 'string' ? c.width : undefined,
        }));
      if (columns.length === 0) return null;
      const rows = Array.isArray(raw.rows) ? raw.rows.filter(isPlainObject) : [];
      return {
        type: 'table',
        columns,
        rows,
        sortable: typeof raw.sortable === 'boolean' ? raw.sortable : undefined,
        searchable: typeof raw.searchable === 'boolean' ? raw.searchable : undefined,
      };
    }
    case 'form': {
      if (!Array.isArray(raw.fields) || typeof raw.action !== 'string') return null;
      const fields = raw.fields.filter(
        (f): f is A2UIFormField =>
          isPlainObject(f) && typeof f.name === 'string' && typeof f.label === 'string'
      );
      if (fields.length === 0) return null;
      return {
        type: 'form',
        fields,
        action: raw.action,
        submit_label: typeof raw.submit_label === 'string' ? raw.submit_label : undefined,
        paged: typeof raw.paged === 'boolean' ? raw.paged : undefined,
      };
    }
    case 'list': {
      if (!Array.isArray(raw.items)) return null;
      const items = raw.items.filter((i): i is string => typeof i === 'string');
      return {
        type: 'list',
        items,
        ordered: typeof raw.ordered === 'boolean' ? raw.ordered : undefined,
      };
    }
    case 'progress':
      if (typeof raw.value !== 'number' || !Number.isFinite(raw.value)) return null;
      return {
        type: 'progress',
        value: raw.value,
        label: typeof raw.label === 'string' ? raw.label : undefined,
      };
    case 'divider':
      return { type: 'divider' };
    case 'metric': {
      if (typeof raw.label !== 'string') return null;
      const value =
        typeof raw.value === 'string'
          ? raw.value
          : typeof raw.value === 'number' && Number.isFinite(raw.value)
            ? String(raw.value)
            : null;
      if (value === null) return null;
      return {
        type: 'metric',
        label: raw.label,
        value,
        delta: typeof raw.delta === 'string' ? raw.delta : undefined,
        trend: typeof raw.trend === 'string' ? (raw.trend as A2UIMetric['trend']) : undefined,
        caption: typeof raw.caption === 'string' ? raw.caption : undefined,
        sparkline: Array.isArray(raw.sparkline)
          ? raw.sparkline.filter((n): n is number => typeof n === 'number' && Number.isFinite(n))
          : undefined,
      };
    }
    case 'chart': {
      if (!Array.isArray(raw.labels) || !Array.isArray(raw.series)) return null;
      const labels = raw.labels.filter((l): l is string => typeof l === 'string');
      const series = raw.series
        .filter(
          (s): s is Record<string, unknown> =>
            isPlainObject(s) && typeof s.name === 'string' && Array.isArray(s.values)
        )
        .map((s) => ({
          name: s.name as string,
          values: (s.values as unknown[]).filter(
            (n): n is number => typeof n === 'number' && Number.isFinite(n)
          ),
          color: typeof s.color === 'string' ? (s.color as A2UIChartSeries['color']) : undefined,
        }));
      if (labels.length === 0 || series.length === 0) return null;
      return {
        type: 'chart',
        chart_type:
          typeof raw.chart_type === 'string'
            ? (raw.chart_type as A2UIChart['chart_type'])
            : undefined,
        title: typeof raw.title === 'string' ? raw.title : undefined,
        labels,
        series,
        unit: typeof raw.unit === 'string' ? raw.unit : undefined,
        height: typeof raw.height === 'number' ? raw.height : undefined,
      };
    }
    case 'callout':
      if (typeof raw.content !== 'string') return null;
      return {
        type: 'callout',
        title: typeof raw.title === 'string' ? raw.title : undefined,
        content: raw.content,
        tone: typeof raw.tone === 'string' ? (raw.tone as A2UICallout['tone']) : undefined,
        markdown: typeof raw.markdown === 'boolean' ? raw.markdown : undefined,
      };
    case 'timeline': {
      if (!Array.isArray(raw.events)) return null;
      const events = raw.events
        .filter(
          (e): e is Record<string, unknown> => isPlainObject(e) && typeof e.title === 'string'
        )
        .map((e) => ({
          title: e.title as string,
          time: typeof e.time === 'string' ? e.time : undefined,
          description: typeof e.description === 'string' ? e.description : undefined,
          status:
            typeof e.status === 'string' ? (e.status as A2UITimelineItem['status']) : undefined,
        }));
      if (events.length === 0) return null;
      return { type: 'timeline', events };
    }
    case 'kv': {
      if (!Array.isArray(raw.entries)) return null;
      const entries = raw.entries
        .filter(
          (e): e is Record<string, unknown> =>
            isPlainObject(e) && typeof e.label === 'string' && typeof e.value === 'string'
        )
        .map((e) => ({
          label: e.label as string,
          value: e.value as string,
          hint: typeof e.hint === 'string' ? e.hint : undefined,
          copyable: typeof e.copyable === 'boolean' ? e.copyable : undefined,
        }));
      if (entries.length === 0) return null;
      return {
        type: 'kv',
        entries,
        layout: raw.layout === 'list' ? 'list' : 'grid',
      };
    }
    case 'image':
      if (typeof raw.src !== 'string' || !raw.src.trim()) return null;
      return {
        type: 'image',
        src: raw.src,
        alt: typeof raw.alt === 'string' ? raw.alt : undefined,
        caption: typeof raw.caption === 'string' ? raw.caption : undefined,
        subtitle: typeof raw.subtitle === 'string' ? raw.subtitle : undefined,
        aspect: typeof raw.aspect === 'string' ? (raw.aspect as A2UIImage['aspect']) : undefined,
      };
    case 'html':
      if (typeof raw.html !== 'string') return null;
      return {
        type: 'html',
        html: raw.html,
        height: typeof raw.height === 'number' ? raw.height : undefined,
      };
    case 'card':
      return {
        type: 'card',
        title: typeof raw.title === 'string' ? raw.title : undefined,
        children: sanitizeChildren(raw.children, streaming),
      };
    case 'columns': {
      const children = sanitizeChildren(raw.children, streaming);
      if (children.length === 0) return null;
      const ratios = Array.isArray(raw.ratios)
        ? raw.ratios.filter((r): r is number => typeof r === 'number' && Number.isFinite(r))
        : undefined;
      // Hold the place of columns still to come, so the first ones don't start wide and shrink.
      while (streaming && children.length < (ratios?.length ?? 0)) {
        children.push({ type: 'stack', children: [] });
      }
      return { type: 'columns', children, ratios };
    }
    case 'stack': {
      const children = sanitizeChildren(raw.children, streaming);
      if (children.length === 0) return null;
      return {
        type: 'stack',
        children,
        gap: raw.gap === 'sm' || raw.gap === 'lg' ? raw.gap : 'md',
      };
    }
    case 'tabs': {
      if (!Array.isArray(raw.tabs)) return null;
      const tabs = raw.tabs
        .filter(
          (t): t is Record<string, unknown> => isPlainObject(t) && typeof t.label === 'string'
        )
        .map((t) => ({
          id: typeof t.id === 'string' ? t.id : undefined,
          label: t.label as string,
          children: sanitizeChildren(t.children, streaming),
        }));
      if (tabs.length === 0) return null;
      return {
        type: 'tabs',
        tabs,
        default_tab: typeof raw.default_tab === 'string' ? raw.default_tab : undefined,
      };
    }
    case 'collapsible':
      if (typeof raw.title !== 'string') return null;
      return {
        type: 'collapsible',
        title: raw.title,
        summary: typeof raw.summary === 'string' ? raw.summary : undefined,
        default_open: typeof raw.default_open === 'boolean' ? raw.default_open : undefined,
        children: sanitizeChildren(raw.children, streaming),
      };
    default:
      return null;
  }
}

function containsHtml(component: A2UIComponent): boolean {
  switch (component.type) {
    case 'html':
      return true;
    case 'card':
    case 'columns':
    case 'stack':
    case 'collapsible':
      return component.children.some(containsHtml);
    case 'tabs':
      return component.tabs.some((tab) => tab.children.some(containsHtml));
    default:
      return false;
  }
}

function stableSlug(raw: string): string {
  let hash = 2166136261;
  for (let i = 0; i < Math.min(raw.length, 256); i++) {
    hash ^= raw.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `inline-ui-${(hash >>> 0).toString(36)}`;
}

/**
 * Parse an inline ```a2ui block.
 * Accepts either a full surface envelope `{id?, title?, component}` or a bare
 * component object `{type: "..."}`.
 */
export function parseInlineA2UI(raw: string, isStreaming: boolean): ParsedInlineA2UI | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  let parsed: unknown = null;
  let partial = false;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    if (!isStreaming) return null;
    // Half an address would load the wrong picture, so an image waits for its whole `src`.
    parsed = repairPartialJson(trimmed.replace(/"src"\s*:\s*"[^"]*$/, '"src":""'));
    partial = true;
  }

  if (!isPlainObject(parsed)) return null;

  let rawComponent: unknown = parsed;
  let id: string | undefined;
  let title: string | undefined;

  if (isPlainObject(parsed.component)) {
    rawComponent = parsed.component;
    id =
      typeof parsed.id === 'string'
        ? parsed.id
        : typeof parsed.surface_id === 'string'
          ? parsed.surface_id
          : undefined;
    title = typeof parsed.title === 'string' ? parsed.title : undefined;
  }

  const component = sanitizeComponent(rawComponent, partial);
  if (!component) return null;

  const surfaceId = id?.trim() || stableSlug(trimmed);
  const surface: A2UISurface = {
    id: surfaceId,
    title: title?.trim() || undefined,
    component,
    target: 'inline',
  };

  return {
    surface,
    partial,
    pendingHtml: partial && containsHtml(component),
  };
}
