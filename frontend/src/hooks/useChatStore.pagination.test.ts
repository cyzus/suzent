import { describe, it, expect } from 'vitest';
import { mapServerMessages } from './useChatStore';

describe('mapServerMessages pagination offsets', () => {
  it('assigns absolute raw_message_end_index using baseOffset', () => {
    const window = [
      { role: 'user', content: 'hello' },
      {
        role: 'assistant',
        content: 'checking',
        tool_calls: [{ id: 'tc1', function: { name: 'read_file', arguments: '{}' } }],
      },
      { role: 'tool', tool_call_id: 'tc1', name: 'read_file', content: 'file body' },
      { role: 'assistant', content: 'done', _resumed_tool_call_ids: ['tc1'] },
      { role: 'user', content: 'thanks' },
    ];

    const mapped = mapServerMessages(window, 100);
    expect(mapped).toHaveLength(3);
    expect(mapped[0].role).toBe('user');
    expect(mapped[0].raw_message_end_index).toBe(101);
    // Tool call + tool result + resumed assistant merge into one bubble ending at 100 + 3 + 1 = 104
    expect(mapped[1].role).toBe('assistant');
    expect(mapped[1].raw_message_end_index).toBe(104);
    expect(mapped[1].content).toContain('checking');
    expect(mapped[1].content).toContain('done');
    expect(mapped[2].role).toBe('user');
    expect(mapped[2].raw_message_end_index).toBe(105);
  });

  it('produces identical raw_message_end_index whether sliced cleanly or mapped in full', () => {
    const full = [
      { role: 'user', content: 'u0' },
      { role: 'assistant', content: 'a0' },
      { role: 'user', content: 'u1' },
      { role: 'assistant', content: 'a1' },
      { role: 'user', content: 'u2' },
      { role: 'assistant', content: 'a2' },
    ];

    const mappedFull = mapServerMessages(full, 0);
    const mappedPage1 = mapServerMessages(full.slice(4), 4);
    const mappedPage0 = mapServerMessages(full.slice(0, 4), 0);

    expect([...mappedPage0, ...mappedPage1].map((m) => m.raw_message_end_index)).toEqual(
      mappedFull.map((m) => m.raw_message_end_index)
    );
    expect([...mappedPage0, ...mappedPage1].map((m) => m.content)).toEqual(
      mappedFull.map((m) => m.content)
    );
  });
});
