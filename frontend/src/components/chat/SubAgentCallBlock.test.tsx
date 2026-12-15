import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { SubAgentCallBlock } from './SubAgentCallBlock';

vi.mock('../../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock('../../hooks/useSubAgentStatus', () => ({
  useSubAgentStatus: () => ({ taskStates: {} }),
  watchSubAgentTask: () => () => {},
}));
vi.mock('../../hooks/useSubAgentActivity', () => ({ useSubAgentActivity: () => [] }));

const OPEN_LABEL = 'aria-label="subAgents.openChat"';

describe('SubAgentCallBlock', () => {
  it('shows the open-sub-chat entry on the collapsed card once the task is known', () => {
    const html = renderToStaticMarkup(
      <SubAgentCallBlock
        taskId="task-1"
        description="Check the docs"
        status="completed"
        onOpenSidebar={() => {}}
      />
    );

    expect(html).toContain(OPEN_LABEL);
  });

  it('leaves the entry out while the child task is not known yet', () => {
    const html = renderToStaticMarkup(
      <SubAgentCallBlock description="Check the docs" status="running" onOpenSidebar={() => {}} />
    );

    expect(html).not.toContain(OPEN_LABEL);
  });
});
