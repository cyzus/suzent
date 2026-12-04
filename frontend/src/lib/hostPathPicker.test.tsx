import { afterEach, describe, expect, it, vi } from 'vitest';

const openDialog = vi.fn(async () => '/Users/me/here');
let shown: string | null = null;

vi.mock('./runtime', () => ({ isWeb: () => false }));
vi.mock('./desktop', () => ({ openDialog }));
vi.mock('./api', () => ({
  getApiBase: () => 'http://127.0.0.1:1/computers/desk',
  shownComputer: () => shown,
}));

import { pickHostDirectory } from './hostPathPicker';

describe('pickHostDirectory on the desktop app', () => {
  afterEach(() => {
    shown = null;
    openDialog.mockClear();
    vi.unstubAllGlobals();
  });

  it('uses the native dialog for this computer', async () => {
    await expect(pickHostDirectory({ multiple: false })).resolves.toBe('/Users/me/here');
    expect(openDialog).toHaveBeenCalledOnce();
  });

  it("opens the in-app browser for another computer's folders", async () => {
    shown = 'desk';
    vi.stubGlobal('document', {
      createElement: () => {
        throw new Error('in-app picker');
      },
    });
    await expect(pickHostDirectory({ multiple: false })).rejects.toThrow('in-app picker');
    expect(openDialog).not.toHaveBeenCalled();
  });
});
