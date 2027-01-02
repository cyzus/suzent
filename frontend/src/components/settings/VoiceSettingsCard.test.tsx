import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { I18nProvider, tForLocale } from '../../i18n';
import { editableVoiceSettings, VoiceSettingsCard } from './VoiceSettingsCard';
import { ModelRolesTab } from './ModelRolesTab';
import { realtimeModelVoiceOptions, resetRealtimeForModel } from './speechModels';

it('keeps all three voice tabs available without a local engine and removes voice roles', () => {
  const voice = renderToStaticMarkup(
    <I18nProvider>
      <VoiceSettingsCard />
    </I18nProvider>
  );
  expect(voice).toContain('data-tab="tts"');
  expect(voice).toContain('data-tab="realtime"');
  expect(voice).toContain('data-tab="dictation"');
  expect(voice).not.toContain('Choose the API speech model');
  const roles = renderToStaticMarkup(
    <I18nProvider>
      <ModelRolesTab
        roleModels={{ tts: ['old-provider/voice'], transcription: ['p/stt'] }}
        suggestions={{}}
        unregisteredModels={[]}
        onChange={() => {}}
      />
    </I18nProvider>
  );
  expect(roles).not.toContain('role-editor-transcription');
  expect(roles).not.toContain('old-provider/voice');
  expect(roles).not.toContain('Choose the API speech model');
});

it('keeps dictation settings reachable when a saved language needs recovery', () => {
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => (key === 'suzent.dictation.language' ? 'zh-Hans' : null),
  });
  try {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <VoiceSettingsCard />
      </I18nProvider>
    );
    expect(html).toContain('data-tab="dictation"');
  } finally {
    vi.unstubAllGlobals();
  }
});

it('keeps only editable voice settings when switching realtime models', () => {
  const preferences = {
    realtime_language: 'zh-CN',
    wake_word: true,
    wake_phrases: ['Hey Suzent'],
    wake_sensitivity: 0.7,
    voice_hotkey: 'Alt+Space',
  };
  const loaded = {
    ...preferences,
    realtime_model: 'gemini/gemini-3.8-live',
    dictation_model: 'openai/whisper-1',
    dictation_live: false,
  };
  const next = { ...editableVoiceSettings(loaded), realtime_model: 'openai/gpt-realtime' };
  expect(next).toMatchObject(preferences);
  expect(next).not.toHaveProperty('dictation_model');
  expect(next).not.toHaveProperty('dictation_live');
});

it('exposes built-in realtime voice presets per provider', () => {
  const gemini = realtimeModelVoiceOptions('gemini/gemini-3.8-live');
  expect(gemini.provider).toBe('gemini');
  expect(gemini.voices).toContain('Aoede');
  expect(gemini.voices).toContain('Puck');
  expect(gemini.voices).toHaveLength(30);
  expect(gemini.speed).toBe(false);

  const openai = realtimeModelVoiceOptions('openai/gpt-realtime');
  expect(openai.provider).toBe('openai');
  expect(openai.voices).toContain('marin');
  expect(openai.voices).toContain('cedar');
  expect(openai.voices).toContain('alloy');
  expect(openai.speed).toBe(true);
  expect(openai.customVoiceExample).toBe('voice_1234');

  const xai = realtimeModelVoiceOptions('xai/grok-voice-latest');
  expect(xai.voices).toEqual(['Ara', 'Eve', 'Rex', 'Sal', 'Leo']);

  const dashscope = realtimeModelVoiceOptions('dashscope/qwen3.5-omni-flash-realtime');
  expect(dashscope.voices).toEqual(['Cherry', 'Serena', 'Ethan', 'Chelsie']);
});

it('preserves realtime voice within a provider and resets incompatible voices across providers', () => {
  const sameProvider = resetRealtimeForModel(
    { realtime_voice: 'Aoede', realtime_speed: 1 },
    'gemini/gemini-3.8-live',
    'gemini/gemini-4-live'
  );
  expect(sameProvider.realtime_voice).toBe('Aoede');

  const crossProvider = resetRealtimeForModel(
    { realtime_voice: 'Aoede', realtime_speed: 1 },
    'gemini/gemini-3.8-live',
    'openai/gpt-realtime'
  );
  expect(crossProvider.realtime_voice).toBe('');

  const leaveOpenAI = resetRealtimeForModel(
    { realtime_voice: 'marin', realtime_speed: 1.3 },
    'openai/gpt-realtime',
    'gemini/gemini-3.8-live'
  );
  expect(leaveOpenAI.realtime_voice).toBe('');
  expect(leaveOpenAI.realtime_speed).toBe(1);
});

it('resolves voice customization i18n keys in both English and Simplified Chinese', () => {
  const keys = [
    'voice.dictation.tab',
    'voice.dictation.confirmRemove',
    'voice.dictation.use',
    'voice.dictation.noServer',
    'voice.dictation.needPack',
    'voice.settings.providerDefault',
    'voice.settings.customVoicePlaceholder',
    'voice.settings.searchVoices',
    'voice.settings.instructions',
    'voice.settings.instructionsPlaceholder',
    'voice.settings.speed',
    'voice.settings.preview',
    'voice.settings.previewing',
    'voice.settings.stopPreview',
    'voice.settings.previewFailed',
    'speech.previewSample',
  ];
  for (const locale of ['en', 'zh-CN'] as const) {
    for (const key of keys) {
      expect(tForLocale(locale, key)).not.toBe(key);
    }
    expect(
      tForLocale(locale, 'voice.settings.customVoiceExample', { example: 'voice_1234' })
    ).toContain('voice_1234');
  }
});
