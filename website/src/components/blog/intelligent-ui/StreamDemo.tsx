"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { SCENARIOS, type Scenario } from "./scenarios";
import { Surface, repairJson, usable, type Component } from "./surface";
import { useReducedMotion, useSeen } from "./hooks";
import "./demo.css";

const CHARS_PER_SECOND = 190;

function Reply({ scenario, count }: { scenario: Scenario; count: number }) {
  const json = useMemo(() => JSON.stringify(scenario.surface), [scenario]);
  const jsonCount = Math.min(json.length, Math.max(0, count - scenario.before.length));
  const afterCount = Math.max(0, count - scenario.before.length - json.length);
  const component = useMemo<Component | null>(
    () =>
      jsonCount === json.length ? scenario.surface : usable(repairJson(json.slice(0, jsonCount))),
    [json, jsonCount, scenario],
  );
  return (
    <>
      <p className="iui-text">{scenario.before.slice(0, count)}</p>
      {component && <Surface component={component} />}
      {afterCount > 0 && <p className="iui-text">{scenario.after.slice(0, afterCount)}</p>}
    </>
  );
}

export function IntelligentUIStreamDemo() {
  const root = useRef<HTMLDivElement>(null);
  const seen = useSeen(root);
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(0);
  const [run, setRun] = useState(0);
  const scenario = SCENARIOS[index];
  const json = useMemo(() => JSON.stringify(scenario.surface), [scenario]);
  const total = scenario.before.length + json.length + scenario.after.length;
  const [count, setCount] = useState(Infinity);

  useEffect(() => {
    if (!seen || reduced) {
      setCount(Infinity);
      return;
    }
    let frame = 0;
    const started = performance.now();
    const tick = (now: number) => {
      const next = Math.floor(((now - started) / 1000) * CHARS_PER_SECOND);
      setCount(Math.max(0, next));
      if (next < total) frame = requestAnimationFrame(tick);
    };
    setCount(0);
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [seen, reduced, total, run, index]);

  const playing = count < total;
  const received = json.slice(0, Math.max(0, count - scenario.before.length));

  return (
    <figure ref={root} className="iui not-prose">
      <div className="iui-bar-top" role="group" aria-label="Choose an example">
        {SCENARIOS.map((item, i) => (
          <button
            key={item.name}
            type="button"
            aria-pressed={i === index}
            onClick={() => {
              setIndex(i);
              setRun((n) => n + 1);
            }}
          >
            {item.name}
          </button>
        ))}
        {!reduced && (
          <button type="button" className="iui-replay" onClick={() => setRun((n) => n + 1)}>
            ↻ Replay
          </button>
        )}
      </div>
      <div className="iui-stage">
        <div className="iui-question">{scenario.question}</div>
        {/* The finished reply sits underneath, invisible, so the page never jumps. */}
        <div className="iui-overlay">
          <div className="iui-reply iui-ghost" aria-hidden="true" inert>
            <Reply scenario={scenario} count={Infinity} />
          </div>
          <div className="iui-reply" key={`${index}-${run}`}>
            <Reply scenario={scenario} count={count} />
          </div>
        </div>
      </div>
      <div className="iui-wire" aria-hidden="true">
        <span>{playing ? "arriving" : "received"}</span>
        <code>
          {received.slice(-160)}
          {playing && <i />}
        </code>
      </div>
      <figcaption>
        A demo rebuilt for this page, with made-up data. The interface is drawn from the JSON in the
        bottom strip as it arrives.
      </figcaption>
    </figure>
  );
}
