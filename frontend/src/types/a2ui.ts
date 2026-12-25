/**
 * A2UI type definitions — mirrors the backend Pydantic models in src/suzent/a2ui/models.py.
 * The `type` field is the discriminator for the component union.
 */

// ── Leaf Components ──────────────────────────────────────────────────

export interface A2UIText {
  type: 'text';
  content: string;
  variant?: 'body' | 'heading' | 'subheading' | 'caption' | 'code';
  markdown?: boolean;
}

export interface A2UIBadge {
  type: 'badge';
  label: string;
  color?: 'default' | 'success' | 'warning' | 'error' | 'info';
}

export interface A2UIButton {
  type: 'button';
  label: string;
  action: string;
  context?: Record<string, unknown>;
  variant?: 'primary' | 'secondary' | 'danger';
  disabled?: boolean;
}

export interface A2UITableColumn {
  key: string;
  label: string;
  width?: string;
}

export interface A2UITable {
  type: 'table';
  columns: A2UITableColumn[];
  rows: Record<string, unknown>[];
  sortable?: boolean;
  searchable?: boolean;
}

export interface A2UIFormField {
  name: string;
  label: string;
  type?: 'text' | 'number' | 'select' | 'multiselect' | 'checkbox' | 'textarea';
  options?: string[];
  allow_free_text?: boolean;
  required?: boolean;
  default?: unknown;
  placeholder?: string;
}

export interface A2UIForm {
  type: 'form';
  fields: A2UIFormField[];
  submit_label?: string;
  action: string;
  paged?: boolean;
}

export interface A2UIList {
  type: 'list';
  items: string[];
  ordered?: boolean;
}

export interface A2UIProgress {
  type: 'progress';
  value: number;
  label?: string;
}

export interface A2UIDivider {
  type: 'divider';
}

export interface A2UIMetric {
  type: 'metric';
  label: string;
  value: string;
  delta?: string;
  trend?: 'up' | 'down' | 'neutral';
  caption?: string;
  sparkline?: number[];
}

export interface A2UIChartSeries {
  name: string;
  values: number[];
  color?: 'accent' | 'info' | 'success' | 'warning' | 'error' | 'muted';
}

export interface A2UIChart {
  type: 'chart';
  chart_type?: 'bar' | 'line' | 'area' | 'donut';
  title?: string;
  labels: string[];
  series: A2UIChartSeries[];
  unit?: string;
  height?: number;
}

export interface A2UICallout {
  type: 'callout';
  title?: string;
  content: string;
  tone?: 'info' | 'success' | 'warning' | 'error' | 'neutral';
  markdown?: boolean;
}

export interface A2UITimelineItem {
  title: string;
  time?: string;
  description?: string;
  status?: 'done' | 'active' | 'pending' | 'error';
}

export interface A2UITimeline {
  type: 'timeline';
  events: A2UITimelineItem[];
}

export interface A2UIKeyValueItem {
  label: string;
  value: string;
  hint?: string;
  copyable?: boolean;
}

export interface A2UIKeyValue {
  type: 'kv';
  entries: A2UIKeyValueItem[];
  layout?: 'grid' | 'list';
}

export interface A2UIImage {
  type: 'image';
  src: string;
  alt?: string;
  caption?: string;
  subtitle?: string;
  aspect?: 'auto' | 'square' | 'video' | 'wide' | 'portrait';
}

export interface A2UIHtml {
  type: 'html';
  /** Self-contained HTML, rendered in a sandboxed iframe (scripts allowed,
   *  isolated from the host app). Can post {type:'a2ui:action', action, context}
   *  to window.parent to send feedback back to the agent. */
  html: string;
  /** Fixed height in px; when omitted the iframe auto-sizes to its content. */
  height?: number;
}

// ── Container Components ─────────────────────────────────────────────

export interface A2UICard {
  type: 'card';
  title?: string;
  children: A2UIComponent[];
}

export interface A2UIColumns {
  type: 'columns';
  children: A2UIComponent[];
  ratios?: number[];
}

export interface A2UIStack {
  type: 'stack';
  children: A2UIComponent[];
  gap?: 'sm' | 'md' | 'lg';
}

export interface A2UITabItem {
  id?: string;
  label: string;
  children: A2UIComponent[];
}

export interface A2UITabs {
  type: 'tabs';
  tabs: A2UITabItem[];
  default_tab?: string;
}

export interface A2UICollapsible {
  type: 'collapsible';
  title: string;
  summary?: string;
  default_open?: boolean;
  children: A2UIComponent[];
}

/** The agent waits for the user to share their phone's location; only the phone app can. */
export interface A2UILocationRequest {
  type: 'location_request';
  reason?: string;
  precise?: boolean;
}

// ── Union ────────────────────────────────────────────────────────────

export type A2UIComponent =
  | A2UIText
  | A2UIBadge
  | A2UIButton
  | A2UITable
  | A2UIForm
  | A2UIList
  | A2UIProgress
  | A2UIDivider
  | A2UIMetric
  | A2UIChart
  | A2UICallout
  | A2UITimeline
  | A2UIKeyValue
  | A2UIImage
  | A2UIHtml
  | A2UICard
  | A2UIColumns
  | A2UIStack
  | A2UITabs
  | A2UICollapsible
  | A2UILocationRequest;

// ── Top-level Surface ────────────────────────────────────────────────

export interface A2UISurface {
  id: string;
  title?: string;
  component: A2UIComponent;
  /** Initial placement: "inline" (default) in the chat, or "canvas" in the
   *  side panel. Users can move the same live surface between either location. */
  target?: 'canvas' | 'inline';
  /** When the frontend received this version. A later render of the same id
   *  supersedes the copies with a smaller rev, wherever they sit in history. */
  rev?: number;
  /** If true, the surface was rendered by ask_question and the agent is blocked
   *  awaiting a response. Interactions should POST to /canvas/{chatId}/answer
   *  instead of /canvas/{chatId}/action. */
  deferred?: boolean;
}
