import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChatInputPanel } from './ChatInputPanel';
import type {
  HandsFreeState,
  VoiceSession,
  VoiceSessionStatus,
  VoiceTranscript,
} from '../hooks/useVoiceSession';
import type { ChatConfig } from '../types/api';

vi.mock('../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock('../hooks/useAcpAgents', () => ({ useAcpAgents: () => [] }));
vi.mock('../hooks/useSlashCommands', () => ({
  useSlashCommands: () => [],
  useKnownCommands: () => [],
  usePreloadCommands: () => undefined,
}));
// Expose the props the composer hands the editor; the real one needs a DOM.
vi.mock('./chat/MentionTextArea', () => ({
  MentionTextArea: React.forwardRef<
    unknown,
    { value: string; disabled?: boolean; placeholder?: string; dictationPreview?: string }
  >(({ value, disabled, placeholder, dictationPreview }, _ref) => (
    <div
      data-testid="editor"
      data-value={value}
      data-dictation-preview={dictationPreview}
      data-disabled={String(Boolean(disabled))}
      data-placeholder={placeholder}
    />
  )),
}));

const dictationState = vi.hoisted(() => ({
  status: 'idle' as 'idle' | 'recording' | 'transcribing',
  errorKey: null as string | null,
  liveText: '',
  supported: true,
}));
vi.mock('../hooks/useDictation', () => ({
  useDictation: () => ({
    ...dictationState,
    startedAt: dictationState.status === 'recording' ? 0 : null,
    micLevel: { current: 0 },
    dismissError: () => {},
    start: async () => {},
    finish: async () => {},
    cancel: () => {},
  }),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  Object.assign(dictationState, {
    status: 'idle',
    errorKey: null,
    liveText: '',
    supported: true,
  });
});

const makeVoice = (
  status: VoiceSessionStatus,
  extra: Partial<VoiceSession> = {}
): VoiceSession => ({
  status,
  active: status !== 'idle' && status !== 'error',
  transcripts: [],
  working: false,
  watchingScreen: false,
  muted: false,
  desktopAction: null,
  liveCaptions: null,
  errorKey: null,
  playing: false,
  supported: true,
  micLevel: { current: 0 },
  handsFree: null,
  start: () => {},
  stop: () => {},
  interrupt: () => {},
  toggleMute: () => {},
  toggleScreenWatch: () => {},
  ...extra,
});

const line = (
  id: string,
  speaker: VoiceTranscript['speaker'],
  text: string,
  final = true
): VoiceTranscript => ({ id, speaker, text, final });

const render = (voice: VoiceSession, input = 'typed draft'): string => {
  vi.stubGlobal('navigator', { userAgent: '', platform: '' });
  return renderToStaticMarkup(
    <ChatInputPanel
      currentChatId="regular"
      input={input}
      setInput={() => {}}
      selectedFiles={[]}
      handleFileSelect={() => {}}
      removeFile={() => {}}
      send={() => {}}
      config={{ model: 'test-model', permission_mode: 'auto' } as ChatConfig}
      setConfig={() => {}}
      fileInputRef={React.createRef<HTMLInputElement>()}
      textareaRef={React.createRef<HTMLTextAreaElement>()}
      backendConfig={null}
      configReady
      streamingForCurrentChat={false}
      voice={voice}
    />
  );
};

// Tailwind's `disabled:` classes also contain the word, so match the attribute.
const DISABLED = /\sdisabled=""/;

const button = (html: string, label: string): string => {
  const match = new RegExp(`<button[^>]*(?:title|aria-label)="${label}"[^>]*>`).exec(html);
  if (!match) throw new Error(`button not found: ${label}`);
  return match[0];
};

describe('composer with voice mode', () => {
  it('shows the voice button when input is empty and switches to send when text is entered', () => {
    const emptyHtml = render(makeVoice('idle'), '');
    expect(emptyHtml).not.toContain('voice.states.');
    expect(button(emptyHtml, 'voice.micButton')).not.toMatch(DISABLED);
    expect(emptyHtml).not.toContain('chatInput.sendMessage');

    const typedHtml = render(makeVoice('idle'), 'typed draft');
    expect(button(typedHtml, 'chatInput.sendMessage')).not.toMatch(DISABLED);
    expect(typedHtml).not.toMatch(/<button[^>]*aria-label="voice\.micButton"/);
  });

  it.each<VoiceSessionStatus>(['connecting', 'listening', 'user_speaking', 'thinking', 'speaking'])(
    'keeps the composer usable while %s',
    (status) => {
      const html = render(makeVoice(status));
      expect(html).toContain('data-value="typed draft"');
      expect(html).toContain('data-disabled="false"');
      expect(button(html, 'chatInput.sendMessage')).not.toMatch(DISABLED);
      expect(button(html, 'chatInput.addMenu')).not.toMatch(DISABLED);
      // State is shown exactly once, in the voice bar.
      expect(html.split(`voice.states.${status}`).length - 1).toBe(1);
    }
  );

  it('captions the latest line from each speaker, not the whole call', () => {
    const html = render(
      makeVoice('listening', {
        transcripts: [
          line('s:1', 'user', 'old question'),
          line('s:2', 'assistant', 'old answer'),
          line('s:3', 'user', '今天天气怎么样', false),
          line('s:4', 'assistant', '我来查一下'),
        ],
      })
    );
    expect(html).toContain('今天天气怎么样');
    expect(html).toContain('我来查一下');
    expect(html).not.toContain('old question');
    expect(html).not.toContain('old answer');
  });

  it('says when a model only captions after the user stops', () => {
    const html = render(makeVoice('user_speaking', { liveCaptions: false }));
    expect(html).toContain('voice.captionsAfterSpeech');
    const live = render(makeVoice('user_speaking', { liveCaptions: true }));
    expect(live).not.toContain('voice.captionsAfterSpeech');
  });

  it('shows when Suzent is working and offers stop-speaking only while speaking', () => {
    const workingHtml = render(
      makeVoice('listening', { working: true, workingStep: 'memory_search' })
    );
    expect(workingHtml).toContain('voice.working');
    expect(workingHtml).toContain('memory_search');
    expect(workingHtml).toContain('data-testid="voice-activity-strip"');
    expect(render(makeVoice('listening'))).not.toContain('voice.stopSpeaking');
    expect(render(makeVoice('speaking'))).toContain('voice.stopSpeaking');
  });

  it('merges screen-watch state into the toggle button without duplicate header bricks', () => {
    const watchingHtml = render(makeVoice('speaking', { working: true, watchingScreen: true }));
    expect(watchingHtml).toContain('voice.screenBadge');
    expect(watchingHtml).not.toContain('voice.watchingScreen');
    expect(button(watchingHtml, 'voice.stopWatchingScreen')).toContain('aria-pressed="true"');
  });

  it('offers exactly one way to end a live call: the bar, not the mic button', () => {
    const html = render(makeVoice('listening'), '');
    expect(html.split('aria-label="voice.end"').length - 1).toBe(1);
    expect(html).not.toMatch(/<button[^>]*aria-label="voice\.micButton"/);
    expect(button(html, 'chatInput.sendMessage')).toMatch(DISABLED);
  });

  it('shows hands-free starts in the placeholder and problems in the footer', () => {
    const handsFree = (extra: Partial<HandsFreeState>): HandsFreeState => ({
      wake: 'listening',
      wakeProblem: null,
      phrase: '你好 Suzent',
      hotkey: '',
      ...extra,
    });
    expect(render(makeVoice('idle'), '')).not.toContain('data-testid="wake-');
    expect(button(render(makeVoice('idle'), ''), 'voice.micButton')).toContain(
      'title="voice.micButton"'
    );

    const listening = render(makeVoice('idle', { handsFree: handsFree({}) }), '');
    expect(listening).toContain('data-placeholder="chatInput.placeholderWake"');
    expect(listening).toContain('voice.wake.sayPhrase');
    expect(listening).not.toContain('data-testid="wake-');

    const broken = render(
      makeVoice('idle', {
        handsFree: handsFree({ wake: 'error', wakeProblem: { key: 'voice.wake.errors.mic' } }),
      }),
      ''
    );
    expect(broken).toContain('data-testid="wake-problem"');
    expect(broken).toContain('data-placeholder="chatInput.placeholderReady"');
    expect(broken).toContain('voice.wake.notListening');
    expect(broken).not.toContain('voice.wake.sayPhrase');

    const shortcut = render(
      makeVoice('idle', { handsFree: handsFree({ wake: 'off', hotkey: 'Alt+Space' }) }),
      ''
    );
    expect(shortcut).toContain('voice.shortcut.hint');
    expect(shortcut).not.toContain('data-testid="wake-');
  });

  it('draws the mic meter once the mic is live, not while connecting', () => {
    const bars = (html: string) => html.split('w-[2px] origin-center').length - 1;
    expect(bars(render(makeVoice('listening')))).toBe(8);
    expect(bars(render(makeVoice('connecting')))).toBe(0);
  });

  it('renders the bar outside the editor box its placeholder overlays cover', () => {
    const html = render(makeVoice('listening'), '');
    const bar = html.indexOf('voice.states.listening');
    const editorBox = html.indexOf('<div class="relative"><div data-testid="editor"');
    expect(bar).toBeGreaterThan(-1);
    expect(editorBox).toBeGreaterThan(bar);
  });

  it('shows the error in the bar and hands the mic back when input is empty', () => {
    const html = render(makeVoice('error', { errorKey: 'voice.errors.no_api_key' }), '');
    expect(html).toContain('voice.errors.no_api_key');
    expect(html).toContain('data-disabled="false"');
    expect(button(html, 'voice.micButton')).not.toMatch(DISABLED);
  });

  it('replaces native voice and duplicate permission controls on external ACP sessions', () => {
    vi.stubGlobal('navigator', { userAgent: '', platform: '' });
    const html = renderToStaticMarkup(
      <ChatInputPanel
        currentChatId="acp-chat-1"
        input=""
        setInput={() => {}}
        selectedFiles={[]}
        handleFileSelect={() => {}}
        removeFile={() => {}}
        send={() => {}}
        config={
          {
            runtime: 'acp',
            acp_agent_id: 'codex',
            acp_cwd: 'D:\\workspace\\suzent',
            permission_mode: 'auto',
            acp_config_options: [
              {
                id: 'mode',
                name: 'Mode',
                category: 'mode',
                type: 'select',
                currentValue: 'auto_review',
                options: [
                  { value: 'auto_review', name: 'Auto review' },
                  { value: 'full_access', name: 'Full Access' },
                ],
              },
              {
                id: 'model',
                name: 'Model',
                category: 'model',
                type: 'select',
                currentValue: 'gpt-6.2-astra',
                options: [
                  { value: 'gpt-6.2-astra', name: '6.2 Astra' },
                  { value: 'gpt-5.3-codex', name: '5.3 Codex' },
                ],
              },
            ],
          } as ChatConfig
        }
        setConfig={() => {}}
        fileInputRef={React.createRef<HTMLInputElement>()}
        textareaRef={React.createRef<HTMLTextAreaElement>()}
        backendConfig={null}
        configReady
        streamingForCurrentChat={false}
        voice={makeVoice('idle', {
          handsFree: {
            wake: 'listening',
            phrase: '你好 Suzent',
            hotkey: '',
            wakeProblem: null,
          } as HandsFreeState,
        })}
      />
    );

    expect(html).toContain('data-placeholder="chatInput.placeholderReady"');
    expect(html).not.toContain('chatInput.placeholderWake');
    expect(html).not.toMatch(/<button[^>]*aria-label="voice\.micButton"/);
    expect(button(html, 'chatInput.sendMessage')).toMatch(DISABLED);
    expect(html).not.toContain('chatWindow.permissionModeInputLabels');
    expect(html).toContain('Auto review');
    expect(html).toContain('6.2 Astra');

    // When an ACP agent advertises no mode option of its own, Suzent's native
    // permissionMode fallback stays accessible so ACPPermissionBroker can still
    // be switched between human review and auto-approve.
    const draftHtml = renderToStaticMarkup(
      <ChatInputPanel
        currentChatId={null}
        input=""
        setInput={() => {}}
        selectedFiles={[]}
        handleFileSelect={() => {}}
        removeFile={() => {}}
        send={() => {}}
        config={
          {
            runtime: 'acp',
            acp_agent_id: 'codex',
            permission_mode: 'auto',
          } as ChatConfig
        }
        setConfig={() => {}}
        fileInputRef={React.createRef<HTMLInputElement>()}
        textareaRef={React.createRef<HTMLTextAreaElement>()}
        backendConfig={null}
        configReady
        streamingForCurrentChat={false}
        voice={makeVoice('idle')}
      />
    );
    expect(draftHtml).toContain('chatWindow.permissionModeInputLabels');
  });
});

describe('dictation beside voice mode', () => {
  it('offers dictation and voice mode as two buttons on an empty composer', () => {
    const html = render(makeVoice('idle'), '');
    expect(button(html, 'voice.dictation.button')).not.toMatch(DISABLED);
    expect(button(html, 'voice.micButton')).not.toMatch(DISABLED);
    expect(html).not.toContain('dictation-bar');
  });

  it('keeps dictation next to send once there is text', () => {
    const html = render(makeVoice('idle'), 'typed draft');
    expect(button(html, 'voice.dictation.button')).not.toMatch(DISABLED);
    expect(button(html, 'chatInput.sendMessage')).not.toMatch(DISABLED);
  });

  it('replaces voice mode with an active send button while recording without adding bars or timers', () => {
    dictationState.status = 'recording';
    const html = render(makeVoice('idle'), '');
    expect(html).not.toContain('dictation-bar');
    expect(html).not.toContain('dictation-status');
    expect(html).not.toContain('voice.dictation.cancel');
    expect(html).not.toContain('voice.micButton');
    expect(html).toContain('data-testid="dictation-button-meter"');
    expect(html).toContain('voice.dictation.recording');
    expect(html).toContain('data-placeholder="voice.dictation.placeholderRecording"');
    expect(button(html, 'voice.dictation.done')).not.toMatch(DISABLED);
    expect(button(html, 'chatInput.sendMessage')).not.toMatch(DISABLED);
    expect(html.match(/aria-label="voice\.dictation\.done"/g)).toHaveLength(1);
  });

  it('keeps the send button disabled and shows a spinner while transcribing', () => {
    dictationState.status = 'transcribing';
    const html = render(makeVoice('idle'), '');
    expect(html).not.toContain('dictation-bar');
    expect(html).not.toContain('voice.micButton');
    expect(html).toContain('data-placeholder="voice.dictation.transcribing"');
    const transcribeBtn = button(html, 'voice.dictation.transcribing');
    expect(transcribeBtn).toMatch(DISABLED);
    expect(transcribeBtn).toContain('aria-busy="true"');
    expect(button(html, 'chatInput.sendMessage')).toMatch(DISABLED);
  });

  it('shows the words heard so far inline in the editor', () => {
    dictationState.status = 'recording';
    dictationState.liveText = '今天天气不错';
    const html = render(makeVoice('idle'), '');
    expect(html).toContain('data-testid="dictation-live-text"');
    expect(html).toContain('data-dictation-preview="今天天气不错"');
    expect(html).toContain('data-value=""');
  });

  it('previews words after the draft and allows sending directly to finish and submit', () => {
    dictationState.status = 'recording';
    dictationState.liveText = 'there';
    const html = render(makeVoice('idle'), 'Hello');
    expect(html).toContain('data-value="Hello"');
    expect(html).toContain('data-dictation-preview=" there"');
    expect(button(html, 'chatInput.sendMessage')).not.toMatch(DISABLED);
  });

  it('hides dictation during a call and shows its errors under the composer', () => {
    expect(render(makeVoice('listening'))).not.toContain('voice.dictation.button');
    dictationState.errorKey = 'voice.dictation.errors.no_model';
    expect(render(makeVoice('idle'))).toContain('data-testid="dictation-error"');
  });
});
