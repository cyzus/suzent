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
  it('renders progressive monochrome thinking icons across effort states without bare status text', () => {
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
    expect(autoHtml).toContain('data-thinking-effort="auto"');
    expect(autoHtml).toContain('data-thinking-icon="auto"');
    expect(autoHtml).toContain('max-w-full min-w-0 overflow-hidden');

    const offHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="gemini/gemini-4-argon"
        models={['gemini/gemini-4-argon']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="off"
        onThinkingChange={() => {}}
        modelThinkingSupport={{ 'gemini/gemini-4-argon': 'effort' }}
        acpModelOption={null}
        acpEffortOption={null}
        acpSecondaryOptions={[]}
        onAcpConfigOptionChange={() => {}}
        onSelectModel={() => {}}
        onSelectAcpAgent={() => {}}
      />
    );
    expect(offHtml).toContain('gemini-4-argon');
    expect(offHtml).toContain('data-thinking-effort="off"');
    expect(offHtml).toContain('data-thinking-icon="off"');
    expect(offHtml).toContain(
      '<span class="sr-only">chatInput.thinkingTitle: chatInput.thinkingValues.off</span>'
    );

    const xhighHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel="anthropic/claude-opus-4-7"
        models={['anthropic/claude-opus-4-7']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
        thinkingEffort="xhigh"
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
    expect(xhighHtml).toContain('claude-opus-4-7');
    expect(xhighHtml).toContain('data-thinking-effort="xhigh"');
    expect(xhighHtml).toContain('data-thinking-icon="xhigh"');
    expect(xhighHtml).toContain('thinking-xhigh-spark');
  });

  it('hides thinking icon for models without thinking support and maps toggle models to icon variants', () => {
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
    expect(noneHtml).not.toContain('data-thinking-icon=');

    const unselectedHtml = renderToStaticMarkup(
      <ComposerEnginePicker
        isAcpRuntime={false}
        currentModel=""
        models={['gemini/gemini-4-neon']}
        starredModels={[]}
        acpAgents={baseAcpAgents}
        canChooseRuntime={true}
        isExistingChat={false}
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
    expect(unselectedHtml).not.toContain('data-thinking-icon=');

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
    expect(toggleHtml).toContain('data-thinking-effort="medium"');
    expect(toggleHtml).toContain('data-thinking-icon="on"');
    expect(toggleHtml).toContain(
      '<span class="sr-only">chatInput.thinkingTitle: chatInput.thinkingToggleOn</span>'
    );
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
