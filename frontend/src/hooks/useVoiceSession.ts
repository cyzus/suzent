import { useCallback, useEffect, useReducer, useRef } from 'react';
import { shownComputer } from '../lib/api';
import { EchoGate, frameDb } from '../lib/voice/echoGate';
import { float32ToInt16, StreamingLinearResampler } from '../lib/voice/pcm';
import { PcmPlayer } from '../lib/voice/pcmPlayer';
import type { VoiceServerMessage, VoiceServerState } from '../lib/voice/types';
import { VoiceClient } from '../lib/voice/voiceClient';

export type VoiceSessionStatus = 'idle' | 'connecting' | VoiceServerState | 'error';
export interface HandsFreeState {
  wake: 'off' | 'starting' | 'listening' | 'error';
  /** i18n key and params for why the wake word is not listening. */
  wakeProblem: { key: string; params?: Record<string, unknown> } | null;
  /** The first wake phrase, to suggest saying it. */
  phrase: string;
  /** Tauri accelerator, or '' when there is no shortcut. */
  hotkey: string;
}
export interface VoiceTranscript {
  id: string;
  speaker: 'user' | 'assistant';
  text: string;
  final: boolean;
}
export interface VoiceSessionState {
  status: VoiceSessionStatus;
  /** This call's lines, live and final. The chat window holds the conversation. */
  transcripts: VoiceTranscript[];
  /** Suzent (the main agent) is working on a delegated task. */
  working: boolean;
  /** Current tool/stage name while a delegated task is running. */
  workingStep?: string | null;
  /** Whether host-side live screen watching is active for this voice call. */
  watchingScreen: boolean;
  /** Whether the local microphone is muted for this voice call. */
  muted: boolean;
  /** Latest live desktop CUA action status line (auto-clears after ~3.5s). */
  desktopAction: string | null;
  /** Whether the model streams the user's words while they speak (null: unknown). */
  liveCaptions: boolean | null;
  errorKey: string | null;
  /** Suzent's reply audio is queued or playing locally. */
  playing: boolean;
}
export type VoiceSessionAction =
  | { type: 'start' }
  | { type: 'ready'; liveCaptions: boolean | null; working: boolean }
  | { type: 'state'; state: VoiceServerState }
  | { type: 'working'; active: boolean }
  | { type: 'working_step'; step: string | null }
  | { type: 'screen_watch'; enabled: boolean }
  | { type: 'muted'; muted: boolean }
  | { type: 'desktop_action'; summary: string | null }
  | { type: 'transcript'; transcript: VoiceTranscript }
  | { type: 'interrupted' }
  | { type: 'playback'; playing: boolean }
  | { type: 'error'; key: string }
  | { type: 'closed' }
  | { type: 'stop' };

export const initialVoiceSessionState: VoiceSessionState = {
  status: 'idle',
  transcripts: [],
  working: false,
  workingStep: null,
  watchingScreen: false,
  muted: false,
  desktopAction: null,
  liveCaptions: null,
  errorKey: null,
  playing: false,
};

// Captions only need the latest exchange; the bar never shows more.
const MAX_LINES = 20;

export function voiceSessionReducer(
  state: VoiceSessionState,
  action: VoiceSessionAction
): VoiceSessionState {
  switch (action.type) {
    case 'start':
      return { ...initialVoiceSessionState, status: 'connecting' };
    case 'stop':
      return initialVoiceSessionState;
    case 'closed':
      // The server ended the call; keep an error on screen until dismissed.
      return state.status === 'error' ? state : initialVoiceSessionState;
    case 'ready':
      return { ...state, liveCaptions: action.liveCaptions, working: action.working };
    case 'state':
      // A late state from the server must not revive an ended or failed call.
      if (state.status === 'idle' || state.status === 'error') return state;
      return { ...state, status: action.state };
    case 'working':
      return {
        ...state,
        working: action.active,
        workingStep: action.active ? state.workingStep : null,
      };
    case 'working_step':
      return state.workingStep === action.step ? state : { ...state, workingStep: action.step };
    case 'screen_watch':
      return state.watchingScreen === action.enabled
        ? state
        : { ...state, watchingScreen: action.enabled };
    case 'muted':
      return state.muted === action.muted ? state : { ...state, muted: action.muted };
    case 'desktop_action':
      return state.desktopAction === action.summary
        ? state
        : { ...state, desktopAction: action.summary };
    case 'playback':
      return state.playing === action.playing ? state : { ...state, playing: action.playing };
    case 'error':
      return {
        ...state,
        status: 'error',
        errorKey: action.key,
        working: false,
        workingStep: null,
        watchingScreen: false,
      };
    case 'interrupted':
      // The cut-off reply gets no end-of-part event: settle its caption.
      if (!state.transcripts.some((line) => line.speaker === 'assistant' && !line.final))
        return state;
      return {
        ...state,
        transcripts: state.transcripts.map((line) =>
          line.speaker === 'assistant' && !line.final ? { ...line, final: true } : line
        ),
      };
    case 'transcript': {
      const incoming = action.transcript;
      const index = state.transcripts.findIndex((item) => item.id === incoming.id);
      const transcripts = [...state.transcripts];
      if (index >= 0) {
        // A finalized line never reverts to a live one.
        if (transcripts[index].final && !incoming.final) return state;
        transcripts[index] = incoming;
      } else transcripts.push(incoming);
      return { ...state, transcripts: transcripts.slice(-MAX_LINES) };
    }
  }
}

