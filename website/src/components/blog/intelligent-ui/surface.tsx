"use client";

import { useMemo, useState, type CSSProperties, type ReactNode } from "react";

/** A small website copy of Suzent's component vocabulary, enough for the demos. */
export type Component =
  | { type: "text"; content: string }
  | {
      type: "metric";
      label: string;
      value: string;
      delta?: string;
      caption?: string;
      sparkline?: number[];
    }
  | {
      type: "chart";
      chart_type: "bar" | "line" | "donut";
      title?: string;
      unit?: string;
      labels: string[];
      series: { name: string; values: number[] }[];
    }
  | { type: "callout"; tone?: "info" | "warning" | "success"; title?: string; content: string }
  | {
      type: "timeline";
      events: { title: string; time?: string; description?: string; status?: Status }[];
    }
  | { type: "progress"; value: number; label?: string }
  | {
      type: "table";
      columns: { key: string; label: string }[];
      rows: Record<string, string | number>[];
      searchable?: boolean;
    }
  | { type: "button"; label: string; action: string; variant?: "primary" | "secondary" }
  | { type: "columns"; children: Component[] }
  | { type: "stack"; children: Component[] };

export type Status = "done" | "active" | "pending";

interface SurfaceProps {
  component: Component;
  onAction?: (label: string, action: string) => void;
  /** Called for clicks that never leave the page. */
  onLocal?: (what: string) => void;
}

const COLORS = ["#2563eb", "#10b981", "#d97706", "#e11d48", "#94a3b8"];

/** Close whatever a truncated JSON string leaves open, backing off to the last delimiter. */
export function repairJson(raw: string): unknown {
  const lastDelimiter = Math.max(
    raw.lastIndexOf(","),
    raw.lastIndexOf("{"),
    raw.lastIndexOf("["),
  );
  for (const candidate of [raw, raw.slice(0, lastDelimiter), raw.slice(0, lastDelimiter + 1)]) {
    try {
      return JSON.parse(closeOpen(candidate));
    } catch {
      // Try the next, shorter candidate.
    }
  }
  return null;
}

function closeOpen(source: string): string {
  const stack: string[] = [];
  let inString = false;
  for (let i = 0; i < source.length; i++) {
    const char = source[i];
    if (inString) {
      if (char === "\\") i++;
      else if (char === '"') inString = false;
    } else if (char === '"') inString = true;
    else if (char === "{") stack.push("}");
    else if (char === "[") stack.push("]");
    else if (char === "}" || char === "]") stack.pop();
  }
  const text = (inString ? source + '"' : source).replace(/,\s*$/, "");
  return text + stack.reverse().join("");
}

/** Keep only the parts of a half-arrived tree that can already be drawn. */
export function usable(node: unknown): Component | null {
  if (!node || typeof node !== "object") return null;
  const raw = node as Record<string, unknown>;
  const list = (key: string): Record<string, unknown>[] =>
    Array.isArray(raw[key])
      ? (raw[key] as unknown[]).filter(
          (item): item is Record<string, unknown> => !!item && typeof item === "object",
        )
      : [];
  switch (raw.type) {
    case "columns":
    case "stack": {
      const children = list("children")
        .map(usable)
        .filter((child): child is Component => child !== null);
      return children.length ? { type: raw.type, children } : null;
    }
    case "metric":
      return raw.label && raw.value ? (raw as unknown as Component) : null;
    case "text":
    case "callout":
      return raw.content ? (raw as unknown as Component) : null;
    case "progress":
      return typeof raw.value === "number" ? (raw as unknown as Component) : null;
    case "button":
      return raw.label && raw.action ? (raw as unknown as Component) : null;
    case "chart": {
      const series = list("series").filter((s) => Array.isArray(s.values));
      return series.length ? ({ ...raw, series } as unknown as Component) : null;
    }
    case "timeline": {
      const events = list("events").filter((e) => e.title);
      return events.length ? ({ ...raw, events } as unknown as Component) : null;
    }
    case "table": {
      const columns = list("columns").filter((c) => c.key && c.label);
      return columns.length
        ? ({ ...raw, columns, rows: list("rows") } as unknown as Component)
        : null;
    }
    default:
      return null;
  }
}

