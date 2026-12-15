import { describe, expect, it } from 'vitest';
import type { ChatOutlineEntry, Message } from '../../types/api';
import {
  buildMarkers,
  buildOutlineMarkers,
  plainTitle,
  previewMarkdown,
  type MinimapLabels,
} from './chatMinimapMarkers';

const labels: MinimapLabels = {
  user: 'You',
  assistant: 'Suzent',
  notice: 'Notice',
  activity: 'Activity',
  yes: 'Yes',
  no: 'No',
  files: (count) => `${count} files`,
  images: (count) => `${count} images`,
  triggerKind: (kind) => `kind:${kind}`,
  triggerGoal: 'Goal mode',
  triggerRestart: 'Resumed after restart',
  triggerOther: 'Background event',
};

describe('previewMarkdown', () => {
  it('keeps markdown and drops hidden blocks', () => {
    const text = previewMarkdown(
      '**Done.**\n\n<details><summary>x</summary>tool</details>\n- one\n- two<system-reminder>secret</system-reminder>'
    );
    expect(text).toContain('**Done.**');
    expect(text).toContain('- one');
    expect(text).not.toContain('tool');
    expect(text).not.toContain('secret');
  });

  it('shows a code block as its first line, inline', () => {
    const text = previewMarkdown('Fix:\n\n```ts\nstopFollowing();\nscroll();\n```\n\nDone.');
    expect(text).toContain('`stopFollowing();` …');
    expect(text).not.toContain('```');
  });
});

describe('plainTitle', () => {
  it('reads the first prose line without markdown', () => {
    expect(plainTitle('# Plan\n\n**Ship** the `minimap` today. Then rest.', 'You')).toBe(
      'Ship the minimap today.'
    );
  });
});

describe('buildMarkers', () => {
  it('labels background wake-ups by what started them and previews the reply', () => {
    const messages: Message[] = [
      { role: 'user', content: 'Hello there' },
      { role: 'assistant', content: 'Hi!' },
      {
        role: 'system_triggered',
        content: '**Scheduled Task: Daily digest**\nCollect the news.',
      },
      { role: 'assistant', content: '## Digest\n\n- item one' },
      {
        role: 'system_triggered',
        content: '[Agent message from Research (chat-42)]\nResults are in.',
      },
    ];

    const markers = buildMarkers(messages, labels);

    expect(markers.map((m) => [m.title, m.kind])).toEqual([
      ['Hello there', undefined],
      ['Daily digest', 'kind:scheduled'],
      ['Research', 'kind:agent'],
    ]);
    expect(markers[1].snippet).toContain('## Digest');
    expect(markers[2].snippet).toBe('Results are in.');
  });

  it('folds repeated quiet triggers into one tick and skips silent replies', () => {
    const tick = {
      role: 'system_triggered',
      content: '**Scheduled Task: Heartbeat**\nCheck in.',
    } as Message;
    const quiet = { role: 'assistant', content: 'HEARTBEAT_OK' } as Message;
    const markers = buildMarkers(
      [{ role: 'user', content: 'Start' }, tick, quiet, tick, quiet, tick, quiet],
      labels
    );

    expect(markers.map((m) => m.title)).toEqual(['Start', 'Heartbeat']);
  });

  it('shows a request Regent passed on as the user turn it is', () => {
    const markers = buildMarkers(
      [
        {
          role: 'system_triggered',
          content:
            "[Agent message from Regent (focal-suzent)]\n[The user's own words to Regent]\nFix the minimap\n[Regent's note]\nSee thread.",
        },
        { role: 'assistant', content: 'On it.' },
      ],
      labels
    );

    expect(markers).toHaveLength(1);
    expect(markers[0]).toMatchObject({ tone: 'user', title: 'Fix the minimap', snippet: 'On it.' });
    expect(markers[0].kind).toBeUndefined();
  });
});

describe('buildOutlineMarkers', () => {
  it('reads trigger entries the way loaded ticks do and folds quiet repeats', () => {
    const outline: ChatOutlineEntry[] = [
      { index: 1, role: 'user', text: 'First', reply: 'Answer' },
      {
        index: 3,
        role: 'trigger',
        text: '**Scheduled Task: Heartbeat**\nPing',
        reply: 'HEARTBEAT_OK',
      },
      {
        index: 5,
        role: 'trigger',
        text: '**Scheduled Task: Heartbeat**\nPing',
        reply: 'HEARTBEAT_OK',
      },
      { index: 7, role: 'trigger', text: '[Goal mode]\nKeep going', reply: 'Progress made' },
    ];

    const markers = buildOutlineMarkers(outline, labels);

    expect(markers.map((m) => [m.rawIndex, m.title, m.kind])).toEqual([
      [1, 'First', undefined],
      [5, 'Heartbeat', 'kind:scheduled'],
      [7, 'Keep going', 'kind:goal'],
    ]);
    expect(markers[1].snippet).toBe('Ping');
    expect(markers[2].snippet).toBe('Progress made');
  });

  it('keeps every request Regent relayed, even back to back without replies', () => {
    const relay = (words: string) =>
      `[Agent message from Regent (focal-suzent)]\n[The user's own words to Regent]\n${words}`;
    const markers = buildOutlineMarkers(
      [
        { index: 1, role: 'trigger', text: relay('First request') },
        { index: 2, role: 'trigger', text: relay('Second request') },
      ],
      labels
    );

    expect(markers.map((m) => m.title)).toEqual(['First request', 'Second request']);
  });
});
