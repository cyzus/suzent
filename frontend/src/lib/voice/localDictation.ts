import { desktopShell, invoke, listen, type Unlisten } from '../desktop';

export const preference = 'suzent.dictation.language';
export const languages = ['zh-Hans', 'zh-Hant', 'en', 'es', 'it', 'pt'];

export function localLanguage() {
  const selected = globalThis.localStorage?.getItem(preference);
  return selected && languages.includes(selected) ? selected : '';
}

export async function hasLocalDictation() {
  return (
    desktopShell() === 'electron' &&
    invoke<boolean>('dictation', { action: 'available' }).catch(() => false)
  );
}

type Update = { id: string; type: 'ready' | 'text' | 'done' | 'error'; text?: string };

export class LocalDictation {
  private id = crypto.randomUUID();
  private resolve!: (result: string | null) => void;
  private result = new Promise<string | null>((resolve) => {
    this.resolve = resolve;
  });
  private stopping = false;
  private closed = false;
  private timer?: ReturnType<typeof setTimeout>;
  private unsubscribe: Promise<Unlisten>;

  constructor(
    language: string,
    onText: (text: string) => void,
    private onError: () => void
  ) {
    if (desktopShell() !== 'electron') throw new Error('Native dictation unavailable');
    this.unsubscribe = listen<Update>('dictation', (data) => {
      if (this.closed || data.id !== this.id) return;
      if (data.type === 'ready' && !this.stopping) clearTimeout(this.timer);
      if (data.type === 'text') onText(data.text ?? '');
      if (data.type === 'error') this.fail();
      if (data.type === 'done') {
        this.resolve(data.text ?? '');
        this.close();
      }
    });
    this.timer = setTimeout(() => this.fail(), 90000);
    this.request('start', { language });
  }

  private fail() {
    if (this.closed) return;
    this.close();
    this.onError();
  }

  private request(action: string, args: Record<string, unknown> = {}) {
    void invoke('dictation', { id: this.id, action, ...args }).catch(() => this.fail());
  }

  send(chunk: Int16Array) {
    if (!this.stopping && !this.closed) this.request('audio', { pcm: chunk.slice().buffer });
  }

  stop() {
    this.stopping = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.close(), 180000);
    this.request('stop');
    return this.result;
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    void this.unsubscribe.then((off) => off());
    this.request('cancel');
    this.resolve(null);
  }
}