function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const points = values
    .map((v, i) => `${(i / (values.length - 1)) * 80},${24 - ((v - min) / span) * 20}`)
    .join(" ");
  return (
    <svg className="iui-spark" viewBox="0 0 82 28" aria-hidden="true">
      <polyline points={points} />
    </svg>
  );
}

function Donut({ component }: { component: Extract<Component, { type: "chart" }> }) {
  const [active, setActive] = useState<number | null>(null);
  const values = component.series[0].values;
  const total = values.reduce((sum, v) => sum + v, 0) || 1;
  const around = 2 * Math.PI * 52;
  return (
    <div className="iui-donut">
      <svg viewBox="0 0 140 140" role="img" aria-label={component.title ?? "Donut chart"}>
        <circle cx="70" cy="70" r="52" className="iui-donut-track" />
        {values.map((value, i) => (
          <circle
            key={component.labels[i]}
            cx="70"
            cy="70"
            r="52"
            className="iui-donut-slice"
            stroke={COLORS[i % COLORS.length]}
            strokeDasharray={`${Math.max(0, (value / total) * around - 2)} ${around}`}
            strokeDashoffset={-(values.slice(0, i).reduce((s, v) => s + v, 0) / total) * around}
            opacity={active === null || active === i ? 1 : 0.3}
            onMouseEnter={() => setActive(i)}
            onMouseLeave={() => setActive(null)}
          />
        ))}
        <text x="70" y="76" textAnchor="middle">
          {component.unit}
          {active === null ? total : values[active]}
        </text>
      </svg>
      <ul>
        {values.map((value, i) => (
          <li key={component.labels[i]}>
            <i style={{ background: COLORS[i % COLORS.length] }} />
            {component.labels[i]}
            <b>
              {component.unit}
              {value}
            </b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Plot({ component }: { component: Extract<Component, { type: "chart" }> }) {
  const [active, setActive] = useState<number | null>(null);
  const { labels, series, unit } = component;
  const max = Math.max(1, ...series.flatMap((s) => s.values)) * 1.08;
  const slot = 600 / labels.length;
  const y = (value: number) => 150 - (value / max) * 140;
  return (
    <div className="iui-plot">
      <svg
        viewBox="0 0 600 152"
        preserveAspectRatio="none"
        role="img"
        aria-label={component.title ?? "Chart"}
        onMouseLeave={() => setActive(null)}
      >
        {[10, 57, 103, 150].map((line) => (
          <line key={line} x1="0" x2="600" y1={line} y2={line} className="iui-grid" />
        ))}
        {series.map((s, si) =>
          component.chart_type === "line" ? (
            <polyline
              key={s.name}
              className="iui-line"
              stroke={COLORS[si]}
              points={s.values.map((v, i) => `${slot * (i + 0.5)},${y(v)}`).join(" ")}
            />
          ) : (
            s.values.map((v, i) => (
              <rect
                key={i}
                className="iui-bar"
                x={slot * i + slot * 0.14}
                width={slot * 0.72}
                y={y(v)}
                height={150 - y(v)}
                fill={COLORS[si]}
                opacity={active === null || active === i ? 1 : 0.4}
              />
            ))
          ),
        )}
        {labels.map((label, i) => (
          <rect
            key={label}
            x={slot * i}
            width={slot}
            y="0"
            height="152"
            fill="transparent"
            onMouseEnter={() => setActive(i)}
          />
        ))}
      </svg>
      <div className="iui-axis">
        {labels.map((label, i) => (
          <span key={label} className={active === i ? "on" : undefined}>
            {label}
          </span>
        ))}
      </div>
      <div className="iui-readout" aria-hidden="true">
        {active !== null &&
          series
            .filter((s) => s.values[active] !== undefined)
            .map((s) => `${labels[active]} · ${s.name} ${s.values[active]} ${unit ?? ""}`)
            .join("   ")}
      </div>
    </div>
  );
}

function Table({
  component,
  onLocal,
}: {
  component: Extract<Component, { type: "table" }>;
  onLocal?: (what: string) => void;
}) {
  const [sort, setSort] = useState<{ key: string; up: boolean } | null>(null);
  const [query, setQuery] = useState("");
  const rows = useMemo(() => {
    const found = component.rows.filter((row) =>
      Object.values(row).some((v) => String(v).toLowerCase().includes(query.toLowerCase())),
    );
    if (!sort) return found;
    return [...found].sort(
      (a, b) =>
        String(a[sort.key]).localeCompare(String(b[sort.key]), "en", { numeric: true }) *
        (sort.up ? 1 : -1),
    );
  }, [component.rows, query, sort]);
  return (
    <div>
      {component.searchable && (
        <input
          className="iui-filter"
          value={query}
          placeholder="Filter rows…"
          aria-label="Filter rows"
          onChange={(event) => {
            setQuery(event.target.value);
            onLocal?.("filtered the table");
          }}
        />
      )}
      <div className="iui-table">
        <table>
          <thead>
            <tr>
              {component.columns.map((column) => (
                <th
                  key={column.key}
                  aria-sort={
                    sort?.key === column.key ? (sort.up ? "ascending" : "descending") : "none"
                  }
                >
                  <button
                    type="button"
                    onClick={() => {
                      setSort({
                        key: column.key,
                        up: sort?.key === column.key ? !sort.up : true,
                      });
                      onLocal?.(`sorted by ${column.label.toLowerCase()}`);
                    }}
                  >
                    {column.label}{" "}
                    <span aria-hidden="true">
                      {sort?.key === column.key ? (sort.up ? "↑" : "↓") : "↕"}
                    </span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={String(row[component.columns[0].key] ?? i)} className="iui-in">
                {component.columns.map((column) => (
                  <td key={column.key}>{row[column.key]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function In({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`iui-in ${className}`}>{children}</div>;
}

export function Surface({ component, onAction, onLocal }: SurfaceProps) {
  switch (component.type) {
    case "text":
      return <p className="iui-text">{component.content}</p>;
    case "metric":
      return (
        <In className="iui-box iui-metric">
          <div className="iui-label">
            {component.label}
            {component.delta && <em className="iui-in">{component.delta}</em>}
          </div>
          <div className="iui-value">
            {component.value}
            {component.sparkline && <Sparkline values={component.sparkline} />}
          </div>
          {component.caption && <small>{component.caption}</small>}
        </In>
      );
    case "chart":
      return (
        <In className="iui-box">
          {component.title && <strong className="iui-title">{component.title}</strong>}
          {component.chart_type === "donut" ? (
            <Donut component={component} />
          ) : (
            <Plot component={component} />
          )}
        </In>
      );
    case "callout":
      return (
        <In className={`iui-callout ${component.tone ?? "info"}`}>
          {component.title && <strong>{component.title}</strong>}
          <span>{component.content}</span>
        </In>
      );
    case "timeline":
      return (
        <ol className="iui-timeline">
          {component.events.map((event, i) => (
            <li key={i} className={`iui-in ${event.status ?? "done"}`}>
              <i aria-hidden="true">{(event.status ?? "done") === "done" ? "✓" : ""}</i>
              <div>
                <strong>{event.title}</strong>
                {event.time && <time>{event.time}</time>}
                {event.description && <p>{event.description}</p>}
              </div>
            </li>
          ))}
        </ol>
      );
    case "progress":
      return (
        <In className="iui-progress">
          <span>
            {component.label}
            <b>{Math.round(component.value)}%</b>
          </span>
          <div>
            <i style={{ width: `${component.value}%` } as CSSProperties} />
          </div>
        </In>
      );
    case "table":
      return (
        <In>
          <Table component={component} onLocal={onLocal} />
        </In>
      );
    case "button":
      return (
        <button
          type="button"
          className={`iui-button iui-in ${component.variant ?? "primary"}`}
          disabled={!onAction}
          onClick={() => onAction?.(component.label, component.action)}
        >
          {component.label}
        </button>
      );
    case "columns":
    case "stack":
      return (
        <div className={`iui-${component.type}`}>
          {component.children.map((child, i) => (
            <Surface key={i} component={child} onAction={onAction} onLocal={onLocal} />
          ))}
        </div>
      );
  }
}