/**
 * The status to show. The server says `listening` once the provider has sent
 * the whole reply, but a provider that streams faster than real time (Qwen-Omni
 * sends ~6x) leaves seconds of it still playing here: that is still speaking.
 */
export function shownStatus(state: VoiceSessionState): VoiceSessionStatus {
  return state.status === 'listening' && state.playing ? 'speaking' : state.status;
}

/** The newest line from each speaker: what the caption strip shows. */
export function latestLines(transcripts: VoiceTranscript[]): {
  user: VoiceTranscript | null;
  assistant: VoiceTranscript | null;
} {
  let user: VoiceTranscript | null = null;
  let assistant: VoiceTranscript | null = null;
  for (let i = transcripts.length - 1; i >= 0 && !(user && assistant); i -= 1) {
    const line = transcripts[i];
    if (line.speaker === 'user') user ??= line;
    else assistant ??= line;
  }
  return { user, assistant };
}

const ERROR_KEYS = new Set([
  'no_model',
  'no_api_key',
  'unsupported_provider',
  'session_error',
  'busy',
]);
const errorKey = (code: string) => `voice.errors.${ERROR_KEYS.has(code) ? code : 'session_error'}`;

/** Loudness of one mic frame on a 0..1 scale: RMS mapped through -60..-10 dBFS. */
export function frameLevel(frame: Float32Array): number {
  return Math.min(1, Math.max(0, (frameDb(frame) + 60) / 50));
}

/** Send how the echo gate did this call (once), for the server log. */
function reportEchoGate(gateRef: { current: EchoGate | null }, client: VoiceClient | null): void {
  const gate = gateRef.current;
  gateRef.current = null;
  if (!gate) return;
  // Dropped silently if the line is already gone.
  client?.sendInfo({
    event: 'echo_gate',
    ...gate.stats,
    threshold_db: Math.round(gate.threshold()),
  });
}

export function voiceSupported(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    typeof window !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia &&
    'AudioContext' in window &&
    'AudioWorkletNode' in window
  );
}

