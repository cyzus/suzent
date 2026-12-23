"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { SCENARIOS } from "./scenarios";
import { Face, Surface, type Component } from "./surface";
import { useReducedMotion, useSeen } from "./hooks";
import "./demo.css";

interface Era {
  date: string;
  title: string;
  note: string;
  view: ReactNode;
}

const RUNNING = SCENARIOS[0];
const WEEKS = [7, 8, 9, 9, 11, 12, 10, 13, 14, 15, 16, 18];
const PROSE =
  "You ran 142 km over twelve weeks, 38 km more than before. Weekly distance went 7, 8, 9, 9, 11, 12, 10, 13, 14, 15, 16 and 18 km. Your pace improved by 12 seconds to 5:41 per km. Your longest run was 16.2 km on 29 November.";

const TABLE: Component = {
  type: "stack",
  children: [
    {
      type: "table",
      columns: [
        { key: "weeks", label: "Weeks" },
        { key: "km", label: "Distance km" },
      ],
      rows: [
        { weeks: "1-4", km: 33 },
        { weeks: "5-8", km: 46 },
        { weeks: "9-12", km: 63 },
      ],
    },
    { type: "progress", label: "Goal: 150 km", value: 95 },
  ],
};

const CHART: Component = {
  type: "chart",
  chart_type: "bar",
  title: "Kilometres per week",
  unit: "km",
  labels: WEEKS.map((_, i) => `W${i + 1}`),
  series: [{ name: "Distance", values: WEEKS }],
};

type Look = "plain" | "app" | "brutal" | "calm";

const Window = ({ look, side, children }: { look: Look; side?: ReactNode; children: ReactNode }) => (
  <div className={`iui-window ${look}`}>
    <div className="iui-chrome">
      <i />
      <i />
      <i />
    </div>
    <div className={side ? "iui-panes" : undefined}>
      <div className="iui-pane">
        <div className="iui-bubble">{RUNNING.question}</div>
        {children}
      </div>
      {side && <div className="iui-pane iui-pane-side">{side}</div>}
    </div>
  </div>
);

function QuestionForm() {
  const [picked, setPicked] = useState<string | null>(null);
  return (
    <div className="iui-choice">
      <strong>Which runs should I count?</strong>
      {["All of them", "Outdoor only", "Only runs over 5 km"].map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={picked === option}
          onClick={() => setPicked(option)}
        >
          {option}
        </button>
      ))}
      <small>{picked ? `Answered: ${picked}. The agent carries on.` : "The agent is waiting."}</small>
    </div>
  );
}

const PLAN: Component = {
  type: "timeline",
  events: [
    { title: "Read the run log", status: "done" },
    { title: "Add up each week", status: "done" },
    { title: "Write the summary", status: "active" },
  ],
};

const NOW: Component = {
  type: "stack",
  children: (RUNNING.surface as Extract<Component, { type: "stack" }>).children.slice(0, 2),
};

