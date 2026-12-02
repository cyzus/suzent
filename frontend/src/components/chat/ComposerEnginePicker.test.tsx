import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { ComposerEnginePicker } from './ComposerEnginePicker';
import type { AcpAgentDescriptor, AcpSessionConfigOption } from '../../types/api';

vi.mock('../../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));

const baseAcpAgents: AcpAgentDescriptor[] = [
  { id: 'claude-code', name: 'Claude Code', status: 'ready' },
  { id: 'codex', name: 'Codex', status: 'ready' },
];

const acpModelOpt: AcpSessionConfigOption = {
  id: 'model',
  name: 'Model',
  category: 'model',
  type: 'select',
  currentValue: 'opus-5.5',
  options: [
    { value: 'opus-5.5', name: 'Opus 5.5' },
    { value: 'sonnet-5', name: 'Sonnet 5' },
  ],
};

const acpEffortOpt: AcpSessionConfigOption = {
  id: 'thought_level',
  name: 'Effort',
  category: 'thought_level',
  type: 'select',
  currentValue: 'high',
  options: [
    { value: 'medium', name: 'Medium' },
    { value: 'high', name: 'High' },
  ],
};

const acpFastOpt: AcpSessionConfigOption = {
  id: 'fast_mode',
  name: 'Fast Mode',
  type: 'select',
  currentValue: 'on',
  options: [
    { value: 'off', name: 'Off' },
    { value: 'on', name: 'On' },
  ],
};

describe('ComposerEnginePicker', () => {
  it('renders a clean model trigger when thinking is auto and adds a compact chip only when non-default', () => {
    const autoHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="gemini/gemini-4-neon"
        models={['gemini/gemini-4-neon', 'anthropic/claude-opus-4-7']}
        starredModels={['gemini/gemini-4-neon']}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="auto"
        onThinkingChange={() => {}}
        modelThinkingSupport={{ 'gemini/gemini-4-neon': 'effort' }}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(autoHtml).toContain('gemini-4-neon');
    expect(autoHtml).not.toContain('chatInput.thinkingValues.high');
    expect(autoHtml).toContain('data-thinking-effort="auto"');

    const highHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="anthropic/claude-opus-4-7"
        models={['anthropic/claude-opus-4-7']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="high"
        onThinkingChange={() => {}}
        modelThinkingSupport={{ 'anthropic/claude-opus-4-7': 'effort' }}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(highHtml).toContain('claude-opus-4-7');
    expect(highHtml).toContain('chatInput.thinkingValues.high');
    expect(highHtml).toContain('data-thinking-effort="high"');
  });

  it('hides thinking badge for models without thinking support and simplifies toggle models', () => {
    const noneHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="openai/gpt-4o"
        models={['openai/gpt-4o']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="high"
        onThinkingChange={() => {}}
        modelThinkingSupport={{ 'openai/gpt-4o': 'none' }}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(noneHtml).toContain('gpt-4o');
    expect(noneHtml).toContain('data-thinking-support="none"');
    expect(noneHtml).not.toContain('chatInput.thinkingValues.high');

    const toggleHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="vllm/qwen3-32b"
        models={['vllm/qwen3-32b']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="xhigh"
        onThinkingChange={() => {}}
        modelThinkingSupport={{ 'vllm/qwen3-32b': 'toggle' }}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(toggleHtml).toContain('qwen3-32b');
    expect(toggleHtml).toContain('chatInput.thinkingToggleOn');
    expect(toggleHtml).toContain('data-thinking-effort="medium"');
  });

  it('shows ACP active model and non-default effort/secondary chips, keeping trigger interactive when ACP options exist', () => {
    const acpHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={true}
        acpAgentId="claude-code"
        acpAgentName="Claude Code"
        models={[]}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={false}
        isExistingChat={true}
        thinkingEffort="auto"
        onThinkingChange={() => {}}
        acpModelOption={acpModelOpt}
        acpEffortOption={acpEffortOpt}
        acpSecondaryOptions={[acpFastOpt]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(acpHtml).toContain('Opus 5.5');
    expect(acpHtml).toContain('High · Fast');
    expect(acpHtml).not.toMatch(/<button[^>]*\sdisabled=""/);

    // Locked ACP session without any ACP config options disables the trigger cleanly.
    const lockedEmptyHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={true}
        acpAgentId="codex"
        acpAgentName="Codex"
        models={[]}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={false}
        isExistingChat={true}
        thinkingEffort="auto"
        onThinkingChange={() => {}}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(lockedEmptyHtml).toContain('Codex');
    expect(lockedEmptyHtml).toMatch(/<button[^>]*\sdisabled=""/);
  });
});
