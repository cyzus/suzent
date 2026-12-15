import { describe, it, expect } from 'vitest';
import {
  mapServerMessages,
  mergePaginatedTail,
  shouldAcceptAdvancedWindow,
  shouldReuseInFlightChatLoad,
} from './useChatStore';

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

describe('mergePaginatedTail contiguous history guard', () => {
  it('preserves cached older prefix when contiguous with the refreshed tail', () => {
    const existing = [
      { role: 'user' as const, content: 'm41', raw_message_end_index: 41 },
      { role: 'assistant' as const, content: 'm42', raw_message_end_index: 42 },
      { role: 'user' as const, content: 'm100', raw_message_end_index: 100 },
    ];
    const tail = [
      { role: 'user' as const, content: 'm100', raw_message_end_index: 100 },
      { role: 'assistant' as const, content: 'm102', raw_message_end_index: 102 },
    ];
    const res = mergePaginatedTail(
      existing,
      tail,
      42,
      { messageOffset: 40, totalMessages: 100 },
      { rollbackExpected: false, serverTotal: 102 }
    );
    expect(res.effectiveOffset).toBe(40);
    expect(res.windowAdvanced).toBe(false);
    expect(res.messages.map((m) => m.raw_message_end_index)).toEqual([41, 42, 100, 102]);
  });

  it('discards stale prefix and resets cursor when background growth leaves a gap', () => {
    const existing = [
      { role: 'user' as const, content: 'm41', raw_message_end_index: 41 },
      { role: 'assistant' as const, content: 'm100', raw_message_end_index: 100 },
    ];
    const tail = [
      { role: 'user' as const, content: 'm121', raw_message_end_index: 121 },
      { role: 'assistant' as const, content: 'm180', raw_message_end_index: 180 },
    ];
    const res = mergePaginatedTail(
      existing,
      tail,
      120,
      { messageOffset: 40, totalMessages: 100 },
      { rollbackExpected: false, serverTotal: 180 }
    );
    expect(res.effectiveOffset).toBe(120);
    expect(res.windowAdvanced).toBe(true);
    expect(res.messages.map((m) => m.raw_message_end_index)).toEqual([121, 180]);
  });
});

describe('shouldAcceptAdvancedWindow', () => {
  it('accepts disjoint newer server windows when cached messages all came from the server', () => {
    const existing = [
      { role: 'user' as const, content: 'old 1', raw_message_end_index: 10 },
      { role: 'assistant' as const, content: 'old 2', raw_message_end_index: 20 },
    ];
    expect(shouldAcceptAdvancedWindow(existing, true, false)).toBe(true);
    expect(shouldAcceptAdvancedWindow(existing, false, false)).toBe(false);
    expect(shouldAcceptAdvancedWindow(existing, true, true)).toBe(false);
  });

  it('preserves an unsaved optimistic user message appended locally', () => {
    const existing = [
      { role: 'user' as const, content: 'old 1', raw_message_end_index: 10 },
      { role: 'user' as const, content: 'just sent' },
    ];
    expect(shouldAcceptAdvancedWindow(existing, true, false)).toBe(false);
  });
});

describe('shouldReuseInFlightChatLoad', () => {
  const baseInFlight = {
    chatId: 'chat-a',
    aborted: false,
    serverWins: true,
    etagVersionAtStart: 3,
  };

  it('reuses an in-flight authoritative load when a follow-up force load arrives for the same chat', () => {
    expect(
      shouldReuseInFlightChatLoad(baseInFlight, {
        chatId: 'chat-a',
        currentChatId: 'chat-a',
        serverWins: false,
        etagVersionAtStart: 3,
      })
    ).toBe(true);
  });

  it('does not reuse when switching to a different chat', () => {
    expect(
      shouldReuseInFlightChatLoad(baseInFlight, {
        chatId: 'chat-b',
        currentChatId: 'chat-b',
        serverWins: false,
        etagVersionAtStart: 3,
      })
    ).toBe(false);
  });

  it('replaces a non-authoritative load when an authoritative or trusted load arrives', () => {
    expect(
      shouldReuseInFlightChatLoad(
        { ...baseInFlight, serverWins: false },
        {
          chatId: 'chat-a',
          currentChatId: 'chat-a',
          serverWins: true,
          etagVersionAtStart: 3,
        }
      )
    ).toBe(false);
  });

  it('replaces when local state mutated in flight, or when replaceInFlight/throwOnError is requested', () => {
    expect(
      shouldReuseInFlightChatLoad(baseInFlight, {
        chatId: 'chat-a',
        currentChatId: 'chat-a',
        serverWins: false,
        etagVersionAtStart: 4,
      })
    ).toBe(false);
    expect(
      shouldReuseInFlightChatLoad(baseInFlight, {
        chatId: 'chat-a',
        currentChatId: 'chat-a',
        serverWins: false,
        etagVersionAtStart: 3,
        replaceInFlight: true,
      })
    ).toBe(false);
    expect(
      shouldReuseInFlightChatLoad(baseInFlight, {
        chatId: 'chat-a',
        currentChatId: 'chat-a',
        serverWins: false,
        etagVersionAtStart: 3,
        throwOnError: true,
      })
    ).toBe(false);
  });
});
