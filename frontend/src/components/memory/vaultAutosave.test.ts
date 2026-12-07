import { expect, it, vi } from 'vitest';
import { VaultAutosave } from './vaultAutosave';

it('serializes edits to one note while a different note can save', async () => {
  let finish!: (status: number) => void;
  const write = vi
    .fn(async (_path: string, _original: string, _text: string) => 200)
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
  finish(200);
  await saving;
  expect(write.mock.calls).toEqual([
    ['a', 'old', 'first'],
    ['b', '', 'other'],
    ['a', 'first', 'second'],
  ]);
  expect(queue.drafts.size).toBe(0);
});

it('keeps a conflicted draft when leaving the note', async () => {
  const write = vi.fn(async () => 409);
  const queue = new VaultAutosave(write);
  queue.edit('a', 'old', 'draft');
  await queue.flush('a');
  await queue.flush('a');
  expect(write).toHaveBeenCalledTimes(1);
  expect(queue.drafts.get('a')).toMatchObject({ text: 'draft', error: 409 });
});
