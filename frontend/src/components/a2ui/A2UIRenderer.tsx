/**
 * A2UIRenderer — recursively renders A2UIComponent trees.
 *
 * Dispatches on component.type and passes onAction down to interactive leaf nodes.
 * Container components (Card, Stack, Columns) recursively render their children.
 */

import React from 'react';
import type { A2UIComponent } from '../../types/a2ui';
import { A2UITextComponent } from './components/A2UITextComponent';
import { A2UIBadgeComponent } from './components/A2UIBadgeComponent';
import { A2UIButtonComponent } from './components/A2UIButtonComponent';
import { A2UITableComponent } from './components/A2UITableComponent';
import { A2UIFormComponent } from './components/A2UIFormComponent';
import { A2UIListComponent } from './components/A2UIListComponent';
import { A2UIProgressComponent } from './components/A2UIProgressComponent';
import { A2UIDividerComponent } from './components/A2UIDividerComponent';
import { A2UIMetricComponent } from './components/A2UIMetricComponent';
import { A2UIChartComponent } from './components/A2UIChartComponent';
import { A2UICalloutComponent } from './components/A2UICalloutComponent';
import { A2UITimelineComponent } from './components/A2UITimelineComponent';
import { A2UIKeyValueComponent } from './components/A2UIKeyValueComponent';
import { A2UIImageComponent } from './components/A2UIImageComponent';
import { A2UIHtmlComponent } from './components/A2UIHtmlComponent';
import { A2UITabsComponent } from './components/A2UITabsComponent';
import { A2UICollapsibleComponent } from './components/A2UICollapsibleComponent';

interface Props {
  component: A2UIComponent;
  onAction: (action: string, context: Record<string, unknown>) => void;
  /** Nesting depth of container components. Drives progressively lighter
   *  visual weight so nested cards don't stack identical heavy black bars. */
  depth?: number;
  /** Flatten the root card container so surfaces blend seamlessly into chat or canvas. */
  unboxRoot?: boolean;
  /** Host surface title; suppresses a duplicate root card heading when identical. */
  surfaceTitle?: string;
}

const GAP: Record<string, string> = { sm: 'gap-2', md: 'gap-4', lg: 'gap-6' };

// Minimum readable width for a single column before it wraps to its own row.
const COLUMN_MIN_WIDTH_PX = 220;
const COMPACT_COLUMN_MIN_WIDTH_PX = 165;
const IMAGE_COLUMN_MIN_WIDTH_PX = 140;

interface LegacyStackHeaderVertical {
  type: 'stackHeaderVertical';
  children?: A2UIComponent[];
  gap?: 'sm' | 'md' | 'lg';
}

