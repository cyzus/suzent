import { LocalDictation, localLanguage } from '../lib/voice/localDictation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { getApiBase, getWebSocketUrl } from '../lib/api';
import { withAuthQuery } from '../lib/authToken';
import { float32ToInt16, StreamingLinearResampler } from '../lib/voice/pcm';
import { encodeWav } from '../lib/voice/wav';
import { frameLevel, voiceSupported } from './useVoiceSession';

export type DictationStatus = 'idle' | 'recording' | 'transcribing';

const SAMPLE_RATE = 16000;
/** The server takes about 3 minutes of 16 kHz audio; stop there and transcribe. */
export const MAX_DICTATION_MS = 3 * 60 * 1000;
const ERROR_CODES = new Set(['no_model', 'no_api_key', 'too_long', 'failed']);
/** How long to wait for a live model to finalize the last words after stop. */
const LIVE_DONE_TIMEOUT_MS = 15000;

type LiveMessage = { type: 'ready' | 'text' | 'done' | 'error'; text?: string; code?: string };

/**
 * A live transcription session: audio goes out as it's recorded and the text
 * so far comes back, so the words show while the user speaks.
 */
export class LiveDictation {
  private socket: WebSocket;
  private ready = false;
  private stopping = false;
  private queued: Int16Array[] = [];
  private settle: ((text: string | null) => void) | null = null;
  private finalText: string | null = null;
  private closed = false;

  constructor(onText: (text: string) => void) {
    this.socket = new WebSocket(withAuthQuery(getWebSocketUrl('/ws/dictate').toString()));
    this.socket.binaryType = 'arraybuffer';
    this.socket.onmessage = (event: MessageEvent<string>) => {
      let message: LiveMessage;
      try {
        message = JSON.parse(event.data) as LiveMessage;
      } catch {
        return;
      }
      if (message.type === 'ready') {
        this.ready = true;
        this.flush();
      } else if (message.type === 'text') {
        onText(message.text ?? '');
      } else if (message.type === 'done') {
        this.finish(message.text ?? '');
      } else if (message.type === 'error') {
        this.finish(null);
      }
    };
    this.socket.onclose = () => this.finish(null);
    this.socket.onerror = () => this.finish(null);
  }

  send(chunk: Int16Array): void {
    if (this.closed) return;
    this.queued.push(chunk);
    this.flush();
  }

  /** The whole transcript, or null when the session failed. */
  stop(): Promise<string | null> {
    if (this.closed) return Promise.resolve(this.finalText);
    return new Promise((resolve) => {
      const timer = setTimeout(() => this.finish(null), LIVE_DONE_TIMEOUT_MS);
      this.settle = (text) => {
        clearTimeout(timer);
        resolve(text);
      };
      this.stopping = true;
      this.flush();
    });
  }

  /** Sends what the server is ready for; the stop goes after the last audio. */
  private flush(): void {
    if (!this.ready || this.socket.readyState !== WebSocket.OPEN) return;
    this.queued.forEach((chunk) => this.socket.send(chunk));
    this.queued = [];
    if (this.stopping) this.socket.send(JSON.stringify({ type: 'stop' }));
  }

  close(): void {
    this.finish(null);
  }

  private finish(text: string | null): void {
    if (this.closed) return;
    this.closed = true;
    this.finalText = text;
    this.queued = [];
    if (this.socket.readyState <= WebSocket.OPEN) this.socket.close();
    this.settle?.(text);
    this.settle = null;
  }
}

export function dictationErrorKey(code: string): string {
  return `voice.dictation.errors.${ERROR_CODES.has(code) ? code : 'failed'}`;
}

/**
 * Record from the mic and turn the clip into text for the composer: speech
 * goes in as text to edit before sending, unlike voice mode's live call.
 */
