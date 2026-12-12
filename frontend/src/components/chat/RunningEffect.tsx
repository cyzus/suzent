import React from 'react';
import type { RunningSurfaceKind } from './toolGroupIcon';

/*
 * The decorative layer behind a running tool header: a placeholder "content" sketch that acts
 * out what the tool is doing (output scrolling, a highlighter reading lines, a pin landing on a
 * timeline...). Styles live under `.running-surface` in styles.css and only animate transform,
 * opacity and a few small SVG strokes, so the compositor carries almost all of it.
 * Kinds drawn purely in CSS (generic sweep, browser loading bar) render nothing here.
 */

/** Placeholder line segments, as percentages of the effect area's width. */
const SCENERY_RIDGE = 'M4,22 L40,22 L62,12 L76,17 L98,6 L124,20 L140,15 L156,22 L216,22';
const OUTPUT_LINES: readonly (readonly number[])[] = [
  [30, 22],
  [18, 34, 12],
  [40],
  [12, 26],
  [24, 18, 20],
  [36, 14],
  [16],
  [28, 30],
];
const CODE_LINES: readonly (readonly number[])[] = [
  [22, 14, 26],
  [30, 18],
  [14, 12, 30],
  [34, 20],
  [18, 16, 22],
  [26, 24],
  [20, 12, 28],
  [32, 18],
];
/** Index of the "match" segment per code line, or -1. */
const CODE_MATCHES = [-1, 1, -1, -1, 1, -1, -1, 1];
const CHAT_BUBBLES: readonly (readonly [boolean, number])[] = [
  [true, 42],
  [false, 30],
  [true, 55],
  [true, 34],
  [false, 46],
  [true, 28],
];
const RECALL_LINES: readonly (readonly number[])[] = [
  [18, 26, 12],
  [30, 16],
  [14, 22, 20],
];

function Segments({ widths, matchIndex = -1 }: { widths: readonly number[]; matchIndex?: number }) {
  return (
    <div className="rs-ln">
      {widths.map((width, index) => (
        <b
          key={index}
          className={index === matchIndex ? 'rs-match' : undefined}
          style={{ width: `${width}%` }}
        />
      ))}
    </div>
  );
}

/** Two copies so a translateY(-50%) loop wraps seamlessly. */
function Looped({ children }: { children: React.ReactNode }) {
  return (
    <div className="rs-loop">
      {children}
      {children}
    </div>
  );
}