export const A2UIRenderer: React.FC<Props> = ({
  component,
  onAction,
  depth = 0,
  unboxRoot = false,
  surfaceTitle,
}) => {
  const rawType = (component as { type?: string }).type;

  if (rawType === 'stackHeaderVertical') {
    const legacy = component as unknown as LegacyStackHeaderVertical;
    const gapCls = GAP[legacy.gap ?? 'md'] ?? GAP.md;
    const stackChildren = legacy.children ?? [];
    return (
      <div className={`flex flex-col ${gapCls}`}>
        {stackChildren.map((child: A2UIComponent, i: number) => (
          <A2UIRenderer key={i} component={child} onAction={onAction} depth={depth} />
        ))}
      </div>
    );
  }

  switch (component.type) {
    case 'text':
      return <A2UITextComponent component={component} />;

    case 'badge':
      return <A2UIBadgeComponent component={component} />;

    case 'button':
      return <A2UIButtonComponent component={component} onAction={onAction} />;

    case 'table':
      return <A2UITableComponent component={component} />;

    case 'form':
      return <A2UIFormComponent component={component} onAction={onAction} />;

    case 'list':
      return <A2UIListComponent component={component} />;

    case 'progress':
      return <A2UIProgressComponent component={component} />;

    case 'divider':
      return <A2UIDividerComponent />;

    case 'metric':
      return <A2UIMetricComponent component={component} />;

    case 'chart':
      return <A2UIChartComponent component={component} />;

    case 'callout':
      return <A2UICalloutComponent component={component} />;

    case 'timeline':
      return <A2UITimelineComponent component={component} />;

    case 'kv':
      return <A2UIKeyValueComponent component={component} />;

    case 'image':
      return <A2UIImageComponent component={component} />;

    case 'html':
      return <A2UIHtmlComponent component={component} onAction={onAction} />;

    case 'card': {
      const cardChildren = component.children ?? [];
      const isTop = depth === 0;
      if (isTop && unboxRoot) {
        const trimmedTitle = component.title?.trim();
        const showHeading =
          Boolean(trimmedTitle) &&
          trimmedTitle?.toLowerCase() !== surfaceTitle?.trim().toLowerCase();
        return (
          <div className="flex flex-col gap-3">
            {showHeading && (
              <h3 className="text-sm font-bold leading-snug text-brutal-black dark:text-neutral-100">
                {trimmedTitle}
              </h3>
            )}
            {cardChildren.length > 0 ? (
              cardChildren.map((child, i) => (
                <A2UIRenderer key={i} component={child} onAction={onAction} depth={depth + 1} />
              ))
            ) : (
              <span className="text-xs text-neutral-400 dark:text-neutral-500 italic">—</span>
            )}
          </div>
        );
      }
      // Standalone top-level cards (e.g. ask_question) and nested sub-cards use
      // calm 1px architectural framing with sharp corners and a neutral header strip.
      const frameCls =
        'min-w-0 overflow-hidden border border-neutral-300 dark:border-zinc-700 bg-white dark:bg-zinc-900';
      const headerCls = isTop
        ? 'border-b border-neutral-200 dark:border-zinc-700 bg-neutral-50 dark:bg-zinc-800/80 text-brutal-black dark:text-neutral-100 px-3 py-2 text-xs font-bold tracking-wide leading-snug'
        : 'border-b border-neutral-200 dark:border-zinc-700 bg-neutral-50 dark:bg-zinc-800/80 text-neutral-700 dark:text-neutral-200 px-3 py-1.5 text-[11px] font-bold uppercase tracking-wide leading-snug';
      // A card that opens with a picture shows it as an edge-to-edge cover, and its
      // title moves below the picture instead of sitting in a header strip above it.
      const [first] = cardChildren;
      const cover = first?.type === 'image' ? first : null;
      const body = cover ? cardChildren.slice(1) : cardChildren;
      // Side by side, cards line their closing buttons up along the bottom.
      const closingButton = body.map((child) => child.type !== 'button').lastIndexOf(true) + 1;
      return (
        <div className={`flex h-full flex-col ${frameCls}`}>
          {cover && <A2UIImageComponent component={cover} cover />}
          {component.title && !cover && <div className={headerCls}>{component.title}</div>}
          <div className="min-w-0 flex-1 p-3 flex flex-col gap-3">
            {component.title && cover && (
              <h3 className="text-sm font-bold leading-snug text-brutal-black dark:text-neutral-100">
                {component.title}
              </h3>
            )}
            {body.length > 0 ? (
              body.map((child, i) =>
                i === closingButton ? (
                  <div key={i} className="mt-auto flex flex-col">
                    <A2UIRenderer component={child} onAction={onAction} depth={depth + 1} />
                  </div>
                ) : (
                  <A2UIRenderer key={i} component={child} onAction={onAction} depth={depth + 1} />
                )
              )
            ) : cover ? null : (
              <span className="text-xs text-neutral-400 dark:text-neutral-500 italic">—</span>
            )}
          </div>
        </div>
      );
    }

    case 'stack': {
      const gapCls = GAP[component.gap ?? 'md'] ?? GAP.md;
      const stackChildren = component.children ?? [];
      return (
        <div className={`flex flex-col ${gapCls}`}>
          {stackChildren.map((child, i) => (
            <A2UIRenderer key={i} component={child} onAction={onAction} depth={depth} />
          ))}
        </div>
      );
    }

    case 'tabs':
      return (
        <A2UITabsComponent
          component={component}
          depth={depth}
          onAction={onAction}
          renderChild={(child, nextDepth) => (
            <A2UIRenderer component={child} onAction={onAction} depth={nextDepth} />
          )}
        />
      );

    case 'collapsible':
      return (
        <A2UICollapsibleComponent
          component={component}
          depth={depth}
          renderChild={(child, nextDepth) => (
            <A2UIRenderer component={child} onAction={onAction} depth={nextDepth} />
          )}
        />
      );

    case 'columns': {
      const children = component.children ?? [];
      const { ratios } = component;
      // Compact stat/metric strips (3+ columns) fit side-by-side cleanly while still
      // wrapping gracefully on narrow columns rather than crushing into unreadable slivers.
      // Pictures are put in columns to be compared, which only works side by side.
      const pictures = children.every((child) => child.type === 'image');
      const minW = pictures
        ? IMAGE_COLUMN_MIN_WIDTH_PX
        : children.length >= 3
          ? COMPACT_COLUMN_MIN_WIDTH_PX
          : COLUMN_MIN_WIDTH_PX;
      const styles: React.CSSProperties[] = children.map((_, i) => ({
        flexGrow: ratios ? (ratios[i] ?? 1) : 1,
        flexShrink: 1,
        flexBasis: `${minW}px`,
        minWidth: `min(${minW}px, 100%)`,
      }));
      return (
        <div className="flex min-w-0 flex-wrap gap-3">
          {children.map((child, i) => (
            <div key={i} className="min-w-0" style={styles[i]}>
              <A2UIRenderer component={child} onAction={onAction} depth={depth} />
            </div>
          ))}
        </div>
      );
    }

    default:
      return (
        <div className="text-xs text-red-500 border border-red-300 px-2 py-1">
          Unknown component type: {(component as A2UIComponent & { type: string }).type}
        </div>
      );
  }
};
