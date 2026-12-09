import { expect, it, vi } from 'vitest';
import { VaultAutosave, type VaultSaveResult } from './vaultAutosave';

it('serializes edits to one note while a different note can save', async () => {
  let finish!: (result: VaultSaveResult) => void;
  const write = vi
    .fn(async (_path: string, _original: string, _text: string): Promise<VaultSaveResult> => ({
      status: 200,
    }))
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        })
    );
  const queue = new VaultAutosave(write);
  queue.edit('a', 'old', 'first');
  const saving = queue.flush('a');
  await Promise.resolve();
  queue.edit('a', 'old', 'second');
  queue.edit('b', '', 'other');
  await queue.flush('b');
  finish({ status: 200 });
  await saving;
  expect(write.mock.calls).toEqual([
    ['a', 'old', 'first'],
    ['b', '', 'other'],
    ['a', 'first', 'second'],
  ]);
  expect(queue.drafts.size).toBe(0);
});

it('keeps a conflicted draft when leaving the note', async () => {
  const write = vi.fn(async (): Promise<VaultSaveResult> => ({ status: 409 }));
  const queue = new VaultAutosave(write);
  queue.edit('a', 'old', 'draft');
  await queue.flush('a');
  await queue.flush('a');
  expect(write).toHaveBeenCalledTimes(1);
  expect(queue.drafts.get('a')).toMatchObject({ text: 'draft', error: 409 });
});

it('forwards refreshed links and modified timestamp to saved listeners', async () => {
  const write = vi.fn(async (): Promise<VaultSaveResult> => ({
    status: 200,
    links: { London: '2_Wiki/London.md' },
    modified: 1700000000,
  }));
  const queue = new VaultAutosave(write);
  const onSaved = vi.fn();
  queue.onSaved(onSaved);
  queue.edit('2_Wiki/Tea.md', 'old', 'See [[London]]');
  await queue.flush('2_Wiki/Tea.md');
  expect(onSaved).toHaveBeenCalledWith('2_Wiki/Tea.md', 'See [[London]]', {
    links: { London: '2_Wiki/London.md' },
    modified: 1700000000,
  });
});
