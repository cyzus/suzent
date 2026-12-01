import { afterEach, expect, it, vi } from 'vitest';
import { Children, type ReactElement } from 'react';
import { ImageContextMenu } from './ImageContextMenu';

const state = vi.hoisted(() => ({
  target: {
    src: 'data:image/jpeg;base64,AA==',
    name: 'photo.jpg',
    open: undefined as (() => void) | undefined,
  },
}));
vi.mock('react', async (original) => ({
  ...(await original<typeof import('react')>()),
  useEffect: vi.fn(),
  useState: (initial: unknown) => [initial === null ? state.target : initial, vi.fn()],
}));
vi.mock('../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));

function items(): ReactElement[] {
  return Children.toArray(ImageContextMenu()!.props.children) as ReactElement[];
}

afterEach(() => {
  state.target.open = undefined;
  vi.unstubAllGlobals();
});

it('offers open only when the thumbnail has a preview action', async () => {
  expect(items().map((item) => item.props.children)).toEqual([
    'imageViewer.copy',
    'imageViewer.save',
  ]);
  state.target.open = vi.fn();
  const open = items()[0];
  expect(open.props.children).toBe('imageViewer.open');
  await open.props.onClick();
  expect(state.target.open).toHaveBeenCalledOnce();
});

it('saves the original bytes and suggests the attachment filename', async () => {
  const blob = new Blob(['original'], { type: 'image/jpeg' });
  const stream = { write: vi.fn(), close: vi.fn() };
  const picker = vi.fn(async () => ({ createWritable: async () => stream }));
  vi.stubGlobal('window', { showSaveFilePicker: picker });
  vi.stubGlobal('location', { href: 'https://suzent.test/' });
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ ok: true, blob: async () => blob }))
  );
  items()
    .find((item) => item.props.children === 'imageViewer.save')!
    .props.onClick();
  await vi.waitFor(() => expect(stream.close).toHaveBeenCalledOnce());
  expect(picker).toHaveBeenCalledWith({ suggestedName: 'photo.jpg' });
  expect(stream.write).toHaveBeenCalledWith(blob);
});
