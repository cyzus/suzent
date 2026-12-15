import { describe, expect, it } from 'vitest';
import { getApiBase, getStreamApiBase } from './api';

describe('getStreamApiBase', () => {
  // Under Vite dev, which vitest reports, the backend is http://127.0.0.1:8000.
  it('moves a loopback backend onto a host name of its own', () => {
    expect(getApiBase()).toBe('http://127.0.0.1:8000');
    expect(getStreamApiBase()).toBe('http://localhost:8000');
  });
});
