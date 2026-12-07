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
  private savedListeners = new Set<(path: string, text: string) => void>();

  constructor(private write: (path: string, original: string, text: string) => Promise<number>) {}
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  snapshot = () => this.revision;
  onSaved(listener: (path: string, text: string) => void) {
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
        let status: number;
        try {
          status = await this.write(path, draft.original, text);
        } catch {
          status = 503;
        }
        if (status !== 200) {
          draft.error = status;
          break;
        }
        draft.original = text;
        this.savedListeners.forEach((listener) => listener(path, text));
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
