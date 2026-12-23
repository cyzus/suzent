"use client";

import { useMemo, useState, type ReactNode } from "react";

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
      /** Labels to print in the accent colour, separated by spaces. */
      highlight?: string;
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

const PITCH = 9;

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
      const series = list("series").filter(
        (s) => Array.isArray(s.values) && s.values.length > 0,
      );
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
  const at = (v: number, i: number): [number, number] => [
    4 + (i / (values.length - 1)) * 88,
    28 - ((v - min) / span) * 22,
  ];
  const [x, y] = at(values[values.length - 1], values.length - 1);
  return (
    <svg className="iui-spark" viewBox="0 0 98 34" aria-hidden="true">
      <polyline points={values.map((v, i) => at(v, i).join(",")).join(" ")} />
      <circle cx={x} cy={y} r="4" />
    </svg>
  );
}

type ChartProps = { component: Extract<Component, { type: "chart" }> };

/** A donut in halftone: every dot is the same share of the total. */
function DotRing({ component }: ChartProps) {
  const [active, setActive] = useState<number | null>(null);
  const { labels, unit, highlight } = component;
  const values = component.series[0].values;
  const total = values.reduce((sum, v) => sum + v, 0) || 1;
  const spokes = 60;
  const hot = labels.indexOf(highlight ?? "");
  const tone = (slice: number): string =>
    `iui-tone-${slice === hot ? "hot" : (hot >= 0 && slice > hot ? slice - 1 : slice) % 4}`;
  const owner = (spoke: number): number => {
    let sum = 0;
    return values.findIndex((v) => (sum += v) > ((spoke + 0.5) / spokes) * total);
  };
  return (
    <div className="iui-ring">
      <svg viewBox="0 0 220 220" role="img" aria-label={component.title ?? "Donut chart"}>
        {Array.from({ length: spokes }, (_, spoke) => {
          const slice = owner(spoke);
          const angle = (spoke / spokes) * 2 * Math.PI - Math.PI / 2;
          return (
            <g
              key={spoke}
              className={tone(slice)}
              opacity={active === null || active === slice ? 1 : 0.18}
              onMouseEnter={() => setActive(slice)}
              onMouseLeave={() => setActive(null)}
            >
              {[66, 77, 89, 102].map((radius, ring) => (
                <circle
                  key={radius}
                  cx={(110 + Math.cos(angle) * radius).toFixed(2)}
                  cy={(110 + Math.sin(angle) * radius).toFixed(2)}
                  r={2.3 + ring * 0.65}
                  style={{ animationDelay: `${spoke * 9}ms` }}
                />
              ))}
            </g>
          );
        })}
        <text x="110" y="119" textAnchor="middle">
          {unit}
          {(active === null ? total : values[active]).toLocaleString("en")}
        </text>
      </svg>
      <ul>
        {values.map((value, i) => (
          <li
            key={labels[i]}
            onMouseEnter={() => setActive(i)}
            onMouseLeave={() => setActive(null)}
          >
            <svg viewBox="0 0 12 12" aria-hidden="true">
              <circle
                cx="6"
                cy="6"
                r="4.5"
                className={tone(i)}
              />
            </svg>
            {labels[i]}
            <b>
              {unit}
              {value}
            </b>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Bars, or the area under a line, printed as a halftone that swells toward the top. */
function DotPlot({ component }: ChartProps) {
  const [active, setActive] = useState<number | null>(null);
  const { labels, series, unit, highlight } = component;
  const values = series[0].values;
  const line = component.chart_type === "line";
  const slot = 640 / labels.length;
  const rows = 18;
  const max = Math.max(1, ...values);
  // Small whole numbers get exactly one row of dots each.
  const perRow = max <= rows ? 1 : max / rows;
  const height = 20 + (max <= rows ? max : rows) * PITCH;
  const y = (value: number) => height - (value / perRow) * PITCH;
  const across = line ? 1 : Math.max(2, Math.min(9, Math.floor((slot * 0.66) / PITCH)));
  const field = Math.min(slot - 4, (across + 2) * PITCH);
  const dots = (value: number, i: number): ReactNode[] => {
    const count = Math.round(value / perRow);
    return Array.from({ length: count * across }, (_, n) => {
      const row = Math.floor(n / across);
      return (
        <circle
          key={n}
          cx={slot * (i + 0.5) + ((n % across) - (across - 1) / 2) * PITCH}
          cy={height - (row + 0.5) * PITCH}
          r={(1.1 + 2.5 * ((row + 1) / count)).toFixed(2)}
          style={{ animationDelay: `${row * 18}ms` }}
        />
      );
    });
  };
  const readout = active ?? values.length - 1;
  return (
    <div className={`iui-plot${line ? " line" : ""}`}>
      <div className="iui-plot-head">
        <strong>{component.title}</strong>
        <span>
          {labels[readout]}{" "}
          <b>
            {unit === "€" && unit}
            {values[readout]}
            {unit !== "€" && ` ${unit ?? ""}`}
          </b>
        </span>
      </div>
      <svg
        viewBox={`0 0 640 ${height + 2}`}
        role="img"
        aria-label={`${component.title ?? "Chart"}: ${values
          .map((v, i) => `${labels[i]} ${v}`)
          .join(", ")}`}
        onMouseLeave={() => setActive(null)}
      >
        <line x1="0" x2="640" y1={height + 1} y2={height + 1} />
        {values.map((value, i) => (
          <g
            key={i}
            className={highlight?.split(" ").includes(labels[i]) ? "hot" : undefined}
            opacity={active === null || active === i ? 1 : 0.28}
          >
            {highlight?.split(" ").includes(labels[i]) && (
              <rect
                className="iui-field"
                x={slot * (i + 0.5) - field / 2}
                width={field}
                y={y(value) - 5}
                height={height - y(value) + 5}
              />
            )}
            {dots(value, i)}
          </g>
        ))}
        {line && (
          <>
            <polyline points={values.map((v, i) => `${slot * (i + 0.5)},${y(v)}`).join(" ")} />
            <circle
              className="end"
              cx={slot * (readout + 0.5)}
              cy={y(values[readout] ?? 0)}
              r="7"
            />
          </>
        )}
        {labels.map((label, i) => (
          <rect
            key={label}
            x={slot * i}
            width={slot}
            y="0"
            height={height}
            fill="transparent"
            onMouseEnter={() => i < values.length && setActive(i)}
          />
        ))}
      </svg>
      <div className="iui-axis" aria-hidden="true">
        {labels.map((label, i) => (
          <span key={label} className={active === i ? "on" : undefined}>
            {label}
          </span>
        ))}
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
                      {sort?.key === column.key ? (sort.up ? "↑" : "↓") : ""}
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
        <In className="iui-metric">
          <span className="iui-label">{component.label}</span>
          <div>
            <b>{component.value}</b>
            {component.sparkline && <Sparkline values={component.sparkline} />}
          </div>
          <small>{component.delta ?? component.caption}</small>
        </In>
      );
    case "chart":
      return (
        <In>
          {component.chart_type === "donut" ? (
            <DotRing component={component} />
          ) : (
            <DotPlot component={component} />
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
        <ol className={`iui-timeline${component.events.some((e) => e.time) ? " timed" : ""}`}>
          {component.events.map((event, i) => (
            <li key={i} className={`iui-in ${event.status ?? "done"}`}>
              {event.time && <time>{event.time}</time>}
              <i aria-hidden="true" />
              <div>
                <strong>{event.title}</strong>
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
          <svg viewBox="0 0 400 30" aria-hidden="true">
            {Array.from({ length: 120 }, (_, n) => (
              <circle
                key={n}
                cx={5 + Math.floor(n / 3) * 10}
                cy={5 + (n % 3) * 10}
                r="3.6"
                className={(n + 1) / 1.2 <= component.value ? "on" : undefined}
              />
            ))}
          </svg>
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

/** Suzent's face. It blinks, and looks down at the page while it writes. */
export function Face({ busy = false }: { busy?: boolean }) {
  return (
    <svg className={`iui-face${busy ? " busy" : ""}`} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" />
      <g>
        <rect x="8" y="12" width="5.5" height="7" rx="1.6" />
        <rect x="18.5" y="12" width="5.5" height="7" rx="1.6" />
      </g>
    </svg>
  );
}
