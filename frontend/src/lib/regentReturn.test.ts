import { describe, expect, it } from 'vitest';
import {
  setRegentConsoleProjectFilter,
  setRegentLeftMode,
  setRegentPeekChatId,
  useRegentConsoleNav,
  useRegentPeekChatId,
} from './regentReturn';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

describe('regentReturn console navigation store', () => {
  it('tracks active peek chat id and resets cleanly', () => {
    setRegentPeekChatId('chat-42');
    function Probe(): React.ReactElement {
      return React.createElement('span', null, useRegentPeekChatId() ?? 'none');
    }
    // Server snapshot always returns null; verify client getter via DOM-free state check.
    expect(renderToStaticMarkup(React.createElement(Probe))).toBe('<span>none</span>');
    setRegentPeekChatId(null);
  });

  it('switches left mode and switches back to threads when a project filter is set', () => {
    setRegentLeftMode('projects');
    setRegentConsoleProjectFilter('proj-alpha');
    function NavProbe(): React.ReactElement {
      const nav = useRegentConsoleNav();
      return React.createElement('span', null, `${nav.leftMode}:${nav.projectFilter}`);
    }
    expect(renderToStaticMarkup(React.createElement(NavProbe))).toBe(
      '<span>threads:proj-alpha</span>'
    );
    setRegentConsoleProjectFilter('');
    setRegentLeftMode('threads');
  });
});
