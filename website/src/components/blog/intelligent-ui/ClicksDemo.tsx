"use client";

import { useState } from "react";
import { Surface, type Component } from "./surface";
import "./demo.css";

const TRAINS: Component = {
  type: "stack",
  children: [
    {
      type: "table",
      searchable: true,
      columns: [
        { key: "departs", label: "Departs" },
        { key: "arrives", label: "Arrives" },
        { key: "changes", label: "Changes" },
        { key: "price", label: "Price €" },
      ],
      rows: [
        { departs: "07:04", arrives: "11:12", changes: 0, price: 59 },
        { departs: "08:30", arrives: "13:05", changes: 1, price: 34 },
        { departs: "10:04", arrives: "14:12", changes: 0, price: 72 },
        { departs: "12:30", arrives: "17:20", changes: 1, price: 29 },
      ],
    },
    {
      type: "columns",
      children: [
        { type: "button", label: "Take the 08:30", action: "choose_train" },
        {
          type: "button",
          label: "Only direct trains",
          action: "filter_direct",
          variant: "secondary",
        },
      ],
    },
  ],
};

const ANSWERS: Record<string, { context: string; reply: string }> = {
  choose_train: {
    context: '{"departs": "08:30"}',
    reply: "08:30 it is. One change, arriving 13:05, €34. Shall I add it to your calendar?",
  },
  filter_direct: {
    context: '{"changes": 0}',
    reply: "Two direct trains: 07:04 for €59 and 10:04 for €72. Both take 4 h 8 min.",
  },
};

export function IntelligentUIClicksDemo() {
  const [local, setLocal] = useState<{ count: number; last: string }>({ count: 0, last: "" });
  const [sent, setSent] = useState<{ id: number; label: string; action: string }[]>([]);
  const latest = sent.at(-1);
  return (
    <figure className="iui not-prose">
      <div className="iui-stage">
        <p className="iui-text">Four trains fit Friday. The direct ones cost about twice as much.</p>
        <Surface
          component={TRAINS}
          onLocal={(last) => setLocal((state) => ({ count: state.count + 1, last }))}
          onAction={(label, action) =>
            setSent((items) => [...items, { id: items.length, label, action }])
          }
        />
        <div className="iui-tally" aria-live="polite">
          <div>
            <b key={local.count} className="iui-pop">
              {local.count}
            </b>
            <span>
              handled in the app
              <small>{local.last ? `You ${local.last}.` : "Sort or filter the table."}</small>
            </span>
          </div>
          <div>
            <b key={sent.length} className="iui-pop">
              {sent.length}
            </b>
            <span>
              sent to the agent
              <small>{latest ? `You chose “${latest.label}”.` : "Press a button."}</small>
            </span>
          </div>
        </div>
        {latest && (
          <div key={latest.id} className="iui-exchange">
            <code className="iui-in">
              [canvas: {latest.action}] &quot;{latest.label}&quot; {ANSWERS[latest.action].context}
            </code>
            <p className="iui-text iui-in iui-late">{ANSWERS[latest.action].reply}</p>
          </div>
        )}
      </div>
      <figcaption>Try it. The agent&apos;s replies here are scripted.</figcaption>
    </figure>
  );
}
