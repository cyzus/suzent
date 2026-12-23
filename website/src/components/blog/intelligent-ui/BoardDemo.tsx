"use client";

import { useEffect, useRef, useState } from "react";
import { Face, Surface, type Component, type Status } from "./surface";
import { useReducedMotion, useSeen } from "./hooks";
import "./demo.css";

const STEPS = [
  { title: "Find the photos", description: "2,418 files in three folders" },
  { title: "Remove duplicates", description: "312 copies set aside" },
  { title: "Sort by trip", description: "14 albums" },
  { title: "Write captions", description: "One line for each album" },
];
const TICKS_PER_STEP = 14;
const LAST = STEPS.length * TICKS_PER_STEP;

function board(tick: number): Component {
  const current = Math.floor(tick / TICKS_PER_STEP);
  const status = (i: number): Status =>
    i < current ? "done" : i === current ? "active" : "pending";
  return {
    type: "stack",
    children: [
      { type: "progress", label: "Sorting your photos", value: (tick / LAST) * 100 },
      {
        type: "timeline",
        events: STEPS.map((step, i) => ({
          title: step.title,
          description: i < current ? step.description : undefined,
          status: status(i),
        })),
      },
    ],
  };
}

export function IntelligentUIBoardDemo() {
  const root = useRef<HTMLDivElement>(null);
  const seen = useSeen(root);
  const reduced = useReducedMotion();
  const [tick, setTick] = useState(LAST);
  const [run, setRun] = useState(0);

  useEffect(() => {
    if (!seen || reduced) return;
    let value = 0;
    setTick(0);
    const timer = setInterval(() => {
      value += 1;
      setTick(value);
      if (value >= LAST) clearInterval(timer);
    }, 130);
    return () => clearInterval(timer);
  }, [seen, reduced, run]);

  return (
    <figure ref={root} className="iui not-prose">
      <div className="iui-split">
        <div className="iui-stage">
          <p className="iui-ask">Tidy up my holiday photos.</p>
          <div className="iui-answer">
            <Face busy={tick < LAST} />
            <p className="iui-text">On it. You can follow along in the side panel.</p>
          </div>
          <p className="iui-ask">Meanwhile, what&apos;s the capital of Australia?</p>
          <div className="iui-answer">
            <Face />
            <p className="iui-text">Canberra.</p>
          </div>
        </div>
        <div className="iui-stage iui-side">
          <div className="iui-overlay">
            <div className="iui-ghost" aria-hidden="true" inert>
              <Surface component={board(LAST)} />
            </div>
            <div>
              <Surface component={board(tick)} />
            </div>
          </div>
        </div>
      </div>
      <figcaption>
        <span>One panel, updated in place while the conversation goes on.</span>
        {!reduced && (
          <button type="button" onClick={() => setRun((n) => n + 1)}>
            Replay
          </button>
        )}
      </figcaption>
    </figure>
  );
}
