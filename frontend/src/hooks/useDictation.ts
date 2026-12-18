import { useCallback, useEffect, useRef, useState } from 'react';
import { getApiBase } from '../lib/api';
import { float32ToInt16, StreamingLinearResampler } from '../lib/voice/pcm';
import { encodeWav } from '../lib/voice/wav';
import { frameLevel, voiceSupported } from './useVoiceSession';

export type DictationStatus = 'idle' | 'recording' | 'transcribing';

const SAMPLE_RATE = 16000;
/** The server takes about 3 minutes of 16 kHz audio; stop there and transcribe. */
export const MAX_DICTATION_MS = 3 * 60 * 1000;
const ERROR_CODES = new Set(['no_model', 'no_api_key', 'too_long', 'failed']);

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

  const cancel = useCallback(() => {
    generationRef.current += 1;
    release();
    chunksRef.current = [];
    setStatus('idle');
    setStartedAt(null);
  }, [release]);

  const finish = useCallback(async () => {
    // Still waiting on the mic prompt: nothing recorded yet, so just stop.
    if (!releaseRef.current) {
      cancel();
      return;
    }
    const generation = ++generationRef.current;
    release();
    const chunks = chunksRef.current;
    chunksRef.current = [];
    setStartedAt(null);
    if (!chunks.some((chunk) => chunk.length)) {
      setStatus('idle');
      return;
    }
    setStatus('transcribing');
    try {
      const response = await fetch(`${getApiBase()}/voice/transcribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'audio/wav' },
        body: encodeWav(chunks, SAMPLE_RATE),
      });
      const data = (await response.json().catch(() => ({}))) as { text?: string; code?: string };
      if (generation !== generationRef.current) return;
      if (!response.ok) setErrorKey(dictationErrorKey(data.code ?? 'failed'));
      else if (data.text?.trim()) onTextRef.current(data.text.trim());
      else setErrorKey('voice.dictation.errors.empty');
    } catch {
      if (generation === generationRef.current) setErrorKey(dictationErrorKey('failed'));
    } finally {
      if (generation === generationRef.current) setStatus('idle');
    }
  }, [cancel, release]);

  const start = useCallback(async () => {
    if (status !== 'idle') return;
    setErrorKey(null);
    if (!voiceSupported()) {
      setErrorKey('voice.dictation.errors.micUnavailable');
      return;
    }
    const generation = ++generationRef.current;
    const cancelled = () => generation !== generationRef.current;
    setStatus('recording');
    setStartedAt(Date.now());
    // Asked every time: the model can change in Model Roles or Models at any point.
    const model = await fetch(`${getApiBase()}/config/voice`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data: { dictation_model?: string } | null) => data?.dictation_model ?? null)
      .catch(() => null);
    if (cancelled()) return;
    if (model === '') {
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
    const source = context.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(context, 'voice-capture');
    const resampler = new StreamingLinearResampler(context.sampleRate, SAMPLE_RATE);
    chunksRef.current = [];
    worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      if (cancelled()) return;
      const frame = new Float32Array(event.data);
      micLevelRef.current = frameLevel(frame);
      const samples = resampler.process(frame);
      if (samples.length) chunksRef.current.push(float32ToInt16(samples));
    };
    source.connect(worklet);
    worklet.connect(context.destination);
    await context.resume();
    limitRef.current = setTimeout(() => void finish(), MAX_DICTATION_MS);
  }, [finish, release, status]);

  useEffect(() => () => cancel(), [cancel]);

  return {
    status,
    /** When the current recording started (ms), for the elapsed timer. */
    startedAt,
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
