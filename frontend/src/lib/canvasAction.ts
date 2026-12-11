import type { Message } from '../types/api';

const CANVAS_PREFIX = /^\[canvas:\s*([^\]]+)\]\s*([\s\S]*)$/;
const INTERNAL_KEYS = new Set(['surface_id', 'surfaceId', 'button_label']);
const UPPERCASE_ACRONYMS = new Set([
  'ai',
  'api',
  'ci',
  'css',
  'db',
  'html',
  'http',
  'https',
  'id',
  'ip',
  'json',
  'os',
  'pr',
  'ui',
  'uri',
  'url',
  'ux',
  'xml',
]);

export type CanvasActionValue =
  | { kind: 'text'; text: string }
  | { kind: 'boolean'; value: boolean }
  | { kind: 'list'; items: string[] };

export interface CanvasActionField {
  rawKey: string;
  label: string;
  value: CanvasActionValue;
}

export interface ParsedCanvasAction {
  action: string;
  title: string;
  hasExplicitLabel: boolean;
  fields: CanvasActionField[];
  fallbackText?: string;
}

function unescapeQuoted(raw: string): string {
  return raw.replace(/\\(["\\])/g, '$1');
}

function splitLeadingLabel(rest: string): { label: string | null; trailing: string } {
  const trimmed = rest.trim();
  if (!trimmed.startsWith('"')) {
    return { label: null, trailing: trimmed };
  }

  // Standard quoted label (supports escaped quotes) optionally followed by payload.
  const standard = trimmed.match(/^"((?:[^"\\]|\\.)*)"(?:\s+([\s\S]*))?$/);
  if (standard) {
    return {
      label: unescapeQuoted(standard[1]).trim() || null,
      trailing: (standard[2] ?? '').trim(),
    };
  }

  // Fallback for button labels containing unescaped quotes followed by a JSON object.
  const withJson = trimmed.match(/^"([\s\S]+)"\s+(\{[\s\S]*\})$/);
  if (withJson) {
    return {
      label: withJson[1].trim() || null,
      trailing: withJson[2].trim(),
    };
  }

  return { label: null, trailing: trimmed };
}

/**
 * Turn a code-style identifier (snake_case, kebab-case, camelCase) into a
 * readable label while leaving already human-formatted or non-ASCII text intact.
 */
export function humanizeCanvasIdentifier(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return '';

  // Keep labels that already look like prose, localized text, or structured punctuation.
  if (/[\s?:：/\\]/.test(trimmed) || /[^\x20-\x7E]/.test(trimmed)) {
    return trimmed;
  }

  const spaced = trimmed
    .replace(/[_-]+/g, ' ')
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
    .trim();

  if (!spaced) return trimmed;

  const tokens = spaced.split(/\s+/);
  return tokens
    .map((token, index) => {
      if (token.length >= 2 && token === token.toUpperCase() && /[A-Z]/.test(token)) {
        return token;
      }
      const lower = token.toLowerCase();
      if (UPPERCASE_ACRONYMS.has(lower) || /^[a-z]\d+$/.test(lower)) {
        return lower.toUpperCase();
      }
      if (index === 0) {
        return lower.charAt(0).toUpperCase() + lower.slice(1);
      }
      return lower;
    })
    .join(' ');
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function stripInternalKeys(obj: Record<string, unknown>): Record<string, unknown> {
  const cleaned: Record<string, unknown> = {};
  for (const [key, val] of Object.entries(obj)) {
    if (INTERNAL_KEYS.has(key)) continue;
    if (val === undefined || val === null) continue;
    if (typeof val === 'string' && !val.trim()) continue;
    if (Array.isArray(val) && val.length === 0) continue;
    if (isPlainObject(val)) {
      const nested = stripInternalKeys(val);
      if (Object.keys(nested).length === 0) continue;
      cleaned[key] = nested;
      continue;
    }
    cleaned[key] = val;
  }
  return cleaned;
}

function formatNestedValue(value: unknown, depth = 0): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '';
  if (typeof value === 'boolean') return String(value);

  if (Array.isArray(value)) {
    const items = value.map((item) => formatNestedValue(item, depth + 1)).filter(Boolean);
    return items.join(', ');
  }

  if (isPlainObject(value)) {
    const cleaned = stripInternalKeys(value);
    const entries = Object.entries(cleaned);
    if (entries.length === 0) return '';
    if (depth < 1 && entries.length <= 4) {
      const allSimple = entries.every(
        ([, v]) =>
          typeof v === 'string' ||
          typeof v === 'number' ||
          typeof v === 'boolean' ||
          (Array.isArray(v) && v.every((item) => typeof item !== 'object' || item === null))
      );
      if (allSimple) {
        return entries
          .map(([k, v]) => `${humanizeCanvasIdentifier(k)}: ${formatNestedValue(v, depth + 1)}`)
          .join(', ');
      }
    }
    return JSON.stringify(cleaned);
  }

  return String(value);
}

function toFieldValue(value: unknown): CanvasActionValue | null {
  if (value === null || value === undefined) return null;
  if (typeof value === 'boolean') {
    return { kind: 'boolean', value };
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? { kind: 'text', text: String(value) } : null;
  }
  if (typeof value === 'string') {
    const trimmed = value.trim();
    return trimmed ? { kind: 'text', text: trimmed } : null;
  }
  if (Array.isArray(value)) {
    const items = value.map((item) => formatNestedValue(item, 1)).filter(Boolean);
    return items.length > 0 ? { kind: 'list', items } : null;
  }
  if (isPlainObject(value)) {
    const formatted = formatNestedValue(value, 0);
    return formatted ? { kind: 'text', text: formatted } : null;
  }
  return null;
}

/**
 * Parse a `[canvas: <action>] ...` message into structured display fields.
 * Returns `null` when the text is not a canvas action message.
 */
export function parseCanvasAction(content: string | null | undefined): ParsedCanvasAction | null {
  const raw = (content ?? '').trim();
  if (!raw) return null;

  const match = raw.match(CANVAS_PREFIX);
  if (!match) return null;

  const action = match[1].trim();
  if (!action) return null;

  const { label: quotedLabel, trailing } = splitLeadingLabel(match[2] ?? '');
  let explicitLabel = quotedLabel;
  const fields: CanvasActionField[] = [];
  let fallbackText: string | undefined;

  if (trailing) {
    let parsedJson: unknown;
    let isJson = false;
    try {
      parsedJson = JSON.parse(trailing);
      isJson = true;
    } catch {
      isJson = false;
    }

    if (isJson) {
      if (isPlainObject(parsedJson)) {
        if (!explicitLabel && typeof parsedJson.button_label === 'string') {
          const promoted = parsedJson.button_label.trim();
          if (promoted) explicitLabel = promoted;
        }
        for (const [key, rawVal] of Object.entries(parsedJson)) {
          if (INTERNAL_KEYS.has(key)) continue;
          const value = toFieldValue(rawVal);
          if (!value) continue;
          fields.push({
            rawKey: key,
            label: humanizeCanvasIdentifier(key) || key,
            value,
          });
        }
      } else {
        const formatted = formatNestedValue(parsedJson, 0);
        if (formatted) fallbackText = formatted;
      }
    } else {
      fallbackText = trailing;
    }
  }

  const title = explicitLabel || humanizeCanvasIdentifier(action) || action;
  return {
    action,
    title,
    hasExplicitLabel: Boolean(explicitLabel),
    fields,
    ...(fallbackText ? { fallbackText } : {}),
  };
}

/**
 * Resolve a chat message as a canvas action when it was emitted locally as
 * `canvas_action` or persisted back from the server as a plain `user` row.
 */
export function parseCanvasActionMessage(
  message: Pick<Message, 'role' | 'content' | 'files' | 'images'>,
  fallbackTitle = ''
): ParsedCanvasAction | null {
  if (message.role === 'canvas_action') {
    const parsed = parseCanvasAction(message.content);
    if (parsed) return parsed;
    const raw = (message.content ?? '').trim();
    return {
      action: '',
      title: fallbackTitle || raw,
      hasExplicitLabel: false,
      fields: [],
      ...(raw && fallbackTitle && raw !== fallbackTitle ? { fallbackText: raw } : {}),
    };
  }

  if (
    message.role === 'user' &&
    !message.files?.length &&
    !message.images?.length &&
    typeof message.content === 'string'
  ) {
    return parseCanvasAction(message.content);
  }

  return null;
}

export function isCanvasActionMessage(
  message: Pick<Message, 'role' | 'content' | 'files' | 'images'>
): boolean {
  return parseCanvasActionMessage(message) !== null;
}

export function formatCanvasFieldValue(
  value: CanvasActionValue,
  labels: { yes: string; no: string } = { yes: 'Yes', no: 'No' }
): string {
  switch (value.kind) {
    case 'boolean':
      return value.value ? labels.yes : labels.no;
    case 'list':
      return value.items.join(', ');
    case 'text':
      return value.text;
  }
}

/** Single-line human-readable summary for aria labels and minimap previews. */
export function formatCanvasActionSummary(
  parsed: ParsedCanvasAction,
  labels: { yes: string; no: string } = { yes: 'Yes', no: 'No' }
): string {
  const parts: string[] = [];
  if (parsed.title) parts.push(parsed.title);

  if (parsed.fields.length > 0) {
    const fieldSummary = parsed.fields
      .map((field) => `${field.label}: ${formatCanvasFieldValue(field.value, labels)}`)
      .join(', ');
    if (fieldSummary) parts.push(fieldSummary);
  } else if (parsed.fallbackText) {
    parts.push(parsed.fallbackText);
  }

  return parts.join(' · ');
}