export function useDictation(onText: (text: string) => void) {
  const [status, setStatus] = useState<DictationStatus>('idle');
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  /** Words heard so far, when the model transcribes live. */
  const [liveText, setLiveText] = useState('');
  const liveRef = useRef<LiveDictation | LocalDictation | null>(null);
  const micLevelRef = useRef(0);
  const chunksRef = useRef<Int16Array[]>([]);
  const releaseRef = useRef<(() => void) | null>(null);
  const limitRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Bumped whenever a recording ends, so a start still awaiting the mic
  // permission prompt (or a transcription) can tell it was cancelled.
  const generationRef = useRef(0);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  const release = useCallback(() => {
    if (limitRef.current) clearTimeout(limitRef.current);
    limitRef.current = null;
    releaseRef.current?.();
    releaseRef.current = null;
    micLevelRef.current = 0;
  }, []);

  const closeLive = useCallback(() => {
    liveRef.current?.close();
    liveRef.current = null;
    setLiveText('');
  }, []);

  const cancel = useCallback(() => {
    generationRef.current += 1;
    release();
    closeLive();
    chunksRef.current = [];
    setStatus('idle');
    setStartedAt(null);
  }, [closeLive, release]);

  const finish = useCallback(async (): Promise<boolean> => {
    // Still waiting on the mic prompt: nothing recorded yet, so just stop.
    if (!releaseRef.current) {
      cancel();
      return false;
    }
    const generation = ++generationRef.current;
    release();
    const chunks = chunksRef.current;
    chunksRef.current = [];
    setStartedAt(null);
    const live = liveRef.current;
    if (!chunks.some((chunk) => chunk.length)) {
      live?.close();
      liveRef.current = null;
      setLiveText('');
      setStatus('idle');
      return false;
    }
    setStatus('transcribing');
    if (live) {
      const text = await live.stop();
      if (generation !== generationRef.current) return false;
      liveRef.current = null;
      setLiveText('');
      // A local recording must never enter the server upload fallback.
      if (live instanceof LocalDictation && text === null) {
        setErrorKey('voice.dictation.localError');
        setStatus('idle');
        return false;
      }
      if (text !== null) {
        const trimmed = text.trim();
        if (trimmed) onTextRef.current(trimmed);
        else setErrorKey('voice.dictation.errors.empty');
        setStatus('idle');
        return Boolean(trimmed);
      }
      // The live session dropped: send the recording in one piece instead.
    }
    try {
      const response = await fetch(`${getApiBase()}/voice/transcribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'audio/wav' },
        body: encodeWav(chunks, SAMPLE_RATE),
      });
      const data = (await response.json().catch(() => ({}))) as { text?: string; code?: string };
      if (generation !== generationRef.current) return false;
      if (!response.ok) {
        setErrorKey(dictationErrorKey(data.code ?? 'failed'));
        return false;
      }
      const trimmed = data.text?.trim() ?? '';
      if (trimmed) {
        onTextRef.current(trimmed);
        return true;
      }
      setErrorKey('voice.dictation.errors.empty');
      return false;
    } catch {
      if (generation === generationRef.current) setErrorKey(dictationErrorKey('failed'));
      return false;
    } finally {
      if (generation === generationRef.current) setStatus('idle');
    }
  }, [cancel, release]);

  const start = useCallback(async () => {
    if (status !== 'idle') return;
    setErrorKey(null);
    const language = localLanguage();
    if (language === 'tinyasr') {
      setErrorKey('voice.dictation.needPack');
      return;
    }
    if (!voiceSupported()) {
      setErrorKey('voice.dictation.errors.micUnavailable');
      return;
    }
    const generation = ++generationRef.current;
    const cancelled = () => generation !== generationRef.current;
    setStatus('recording');
    setStartedAt(Date.now());
    // Asked every time: the model can change in Model Roles or Models at any point.
    const config = language
      ? null
      : await fetch(`${getApiBase()}/config/voice`)
          .then((response) => (response.ok ? response.json() : null))
          .then((data: { dictation_model?: string; dictation_live?: boolean } | null) => data)
          .catch(() => null);
    if (cancelled()) return;
    if (config?.dictation_model === '') {
      setStatus('idle');
      setStartedAt(null);
      setErrorKey(dictationErrorKey('no_model'));
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
    } catch (error) {
      if (cancelled()) return;
      const denied = error instanceof DOMException && error.name === 'NotAllowedError';
      setStatus('idle');
      setStartedAt(null);
      setErrorKey(
        denied ? 'voice.dictation.errors.micDenied' : 'voice.dictation.errors.micUnavailable'
      );
      return;
    }
    // A recording cancelled while the prompt was open releases only its own
    // stream: a newer recording may already own the shared cleanup.
    const stopStream = () => stream.getTracks().forEach((track) => track.stop());
    if (cancelled()) {
      stopStream();
      return;
    }
    const context = new AudioContext();
    const releaseOwn = () => {
      stopStream();
      if (context.state !== 'closed') void context.close();
    };
    try {
      await context.audioWorklet.addModule(
        new URL('voice-capture-worklet.js', document.baseURI).href
      );
    } catch {
      releaseOwn();
      if (!cancelled()) {
        setStatus('idle');
        setStartedAt(null);
        setErrorKey('voice.dictation.errors.micUnavailable');
      }
      return;
    }
    if (cancelled()) {
      releaseOwn();
      return;
    }
    releaseRef.current = releaseOwn;
    if (language) {
      const fail = () => {
        if (cancelled()) return;
        cancel();
        setErrorKey('voice.dictation.localError');
      };
      try {
        liveRef.current = new LocalDictation(
          language,
          (text) => {
            if (!cancelled()) setLiveText(text);
          },
          fail
        );
      } catch {
        fail();
        return;
      }
    } else if (config?.dictation_live) {
      liveRef.current = new LiveDictation((text) => {
        if (!cancelled()) setLiveText(text);
      });
    }
    const source = context.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(context, 'voice-capture');
    const resampler = new StreamingLinearResampler(context.sampleRate, SAMPLE_RATE);
    chunksRef.current = [];
    worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      if (cancelled()) return;
      const frame = new Float32Array(event.data);
      micLevelRef.current = frameLevel(frame);
      const samples = resampler.process(frame);
      if (!samples.length) return;
      const chunk = float32ToInt16(samples);
      chunksRef.current.push(chunk);
      liveRef.current?.send(chunk);
    };
    source.connect(worklet);
    worklet.connect(context.destination);
    await context.resume();
    if (cancelled()) return;
    limitRef.current = setTimeout(() => void finish(), MAX_DICTATION_MS);
  }, [cancel, finish, status]);

  useEffect(() => () => cancel(), [cancel]);

  return {
    status,
    /** When the current recording started (ms), for the elapsed timer. */
    startedAt,
    liveText,
    errorKey,
    dismissError: useCallback(() => setErrorKey(null), []),
    micLevel: micLevelRef as { readonly current: number },
    supported: voiceSupported(),
    start,
    finish,
    cancel,
  };
}

export type Dictation = ReturnType<typeof useDictation>;
