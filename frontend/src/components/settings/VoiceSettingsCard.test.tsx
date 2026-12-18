import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { I18nProvider, tForLocale } from '../../i18n';
import { VoiceSettingsCard } from './VoiceSettingsCard';
import { ModelRolesTab } from './ModelRolesTab';
import { realtimeModelVoiceOptions, resetRealtimeForModel } from './speechModels';

it('shows the voice settings link only on the TTS role row', () => {
  const voice = renderToStaticMarkup(
    <I18nProvider>
      <VoiceSettingsCard />
    </I18nProvider>
  );
  expect(voice).toContain('bg-white');
  expect(voice).not.toContain('Choose the API speech model');
  const roles = renderToStaticMarkup(
    <I18nProvider>
      <ModelRolesTab
        roleModels={{ tts: ['old-provider/voice'] }}
        suggestions={{}}
        unregisteredModels={[]}
        onChange={() => {}}
        onOpenVoiceSettings={() => {}}
      />
    </I18nProvider>
  );
  expect(roles.match(/Voice settings/g)).toHaveLength(1);
  expect(roles).toContain('old-provider/voice');
  expect(roles).not.toContain('Choose the API speech model');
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
