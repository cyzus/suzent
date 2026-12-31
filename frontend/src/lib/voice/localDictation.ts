export const preference = 'suzent.dictation.language';
export const languages = ['zh-Hans', 'zh-Hant', 'en', 'es', 'it', 'pt'];

export function localLanguage() {
  const selected = globalThis.localStorage?.getItem(preference);
  return selected && languages.includes(selected) ? selected : '';
}

export class LocalDictation {
  private worker: Worker;
  private resolve!: (result: string | null) => void;
  private result = new Promise<string | null>((resolve) => {
    this.resolve = resolve;
  });
  private stopping = false;
  private timer?: ReturnType<typeof setTimeout>;

  constructor(language: string, onText: (text: string) => void, onError: () => void) {
    this.worker = new Worker(new URL('TinyASR/worker.js', document.baseURI));
    const fail = () => {
      this.close();
      onError();
    };
    this.worker.onerror = fail;
    this.worker.onmessage = ({ data }) => {
      if (data.type === 'ready' && !this.stopping) clearTimeout(this.timer);
      if (data.type === 'text') onText(data.text);
      if (data.type === 'error') fail();
      if (data.type === 'done') {
        this.resolve(data.text);
        this.close();
      }
    };
    this.timer = setTimeout(fail, 90000);
    this.worker.postMessage({ language });
  }

  send(chunk: Int16Array) {
    this.worker.postMessage(chunk);
  }

  stop() {
    this.stopping = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.close(), 180000);
    this.worker.postMessage('stop');
    return this.result;
  }

  close() {
    clearTimeout(this.timer);
    this.worker.terminate();
    this.resolve(null);
  }
}
