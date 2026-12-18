/** Built-in voice suggestions; custom deployments keep an explicit ID override. */
export interface SpeechModelOptions {
  voices: string[];
  formats: string[];
  speed: boolean;
  instructions: boolean;
}

export interface RealtimeModelVoiceOptions {
  provider: string;
  voices: string[];
  speed: boolean;
  customVoiceExample: string;
}

const formats = ['auto', 'mp3', 'wav', 'opus', 'aac', 'flac'];
// https://ai.google.dev/gemini-api/docs/speech-generation#voice-options
export const GEMINI_VOICES = [
  'Zephyr',
  'Puck',
  'Charon',
  'Kore',
  'Fenrir',
  'Leda',
  'Orus',
  'Aoede',
  'Callirrhoe',
  'Autonoe',
  'Enceladus',
  'Iapetus',
  'Umbriel',
  'Algieba',
  'Despina',
  'Erinome',
  'Algenib',
  'Rasalgethi',
  'Laomedeia',
  'Achernar',
  'Alnilam',
  'Schedar',
  'Gacrux',
  'Pulcherrima',
  'Achird',
  'Zubenelgenubi',
  'Vindemiatrix',
  'Sadachbia',
  'Sadaltager',
  'Sulafat',
];
// https://developers.openai.com/api/docs/guides/text-to-speech
const legacyVoices = ['alloy', 'echo', 'fable', 'onyx', 'nova', 'shimmer'];
// OpenAI Realtime GA built-in voices (marin & cedar recommended first).
const openaiRealtimeVoices = [
  'marin',
  'cedar',
  'alloy',
  'ash',
  'ballad',
  'coral',
  'echo',
  'sage',
  'shimmer',
  'verse',
];
// xAI Grok Voice API built-in voices.
const xaiRealtimeVoices = ['Ara', 'Eve', 'Rex', 'Sal', 'Leo'];
// DashScope Qwen-Omni Realtime built-in voices.
const dashscopeRealtimeVoices = ['Cherry', 'Serena', 'Ethan', 'Chelsie'];

export function speechModelOptions(model: string): SpeechModelOptions {
  const [provider, ...parts] = model.split('/');
  const name = parts.join('/');
  if (
    (provider === 'gemini' || provider === 'vertex_ai') &&
    name.startsWith('gemini-') &&
    name.includes('tts')
  )
    return { voices: GEMINI_VOICES, formats: ['auto', 'wav'], speed: false, instructions: true };
  if (provider === 'openai' && (name === 'tts-1' || name === 'tts-1-hd'))
    return { voices: legacyVoices, formats, speed: true, instructions: false };
  if (provider === 'openai' && name.startsWith('gpt-4o-mini-tts'))
    return {
      voices: [...legacyVoices, 'ash', 'ballad', 'coral', 'sage', 'verse', 'marin', 'cedar'],
      formats,
      speed: true,
      instructions: true,
    };
  return { voices: [], formats, speed: true, instructions: true };
}

export function realtimeModelVoiceOptions(model: string): RealtimeModelVoiceOptions {
  const provider = model.split('/')[0] || '';
  if (provider === 'gemini' || provider === 'vertex_ai') {
    return {
      provider: 'gemini',
      voices: GEMINI_VOICES,
      speed: false,
      customVoiceExample: 'Aoede',
    };
  }
  if (provider === 'openai') {
    return {
      provider: 'openai',
      voices: openaiRealtimeVoices,
      speed: true,
      customVoiceExample: 'voice_1234',
    };
  }
  if (provider === 'xai') {
    return {
      provider: 'xai',
      voices: xaiRealtimeVoices,
      speed: false,
      customVoiceExample: 'Eve',
    };
  }
  if (provider === 'dashscope') {
    return {
      provider: 'dashscope',
      voices: dashscopeRealtimeVoices,
      speed: false,
      customVoiceExample: 'Ethan',
    };
  }
  return {
    provider,
    voices: [],
    speed: false,
    customVoiceExample: '',
  };
}

export function resetSpeechForModel<
  T extends { voice: string; response_format: string; speed: number; instructions: string },
>(settings: T, model: string): T {
  const options = speechModelOptions(model);
  return {
    ...settings,
    voice: '',
    response_format: options.formats.includes(settings.response_format)
      ? settings.response_format
      : 'auto',
    speed: options.speed ? settings.speed : 1,
    instructions: options.instructions ? settings.instructions : '',
  };
}

export function resetRealtimeForModel<
  T extends { realtime_voice: string; realtime_speed?: number },
>(settings: T, prevEffectiveModel: string, nextEffectiveModel: string): T {
  const prevOptions = realtimeModelVoiceOptions(prevEffectiveModel);
  const nextOptions = realtimeModelVoiceOptions(nextEffectiveModel);
  const sameProvider =
    Boolean(prevOptions.provider) && prevOptions.provider === nextOptions.provider;
  const keepVoice =
    sameProvider ||
    (Boolean(settings.realtime_voice) && nextOptions.voices.includes(settings.realtime_voice));
  return {
    ...settings,
    realtime_voice: keepVoice ? settings.realtime_voice : '',
    realtime_speed: nextOptions.speed ? (settings.realtime_speed ?? 1) : 1,
  };
}
