import catalog from '../../../../packages/dictation/desktop-models.json';
import { desktopShell, invoke, listen, type Unlisten } from '../desktop';

export const preference = 'suzent.dictation.language';
export const languagePacks = catalog.languages;
export const dictationFiles = catalog.files;
export type DictationPack = keyof typeof dictationFiles;
export type DictationLanguage = keyof typeof languagePacks;
export const languages = Object.keys(languagePacks) as DictationLanguage[];

// Some model tokens are not BCP 47 tags. Only use aliases for display.
const displayTags: Partial<Record<DictationLanguage, string>> = {
  sr_latn: 'sr-Latn',
  'no-Bokmål': 'nb',
  'no-Nynorsk': 'nn',
  'ku-Kurmanji': 'kmr',
  'ku-Sorani': 'ckb',
};

export function dictationLanguages(locale: string, t: (key: string) => string) {
  const names = new Intl.DisplayNames([locale], { type: 'language' });
  const english = new Intl.DisplayNames(['en'], { type: 'language' });
  return languages
    .map((code) => {
      const custom = ['ar-Levantine', 'ar-Gulf', 'uz-Latin-Russian'].includes(code);
      const tag = displayTags[code] ?? (custom ? code.split('-')[0] : code);
      const label = custom ? t('voice.dictation.' + code) : (names.of(tag) ?? code);
      const native = new Intl.DisplayNames([tag], { type: 'language' }).of(tag);
      const search = [label, native, english.of(tag), code].join(' ').toLowerCase();
      return { code, label, search, pack: languagePacks[code] as DictationPack };
    })
    .sort((a, b) => a.label.localeCompare(b.label, locale));
}

export function isDictationLanguage(value: string): value is DictationLanguage {
  return Object.hasOwn(languagePacks, value);
}

// A local selection without a pack must never fall through to server recognition.
export type DictationPreference = DictationLanguage | 'tinyasr' | '';
export function localLanguage(): DictationPreference {
  const selected = globalThis.localStorage?.getItem(preference);
  return selected && (selected === 'tinyasr' || isDictationLanguage(selected)) ? selected : '';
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
