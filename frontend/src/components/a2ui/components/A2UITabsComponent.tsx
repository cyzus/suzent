import React, { useId, useMemo, useState } from 'react';
import type { A2UIComponent, A2UITabs } from '../../../types/a2ui';
import { BrutalSegmentedTabs, type BrutalSegmentedTab } from '../../BrutalSegmentedTabs';

interface Props {
  component: A2UITabs;
  depth: number;
  onAction: (action: string, context: Record<string, unknown>) => void;
  renderChild: (child: A2UIComponent, depth: number) => React.ReactNode;
}

function tabKey(tab: A2UITabs['tabs'][number], index: number): string {
  const id = tab.id?.trim();
  return id ? id : `tab-${index}`;
}

function resolveInitialTab(component: A2UITabs): string {
  const tabs = component.tabs ?? [];
  if (tabs.length === 0) return '';
  const target = component.default_tab?.trim();
  if (target) {
    const byId = tabs.findIndex((t, i) => tabKey(t, i) === target);
    if (byId >= 0) return tabKey(tabs[byId], byId);
    const byLabel = tabs.findIndex((t) => t.label.trim().toLowerCase() === target.toLowerCase());
    if (byLabel >= 0) return tabKey(tabs[byLabel], byLabel);
  }
  return tabKey(tabs[0], 0);
}

export const A2UITabsComponent: React.FC<Props> = ({ component, depth, renderChild }) => {
  const baseId = useId();
  const tabs = useMemo(() => component.tabs ?? [], [component.tabs]);
  const [activeId, setActiveId] = useState<string>(() => resolveInitialTab(component));

  const segmentedTabs = useMemo<ReadonlyArray<BrutalSegmentedTab<string>>>(
    () =>
      tabs.map((tab, i) => {
        const key = tabKey(tab, i);
        return {
          id: key,
          label: tab.label,
          controlsId: `${baseId}-panel-${key}`,
        };
      }),
    [tabs, baseId]
  );

  if (tabs.length === 0) return null;

  const activeIndex = Math.max(
    0,
    tabs.findIndex((tab, i) => tabKey(tab, i) === activeId)
  );
  const resolvedActiveId = tabKey(tabs[activeIndex], activeIndex);
  const activeTab = tabs[activeIndex];
  const children = activeTab.children ?? [];

  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto scrollbar-thin">
        <BrutalSegmentedTabs
          tabs={segmentedTabs}
          value={resolvedActiveId}
          onChange={setActiveId}
          size="sm"
          className="w-fit max-w-full"
        />
      </div>
      <div
        id={`${baseId}-panel-${resolvedActiveId}`}
        role="tabpanel"
        className="flex flex-col gap-3"
      >
        {children.length > 0 ? (
          children.map((child, i) => (
            <React.Fragment key={i}>{renderChild(child, depth + 1)}</React.Fragment>
          ))
        ) : (
          <span className="text-xs text-neutral-400 dark:text-neutral-500 italic">—</span>
        )}
      </div>
    </div>
  );
};
