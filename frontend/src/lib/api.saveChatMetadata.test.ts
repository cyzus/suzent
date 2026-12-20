import { afterEach, describe, expect, it, vi } from 'vitest';
import { saveChatMetadata } from './api';

describe('saveChatMetadata', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('requests a bodyless save and handles 204', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', fetch);
    const response = await saveChatMetadata('chat', { title: 'Updated' });
    expect(response.status).toBe(204);
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/chats/chat'),
      expect.objectContaining({
        method: 'PUT',
        headers: expect.objectContaining({ Prefer: 'return=minimal' }),
        body: JSON.stringify({ title: 'Updated' }),
      })
    );
  });

  it.each([200, 500])('cancels unread bodies and preserves status %i', async (status) => {
    const cancel = vi.fn();
    const reply = new Response(new ReadableStream({ cancel }), { status });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(reply));
    const response = await saveChatMetadata('chat', { title: 'Updated' });
    expect(cancel).toHaveBeenCalledOnce();
    expect(response.status).toBe(status);
  });
});
