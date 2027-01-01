import { managePacks } from './dictationPacks';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { createInterface } from 'node:readline';
import type { WebContents } from 'electron';

const languages = new Set(['zh-Hans', 'zh-Hant', 'en', 'es', 'it', 'pt']);
const maxBytes = 181 * 16000 * 2;
const sessions = new WeakMap<WebContents, ReturnType<typeof start>>();

function start(sender: WebContents, binary: string, cache: string, id: string, language: string) {
  const child = spawn(binary, [language], { cwd: cache, stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true });
  const lines = createInterface({ input: child.stdout });
  let size = 0;
  let closed = false;
  const timer = setTimeout(() => end('error'), 370000);
  const notify = (type: string, text?: string) => {
    if (!sender.isDestroyed()) sender.send('suzent:event', 'dictation', { id, type, text });
  };
  function end(type?: 'error' | 'done', text?: string) {
    if (closed) return;
    closed = true;
    clearTimeout(timer);
    sessions.delete(sender);
    sender.off('destroyed', cancel);
    sender.off('did-start-loading', cancel);
    sender.off('render-process-gone', cancel);
    lines.close();
    child.kill();
    if (type) notify(type, text);
  }
  const cancel = () => end();
  sender.once('destroyed', cancel);
  sender.once('did-start-loading', cancel);
  sender.once('render-process-gone', cancel);
  child.on('error', () => end('error'));
  child.stdin.on('error', () => end('error'));
  child.on('close', () => end('error'));
  lines.on('line', (line) => {
    if (closed) return;
    if (line === 'ready') notify('ready');
    else if (line.startsWith('text ')) notify('text', line.slice(5));
    else if (line.startsWith('done ')) end('done', line.slice(5));
    else end('error');
  });
  return {
    id,
    cancel,
    stop: () => child.stdin.end(),
    write(pcm: unknown) {
      if (
        !(pcm instanceof ArrayBuffer) ||
        pcm.byteLength % 2 ||
        (size += pcm.byteLength) > maxBytes
      ) {
        end('error');
        return;
      }
      child.stdin.write(Buffer.from(pcm));
    },
  };
}

// Each window owns at most one process. The renderer can select a language,
// never an executable, filesystem path, shell argument or another window.
export function dictate(root: string, sender: WebContents, args: Record<string, unknown>, cache: string) {
  const binary = path.join(
    root,
    process.platform === 'win32' ? 'suzent-dictation.exe' : 'suzent-dictation'
  );
  const { action, id, language } = args;
  if (action === 'available') return existsSync(binary);
  if (action === 'packs' || action === 'download' || action === 'delete') {
    return managePacks(root, cache, action, args.pack, (progress) => {
      if (!sender.isDestroyed()) sender.send('suzent:event', 'dictation-progress', progress);
    });
  }
  if (typeof id !== 'string' || id.length > 64) throw new Error('Invalid session');
  const session = sessions.get(sender);
  if (action === 'start') {
    if (typeof language !== 'string' || !languages.has(language) || !existsSync(binary)) {
      throw new Error('Local dictation unavailable');
    }
    session?.cancel();
    sessions.set(sender, start(sender, binary, cache, id, language));
  } else if (session?.id === id) {
    if (action === 'audio') session.write(args.pcm);
    else if (action === 'stop') session.stop();
    else if (action === 'cancel') session.cancel();
  }
}
