import { describe, expect, it } from 'vitest';
import {
  formatCanvasActionSummary,
  humanizeCanvasIdentifier,
  isCanvasActionMessage,
  parseCanvasAction,
  parseCanvasActionMessage,
} from './canvasAction';

describe('humanizeCanvasIdentifier', () => {
  it('converts snake_case, kebab-case, and camelCase identifiers into readable text', () => {
    expect(humanizeCanvasIdentifier('select_regent_status_option')).toBe(
      'Select regent status option'
    );
    expect(humanizeCanvasIdentifier('save-settings')).toBe('Save settings');
    expect(humanizeCanvasIdentifier('confirmBooking')).toBe('Confirm booking');
    expect(humanizeCanvasIdentifier('include_c1')).toBe('Include C1');
    expect(humanizeCanvasIdentifier('include_c2')).toBe('Include C2');
    expect(humanizeCanvasIdentifier('api_url')).toBe('API URL');
    expect(humanizeCanvasIdentifier('run_id')).toBe('Run ID');
    expect(humanizeCanvasIdentifier('HTMLPreview')).toBe('HTML preview');
  });

  it('preserves already human-formatted and CJK labels untouched', () => {
    expect(humanizeCanvasIdentifier('Book 19:00')).toBe('Book 19:00');
    expect(humanizeCanvasIdentifier('用哪个配色？')).toBe('用哪个配色？');
    expect(humanizeCanvasIdentifier('Which days?')).toBe('Which days?');
    expect(humanizeCanvasIdentifier('A')).toBe('A');
  });
});

describe('parseCanvasAction', () => {
  it('parses form/HTML payloads, strips surface_id, and humanizes identifiers', () => {
    const parsed = parseCanvasAction(
      '[canvas: select_regent_status_option] {"option":"A","include_c1":true,"include_c2":true,"surface_id":"regent-status-color-demo"}'
    );

    expect(parsed).toEqual({
      action: 'select_regent_status_option',
      title: 'Select regent status option',
      hasExplicitLabel: false,
      fields: [
        { rawKey: 'option', label: 'Option', value: { kind: 'text', text: 'A' } },
        { rawKey: 'include_c1', label: 'Include C1', value: { kind: 'boolean', value: true } },
        { rawKey: 'include_c2', label: 'Include C2', value: { kind: 'boolean', value: true } },
      ],
    });
  });

  it('prefers explicit quoted button labels and keeps visible context fields', () => {
    const parsed = parseCanvasAction(
      '[canvas: book] "Book 19:00" {"surface_id":"booking","time":"19:00","guests":2}'
    );

    expect(parsed).toEqual({
      action: 'book',
      title: 'Book 19:00',
      hasExplicitLabel: true,
      fields: [
        { rawKey: 'time', label: 'Time', value: { kind: 'text', text: '19:00' } },
        { rawKey: 'guests', label: 'Guests', value: { kind: 'text', text: '2' } },
      ],
    });
  });

  it('returns no fields when surface_id was the only payload key', () => {
    const parsed = parseCanvasAction('[canvas: later] "Later" {"surface_id":"booking"}');

    expect(parsed).toEqual({
      action: 'later',
      title: 'Later',
      hasExplicitLabel: true,
      fields: [],
    });
  });

  it('handles escaped and unescaped quotes inside button labels', () => {
    expect(parseCanvasAction('[canvas: confirm] "Say \\"Hi\\"" {"surface_id":"s1"}')?.title).toBe(
      'Say "Hi"'
    );
    const unescaped = parseCanvasAction('[canvas: confirm] "Pick "A"" {"surface_id":"s1","ok":1}');
    expect(unescaped?.title).toBe('Pick "A"');
    expect(unescaped?.fields).toEqual([
      { rawKey: 'ok', label: 'Ok', value: { kind: 'text', text: '1' } },
    ]);
  });

  it('handles mixed value types, nested objects, arrays, and omits empty/internal fields', () => {
    const parsed = parseCanvasAction(
      '[canvas: submit_filter] ' +
        JSON.stringify({
          状态: '进行中',
          tags: ['UI', 'Desktop'],
          range: { min: 1, max: 5, surface_id: 'nested-noise' },
          enabled: false,
          count: 0,
          emptyText: '   ',
          emptyList: [],
          nothing: null,
          surfaceId: 'camel-noise',
        })
    );

    expect(parsed).toEqual({
      action: 'submit_filter',
      title: 'Submit filter',
      hasExplicitLabel: false,
      fields: [
        { rawKey: '状态', label: '状态', value: { kind: 'text', text: '进行中' } },
        { rawKey: 'tags', label: 'Tags', value: { kind: 'list', items: ['UI', 'Desktop'] } },
        {
          rawKey: 'range',
          label: 'Range',
          value: { kind: 'text', text: 'Min: 1, Max: 5' },
        },
        { rawKey: 'enabled', label: 'Enabled', value: { kind: 'boolean', value: false } },
        { rawKey: 'count', label: 'Count', value: { kind: 'text', text: '0' } },
      ],
    });
  });

  it('promotes button_label from JSON when no quoted label prefix exists', () => {
    const parsed = parseCanvasAction(
      '[canvas: apply] {"button_label":"Apply theme","surface_id":"s1","theme":"warm"}'
    );

    expect(parsed).toEqual({
      action: 'apply',
      title: 'Apply theme',
      hasExplicitLabel: true,
      fields: [{ rawKey: 'theme', label: 'Theme', value: { kind: 'text', text: 'warm' } }],
    });
  });

  it('handles action-only, non-object JSON, and malformed JSON gracefully', () => {
    expect(parseCanvasAction('[canvas: refresh]')).toEqual({
      action: 'refresh',
      title: 'Refresh',
      hasExplicitLabel: false,
      fields: [],
    });

    expect(parseCanvasAction('[canvas: pick_ids] [1, 2, 3]')).toEqual({
      action: 'pick_ids',
      title: 'Pick ids',
      hasExplicitLabel: false,
      fields: [],
      fallbackText: '1, 2, 3',
    });

    expect(parseCanvasAction('[canvas: broken_action] {"option":"A", "unclosed')).toEqual({
      action: 'broken_action',
      title: 'Broken action',
      hasExplicitLabel: false,
      fields: [],
      fallbackText: '{"option":"A", "unclosed',
    });
  });

  it('returns null for ordinary messages or empty action headers', () => {
    expect(parseCanvasAction('Hello world')).toBeNull();
    expect(parseCanvasAction('')).toBeNull();
    expect(parseCanvasAction('[canvas: ]')).toBeNull();
    expect(parseCanvasAction('[other: foo]')).toBeNull();
  });
});