function Effect({ kind }: { kind: RunningSurfaceKind }): React.ReactElement | null {
  switch (kind) {
    case 'command':
    case 'commandWatch':
      return (
        <>
          {kind === 'command' && <span className="rs-flash" />}
          <div className="rs-fx rs-fade-v">
            <div className="rs-enter">
              <Looped>
                {OUTPUT_LINES.map((widths, index) => (
                  <Segments key={index} widths={widths} />
                ))}
              </Looped>
            </div>
          </div>
        </>
      );
    case 'delegate':
      return (
        <div className="rs-fx rs-delegate">
          <span className="rs-node rs-node-from" />
          <span className="rs-wire">
            <i />
          </span>
          <span className="rs-node rs-node-to" />
        </div>
      );
    case 'skill':
      return (
        <div className="rs-fx rs-steps">
          {[60, 75, 50].map((width, index) => (
            <div key={index} className="rs-ln">
              <u>{index + 1}</u>
              <b style={{ width: `${width}%` }} />
            </div>
          ))}
          <span className="rs-step-mark" />
        </div>
      );
    case 'schedule':
      return (
        <div className="rs-fx rs-timeline">
          <span className="rs-axis" />
          <span className="rs-pin">
            <i />
          </span>
        </div>
      );
    case 'read':
      return (
        <div className="rs-fx rs-fade-l rs-read">
          {OUTPUT_LINES.slice(0, 3).map((widths, index) => (
            <Segments key={index} widths={widths} />
          ))}
        </div>
      );
    case 'edit':
      return (
        <div className="rs-fx rs-fade-l rs-edit">
          <Segments widths={[48]} />
          <div className="rs-ln rs-old">
            <b style={{ width: '70%' }} />
          </div>
          <div className="rs-ln rs-new">
            <span className="rs-edit-line">
              <b />
              <span className="rs-caret" />
            </span>
          </div>
        </div>
      );
    case 'image':
      return (
        <div className="rs-fx rs-fade-l rs-scenery rs-paint">
          <svg viewBox="0 0 220 28" aria-hidden="true">
            <g className="rs-paint-all">
              <path className="rs-ridge" d={SCENERY_RIDGE} />
              <circle className="rs-sun" cx="180" cy="9" r="4" />
            </g>
          </svg>
        </div>
      );
    case 'speech':
      return (
        <div className="rs-fx rs-wave">
          <svg viewBox="0 0 400 24" preserveAspectRatio="none" aria-hidden="true">
            <path d={sinePath(8, 50)} />
          </svg>
          <svg
            className="rs-wave-slow"
            viewBox="0 0 400 24"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <path d={sinePath(5, 100)} />
          </svg>
        </div>
      );
    case 'message':
      return (
        <div className="rs-fx rs-fade-v rs-chat">
          <Looped>
            {CHAT_BUBBLES.map(([mine, width], index) => (
              <div key={index} className={`rs-ln${mine ? ' rs-mine' : ''}`}>
                <b style={{ width: `${width}%` }} />
              </div>
            ))}
          </Looped>
        </div>
      );
    case 'tasks':
      return (
        <div className="rs-fx rs-tasks">
          {[62, 48, 70].map((width, index) => (
            <div key={index} className="rs-ln">
              <i />
              <b style={{ width: `${width}%` }} />
            </div>
          ))}
        </div>
      );
    case 'grep':
      return (
        <div className="rs-fx rs-fade-v rs-grep">
          <Looped>
            {CODE_LINES.map((widths, index) => (
              <Segments key={index} widths={widths} matchIndex={CODE_MATCHES[index]} />
            ))}
          </Looped>
        </div>
      );
    case 'web':
      return (
        <div className="rs-fx rs-crawl">
          <svg viewBox="0 0 160 30" aria-hidden="true">
            <g className="rs-crawl-all">
              <line className="rs-l2" x1="14" y1="15" x2="48" y2="6" />
              <line className="rs-l3" x1="48" y1="6" x2="84" y2="23" />
              <line className="rs-l4" x1="14" y1="15" x2="60" y2="27" />
              <line className="rs-l5" x1="84" y1="23" x2="118" y2="8" />
              <line className="rs-l6" x1="118" y1="8" x2="150" y2="20" />
              <circle className="rs-n1" cx="14" cy="15" r="4" />
              <circle className="rs-n2" cx="48" cy="6" r="3" />
              <circle className="rs-n3" cx="84" cy="23" r="3" />
              <circle className="rs-n4" cx="60" cy="27" r="2.5" />
              <circle className="rs-n5" cx="118" cy="8" r="3" />
              <circle className="rs-n6" cx="150" cy="20" r="2.5" />
            </g>
          </svg>
        </div>
      );
    case 'recall':
      return (
        <div className="rs-fx rs-fade-l rs-recall">
          {RECALL_LINES.map((widths, row) => (
            <div key={row} className="rs-ln">
              {widths.map((width, index) => (
                <b
                  key={index}
                  style={{
                    width: `${width}%`,
                    animationDelay: `${-((row * 3 + index) * 0.37) % 2.2}s`,
                  }}
                />
              ))}
            </div>
          ))}
        </div>
      );
    case 'vision':
      return (
        <div className="rs-fx rs-fade-l rs-scenery rs-look">
          <svg viewBox="0 0 220 28" aria-hidden="true">
            <path d={SCENERY_RIDGE} />
            <circle cx="180" cy="9" r="4" />
            <path className="rs-seen rs-seen-1" d="M88,11 L98,6 L108,11" />
            <circle className="rs-seen rs-seen-2" cx="180" cy="9" r="4" />
            <path className="rs-seen rs-seen-3" d="M52,16 L62,12 L72,15" />
            <path className="rs-corner rs-corner-1" d="M0,4V0H5" />
            <path className="rs-corner rs-corner-2" d="M-5,0H0V4" />
            <path className="rs-corner rs-corner-3" d="M0,-4V0H-5" />
            <path className="rs-corner rs-corner-4" d="M5,0H0V-4" />
          </svg>
        </div>
      );
    case 'list':
      return (
        <div className="rs-fx rs-fade-l rs-list">
          {OUTPUT_LINES.slice(2, 5).map((widths, index) => (
            <Segments key={index} widths={widths} />
          ))}
          <span className="rs-select" />
        </div>
      );
    case 'generic':
    case 'browser':
      return null;
  }
}

function sinePath(amplitude: number, period: number): string {
  let d = 'M0 12';
  for (let x = 0; x <= 400; x += 4) {
    d += ` L${x} ${(12 + amplitude * Math.sin((x / period) * 2 * Math.PI)).toFixed(2)}`;
  }
  return d;
}

export const RunningEffect = React.memo(function RunningEffect({
  kind,
}: {
  kind: RunningSurfaceKind;
}): React.ReactElement | null {
  const effect = Effect({ kind });
  if (!effect) return null;
  return (
    <span className="rs-slot" aria-hidden="true">
      {effect}
    </span>
  );
});