const ERAS: readonly Era[] = [
  {
    date: "Jul 2025",
    title: "Words only",
    note: "The first commit is a small Streamlit chat page. Whatever the question, the answer is text.",
    view: (
      <Window look="plain">
        <p className="iui-text">{PROSE}</p>
      </Window>
    ),
  },
  {
    date: "Aug 2025",
    title: "A real app",
    note: "A React app replaces the page. The agent's plan gets its own sidebar, but we designed that panel. The agent only fills it in.",
    view: (
      <Window
        look="app"
        side={
          <>
            <strong className="iui-title">Plan</strong>
            <Surface component={PLAN} />
          </>
        }
      >
        <p className="iui-text">{PROSE}</p>
      </Window>
    ),
  },
  {
    date: "21 Mar 2026",
    title: "The Canvas",
    note: "The agent can now build a panel itself, from eleven parts such as cards, tables, forms and progress bars. It opens beside the chat.",
    view: (
      <Window
        look="brutal"
        side={
          <>
            <strong className="iui-title">Canvas</strong>
            <Surface component={TABLE} />
          </>
        }
      >
        <p className="iui-text">I put the totals on the Canvas.</p>
      </Window>
    ),
  },
  {
    date: "22 Mar 2026",
    title: "Questions you can click",
    note: "A day later the agent can stop and ask. It shows a form in the chat and waits for your answer. Pick one.",
    view: (
      <Window look="brutal">
        <QuestionForm />
      </Window>
    ),
  },
  {
    date: "Jul 2026",
    title: "Free-form HTML",
    note: "When the parts can't express something, the agent writes a page of its own. At first every chart was made this way, coded from scratch.",
    view: (
      <Window
        look="brutal"
        side={
          <>
            <strong className="iui-title">Canvas</strong>
            <Surface component={CHART} />
          </>
        }
      >
        <p className="iui-text">I drew the weekly chart on the Canvas.</p>
      </Window>
    ),
  },
  {
    date: "Oct 2026",
    title: "Into the conversation",
    note: "Panels move from the side into the reply by default, and you can still pop them out. Every model gets one plain description of the parts, so Claude and Gemini models no longer have to guess the format.",
    view: (
      <Window look="brutal">
        <div className="iui-framed">
          <strong className="iui-title">Running</strong>
          <Surface component={CHART} />
        </div>
        <p className="iui-text">You ran more as the weeks went by.</p>
      </Window>
    ),
  },
  {
    date: "Nov 2026",
    title: "Phones, files, no frames",
    note: "Phones draw the same panels natively, and a panel can be saved to your project as a web page. At the end of the month the borders around panels go away.",
    view: (
      <div className="iui-phone">
        <div className="iui-bubble">{RUNNING.question}</div>
        <Surface component={TABLE} />
        <p className="iui-text">You ran more as the weeks went by.</p>
      </div>
    ),
  },
  {
    date: "Dec 2026",
    title: "Intelligent UI",
    note: "Charts, figures, callouts and timelines become parts of their own. The agent writes them in the middle of a sentence, and they appear while it is still writing.",
    view: (
      <Window look="calm">
        <div className="iui-answer">
          <Face />
          <div className="iui-reply">
            <p className="iui-text">{RUNNING.before}</p>
            <Surface component={NOW} />
          </div>
        </div>
      </Window>
    ),
  },
];

const SECONDS_PER_ERA = 4.5;

export function IntelligentUIHistoryDemo() {
  const root = useRef<HTMLDivElement>(null);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const seen = useSeen(root);
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const running = playing && seen && !reduced;

  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(() => {
      if (index === ERAS.length - 1) setPlaying(false);
      else setIndex(index + 1);
    }, SECONDS_PER_ERA * 1000);
    return () => clearTimeout(timer);
  }, [running, index]);

  const choose = (next: number) => {
    setPlaying(false);
    setIndex(next);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = Math.min(ERAS.length - 1, Math.max(0, index + step));
    choose(next);
    tabs.current[next]?.focus();
  };

  return (
    <figure ref={root} className="iui not-prose">
      <div className="iui-eras" role="tablist" aria-label="Suzent's interface over time">
        <div className="iui-track" aria-hidden="true">
          <i style={{ width: `${(index / (ERAS.length - 1)) * 100}%` }} />
        </div>
        {ERAS.map((item, i) => (
          <button
            key={item.date}
            ref={(node) => {
              tabs.current[i] = node;
            }}
            type="button"
            role="tab"
            aria-selected={i === index}
            aria-label={`${item.date}: ${item.title}`}
            tabIndex={i === index ? 0 : -1}
            className={i <= index ? "past" : undefined}
            onClick={() => choose(i)}
            onKeyDown={onKeyDown}
          >
            <i />
            <span>
              {item.date.slice(0, -5)}
              {item.date.slice(-4) !== ERAS[i - 1]?.date.slice(-4) && (
                <small>{item.date.slice(-4)}</small>
              )}
            </span>
          </button>
        ))}
      </div>
      <div className="iui-era">
        <div className="iui-overlay iui-era-text">
          {ERAS.map((item, i) => (
            <div
              key={item.date}
              className={i === index ? "iui-in" : "iui-ghost"}
              aria-hidden={i !== index}
            >
              <time>{item.date}</time>
              <strong>{item.title}</strong>
              <p>{item.note}</p>
            </div>
          ))}
        </div>
        <div className="iui-overlay iui-era-view">
          {ERAS.map((item, i) =>
            i === index ? (
              <div key={item.date} className="iui-in">
                {item.view}
              </div>
            ) : (
              <div key={item.date} className="iui-ghost" aria-hidden="true" inert>
                {item.view}
              </div>
            ),
          )}
        </div>
      </div>
      <figcaption>
        <span>Sketches, not old screenshots. Dates are from the commit history.</span>
        {!reduced && (
          <button
            type="button"
            onClick={() => {
              if (!playing && index === ERAS.length - 1) setIndex(0);
              setPlaying(!playing);
            }}
          >
            {playing ? "Pause" : "Play"}
          </button>
        )}
      </figcaption>
    </figure>
  );
}