describe('parseCanvasActionMessage', () => {
  it('recognizes both live canvas_action rows and persisted user rows', () => {
    const payload =
      '[canvas: select_regent_status_option] {"option":"A","surface_id":"regent-status-color-demo"}';
    expect(parseCanvasActionMessage({ role: 'canvas_action', content: payload })?.title).toBe(
      'Select regent status option'
    );
    expect(parseCanvasActionMessage({ role: 'user', content: payload })?.title).toBe(
      'Select regent status option'
    );
    expect(isCanvasActionMessage({ role: 'user', content: payload })).toBe(true);
  });

  it('ignores user messages with attachments or plain text', () => {
    expect(
      parseCanvasActionMessage({
        role: 'user',
        content: '[canvas: book] "Book"',
        files: [{ id: 'f1', filename: 'a.txt', path: 'a.txt', size: 1, mime_type: 'text/plain' }],
      })
    ).toBeNull();
    expect(parseCanvasActionMessage({ role: 'user', content: 'Regular question' })).toBeNull();
    expect(parseCanvasActionMessage({ role: 'assistant', content: '[canvas: book]' })).toBeNull();
  });

  it('falls back safely when a canvas_action role carries unexpected text', () => {
    expect(
      parseCanvasActionMessage({ role: 'canvas_action', content: 'raw event' }, 'Canvas action')
    ).toEqual({
      action: '',
      title: 'Canvas action',
      hasExplicitLabel: false,
      fields: [],
      fallbackText: 'raw event',
    });
  });
});

describe('formatCanvasActionSummary', () => {
  it('produces a concise localized summary without internal noise fields', () => {
    const parsed = parseCanvasAction(
      '[canvas: select_regent_status_option] {"option":"A","include_c1":true,"include_c2":false,"surface_id":"regent-status-color-demo"}'
    )!;
    expect(formatCanvasActionSummary(parsed, { yes: '是', no: '否' })).toBe(
      'Select regent status option · Option: A, Include C1: 是, Include C2: 否'
    );
  });
});