/** `onChatBound` runs once the server has bound the call to a chat (new or existing). */
export function useVoiceSession(onChatBound: (chatId: string) => void) {
  const [state, dispatch] = useReducer(voiceSessionReducer, initialVoiceSessionState);
  const clientRef = useRef<VoiceClient | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const inputContextRef = useRef<AudioContext | null>(null);
  const workletRef = useRef<AudioWorkletNode | null>(null);
  const playerRef = useRef<PcmPlayer | null>(null);
  // Input loudness 0..1, written per 30ms mic frame. A ref, not state: the
  // meter reads it every animation frame without re-rendering the chat.
  const micLevelRef = useRef(0);
  const mutedRef = useRef(false);
  const gateRef = useRef<EchoGate | null>(null);
  const desktopActionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onChatBoundRef = useRef(onChatBound);
  onChatBoundRef.current = onChatBound;
  // Bumped by every cleanup, so a capture still awaiting the mic permission
  // prompt can tell its call has ended and release what it opened.
  const generationRef = useRef(0);

  const applyMuteState = useCallback((nextMuted: boolean, notifyServer: boolean) => {
    const next = Boolean(nextMuted);
    mutedRef.current = next;
    if (next) {
      micLevelRef.current = 0;
    }
    streamRef.current?.getAudioTracks().forEach((t) => {
      t.enabled = !next;
    });
    dispatch({ type: 'muted', muted: next });
    if (notifyServer) {
      clientRef.current?.setMuted(next);
    }
  }, []);

  const cleanup = useCallback(async () => {
    generationRef.current += 1;
    // Detach everything synchronously, before the first await: a start() that
    // runs during the awaits below installs a new call, which this must not touch.
    const worklet = workletRef.current;
    const stream = streamRef.current;
    const input = inputContextRef.current;
    const player = playerRef.current;
    const client = clientRef.current;
    workletRef.current = null;
    streamRef.current = null;
    inputContextRef.current = null;
    playerRef.current = null;
    clientRef.current = null;
    micLevelRef.current = 0;
    mutedRef.current = false;
    reportEchoGate(gateRef, client);
    client?.close();
    worklet?.disconnect();
    stream?.getTracks().forEach((track) => track.stop());
    if (input && input.state !== 'closed') await input.close();
    if (player) await player.close();
  }, []);

  const startCapture = useCallback(async (sampleRate: number) => {
    if (!voiceSupported()) throw new Error('unsupported');
    const generation = generationRef.current;
    const cancelled = () => generation !== generationRef.current;
    const client = clientRef.current;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    if (cancelled()) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    streamRef.current = stream;
    if (mutedRef.current) {
      stream.getAudioTracks().forEach((t) => {
        t.enabled = false;
      });
    }
    // What the browser actually granted: if echoCancellation is false here,
    // Suzent's voice reaches the provider unfiltered (the echo gate is all
    // that stands in the way). Logged server-side for diagnosis.
    const track = stream.getAudioTracks()[0];
    const granted = track?.getSettings?.() ?? {};
    client?.sendInfo({
      event: 'mic',
      echo_cancellation: granted.echoCancellation ?? null,
      noise_suppression: granted.noiseSuppression ?? null,
      auto_gain_control: granted.autoGainControl ?? null,
      sample_rate: granted.sampleRate ?? null,
      device: track?.label ?? '',
    });
    const context = new AudioContext();
    inputContextRef.current = context;
    await context.audioWorklet.addModule(
      new URL('voice-capture-worklet.js', document.baseURI).href
    );
    // cleanup() already released the stream and context it found in the refs.
    if (cancelled()) return;
    const source = context.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(context, 'voice-capture');
    workletRef.current = worklet;
    const resampler = new StreamingLinearResampler(context.sampleRate, sampleRate);
    const gate = new EchoGate();
    gateRef.current = gate;
    worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      // Frames still queued from an ended call must not reach the next one.
      if (cancelled()) return;
      const frame = new Float32Array(event.data);
      if (mutedRef.current) {
        // Stream continuous digital silence while muted (matching EchoGate) so the
        // realtime provider's server-side VAD receives trailing silence immediately
        // if the user mutes right at the end of an utterance.
        frame.fill(0);
        micLevelRef.current = 0;
        const samples = resampler.process(frame);
        if (samples.length) client?.sendAudio(float32ToInt16(samples));
        return;
      }
      // The meter shows what the mic hears, gated or not.
      micLevelRef.current = frameLevel(frame);
      const frameMs = (frame.length / context.sampleRate) * 1000;
      const audible = playerRef.current?.audible() ?? false;
      for (const out of gate.process(frame, frameMs, audible, performance.now())) {
        const samples = resampler.process(out);
        if (samples.length) client?.sendAudio(float32ToInt16(samples));
      }
    };
    source.connect(worklet);
    worklet.connect(context.destination);
    await context.resume();
  }, []);

  const handleMessage = useCallback(
    (message: VoiceServerMessage) => {
      if (message.type === 'ready') {
        const player = new PcmPlayer(message.output_sample_rate);
        player.onPlayingChange = (playing) => {
          // close() of an ended call flushes; that must not reach the next call.
          if (playerRef.current === player) dispatch({ type: 'playback', playing });
        };
        playerRef.current = player;
        dispatch({
          type: 'ready',
          liveCaptions: message.live_captions ?? null,
          working: !!message.working,
        });
        onChatBoundRef.current(message.chat_id);
        const generation = generationRef.current;
        void startCapture(message.input_sample_rate).catch((error: unknown) => {
          // A mic failure from an ended call must not end the one that replaced it.
          if (generation !== generationRef.current) return;
          const denied = error instanceof DOMException && error.name === 'NotAllowedError';
          dispatch({
            type: 'error',
            key: denied ? 'voice.errors.micDenied' : 'voice.errors.micUnavailable',
          });
          void cleanup();
        });
      } else if (message.type === 'state') dispatch({ type: 'state', state: message.state });
      else if (message.type === 'transcript') {
        dispatch({
          type: 'transcript',
          transcript: {
            id: message.id,
            speaker: message.speaker,
            text: message.text,
            final: message.final,
          },
        });
      } else if (message.type === 'working') dispatch({ type: 'working', active: message.active });
      else if (message.type === 'working_step') {
        dispatch({ type: 'working_step', step: message.step ?? null });
      } else if (message.type === 'screen_watch') {
        dispatch({ type: 'screen_watch', enabled: !!message.enabled });
      } else if (message.type === 'desktop_action') {
        const text = (message.summary || '').trim() || null;
        dispatch({ type: 'desktop_action', summary: text });
        if (desktopActionTimerRef.current) clearTimeout(desktopActionTimerRef.current);
        if (text) {
          desktopActionTimerRef.current = setTimeout(() => {
            desktopActionTimerRef.current = null;
            dispatch({ type: 'desktop_action', summary: null });
          }, 3800);
        }
      } else if (message.type === 'voice_control') {
        if (message.action === 'set_muted') {
          applyMuteState(Boolean(message.muted), false);
        } else if (message.action === 'hangup') {
          reportEchoGate(gateRef, clientRef.current);
          clientRef.current?.stop();
          void cleanup();
          dispatch({ type: 'stop' });
        }
      } else if (message.type === 'interrupted') {
        playerRef.current?.flush();
        dispatch({ type: 'interrupted' });
      } else if (message.type === 'error') {
        if (message.message) {
          console.warn('[voice] session error:', message.code, message.message);
        }
        dispatch({ type: 'error', key: errorKey(message.code) });
        void cleanup();
      } else if (message.type === 'closed') {
        void cleanup();
        dispatch({ type: 'closed' });
      }
    },
    [applyMuteState, cleanup, startCapture]
  );

  const start = useCallback(
    (chatId: string | null, projectId: string | null = null) => {
      if (!voiceSupported()) {
        dispatch({ type: 'error', key: 'voice.errors.micUnavailable' });
        return;
      }
      // Voice runs on this computer's backend; it can't follow the app to another.
      if (shownComputer()) {
        dispatch({ type: 'error', key: 'voice.errors.otherComputer' });
        return;
      }
      // cleanup() detaches the old call synchronously; its audio teardown can
      // finish in the background. Starting at once (not after it) means two
      // quick starts can never leave two live clients.
      void cleanup();
      dispatch({ type: 'start' });
      // A stale client from an earlier call must not touch this one.
      const current = () => clientRef.current === client;
      const client: VoiceClient = new VoiceClient({
        onMessage: (message) => {
          if (current()) handleMessage(message);
        },
        onAudio: (audio) => {
          if (current()) playerRef.current?.enqueue(audio);
        },
        onError: () => {
          if (current()) dispatch({ type: 'error', key: 'voice.errors.session_error' });
        },
        onClose: (unexpected) => {
          if (!unexpected || !current()) return;
          // The line dropped: release the mic now, keep the error on screen.
          dispatch({ type: 'error', key: 'voice.errors.session_error' });
          void cleanup();
        },
      });
      clientRef.current = client;
      client.connect(chatId, projectId);
    },
    [cleanup, handleMessage]
  );

  const interrupt = useCallback(() => {
    const played = playerRef.current?.playedMs() ?? 0;
    clientRef.current?.interrupt(played);
    playerRef.current?.flush();
  }, []);

  const toggleScreenWatch = useCallback(() => {
    const next = !state.watchingScreen;
    clientRef.current?.setScreenWatch(next);
  }, [state.watchingScreen]);

  const toggleMute = useCallback(() => {
    applyMuteState(!mutedRef.current, true);
  }, [applyMuteState]);

  const stop = useCallback(() => {
    reportEchoGate(gateRef, clientRef.current);
    clientRef.current?.stop();
    void cleanup();
    dispatch({ type: 'stop' });
  }, [cleanup]);

  useEffect(() => () => void cleanup(), [cleanup]);
  return {
    ...state,
    status: shownStatus(state),
    micLevel: micLevelRef as { readonly current: number },
    active: state.status !== 'idle' && state.status !== 'error',
    supported: voiceSupported() && !shownComputer(),
    /** How voice mode can start without a click; the owner of the session sets it. */
    handsFree: null as HandsFreeState | null,
    start,
    stop,
    interrupt,
    toggleMute,
    toggleScreenWatch,
  };
}

export type VoiceSession = ReturnType<typeof useVoiceSession>;
