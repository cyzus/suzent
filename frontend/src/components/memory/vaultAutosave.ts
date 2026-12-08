export interface VaultSaveResult {
  status: number;
  links?: Record<string, string | null>;
  modified?: number;
}

export interface VaultSavedMeta {
  links?: Record<string, string | null>;
  modified?: number;
}

type Draft = {
  original: string;
  text: string;
  error?: number;
  timer?: ReturnType<typeof setTimeout>;
  writing?: Promise<void>;
};

export class VaultAutosave {
  readonly drafts = new Map<string, Draft>();
  private revision = 0;
  private listeners = new Set<() => void>();
  private savedListeners = new Set<(path: string, text: string, meta: VaultSavedMeta) => void>();

  constructor(
    private write: (path: string, original: string, text: string) => Promise<VaultSaveResult>
  ) {}
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  snapshot = () => this.revision;
  onSaved(listener: (path: string, text: string, meta: VaultSavedMeta) => void) {
    this.savedListeners.add(listener);
    return () => {
      this.savedListeners.delete(listener);
    };
  }
  private notify() {
    this.revision++;
    this.listeners.forEach((listener) => listener());
  }
  edit(path: string, original: string, text: string) {
    const draft = this.drafts.get(path) ?? { original, text };
    draft.text = text;
    this.drafts.set(path, draft);
    clearTimeout(draft.timer);
    if (!draft.error) draft.timer = setTimeout(() => void this.flush(path), 650);
    this.notify();
  }
  flush(path: string, retry = false): Promise<void> {
    const draft = this.drafts.get(path);
    if (!draft) return Promise.resolve();
    clearTimeout(draft.timer);
    if (draft.writing) return draft.writing;
    if (draft.error && !retry) return Promise.resolve();
    draft.error = undefined;
    draft.writing = Promise.resolve().then(async () => {
      while (draft.original !== draft.text) {
        const text = draft.text;
        let result: VaultSaveResult;
        try {
          result = await this.write(path, draft.original, text);
        } catch {
          result = { status: 503 };
        }
        if (result.status !== 200) {
          draft.error = result.status;
          break;
        }
        draft.original = text;
        const meta: VaultSavedMeta = { links: result.links, modified: result.modified };
        this.savedListeners.forEach((listener) => listener(path, text, meta));
      }
      clearTimeout(draft.timer);
      draft.writing = undefined;
      if (!draft.error) this.drafts.delete(path);
      this.notify();
    });
    return draft.writing;
  }
  discardFailed(path: string) {
    if (this.drafts.get(path)?.error) {
      this.drafts.delete(path);
      this.notify();
    }
  }
}
