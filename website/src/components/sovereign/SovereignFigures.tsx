/**
 * Diagrams for /sovereign, drawn in the page's own language: ink on paper,
 * Arial Black headings, IBM Plex Mono labels, the Suzent face as the agent.
 * Ink is currentColor and paper is the page background, so both themes work.
 * Animated parts sit in `.motion` groups with a static `.still` fallback for
 * prefers-reduced-motion (see sovereign.module.css).
 */
import type { CSSProperties, ReactNode } from "react";
import styles from "./sovereign.module.css";

type Locale = "en" | "zh-Hans";

const MONO = '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace';
const HEAVY = '"Arial Black", "Helvetica Neue", Arial, sans-serif';
const PAPER: CSSProperties = { fill: "var(--ifm-background-color)" };
const INK = "currentColor";

function Mono({
  x,
  y,
  size = 10,
  weight = 500,
  muted = false,
  anchor,
  caps = false,
  paper = false,
  children,
}: {
  x: number;
  y: number;
  size?: number;
  weight?: number;
  muted?: boolean;
  anchor?: "start" | "middle" | "end";
  caps?: boolean;
  paper?: boolean;
  children: ReactNode;
}) {
  return (
    <text
      x={x}
      y={y}
      fontFamily={MONO}
      fontSize={size}
      fontWeight={weight}
      textAnchor={anchor}
      letterSpacing={caps ? "0.14em" : undefined}
      fill={paper ? undefined : INK}
      style={paper ? PAPER : undefined}
      opacity={muted ? 0.6 : 1}
    >
      {children}
    </text>
  );
}

/** The Suzent face: a rounded square with two square eyes. */
function Face({ x, y, size }: { x: number; y: number; size: number }) {
  const eye = size * 0.21;
  return (
    <g>
      <rect x={x} y={y} width={size} height={size} rx={size * 0.2} fill={INK} />
      <rect x={x + size * 0.21} y={y + size * 0.36} width={eye} height={eye} rx={eye * 0.3} style={PAPER} />
      <rect x={x + size * 0.58} y={y + size * 0.36} width={eye} height={eye} rx={eye * 0.3} style={PAPER} />
    </g>
  );
}

function Packet({ path, dur, begin = "0s" }: { path: string; dur: string; begin?: string }) {
  return (
    <circle r="3" fill={INK} opacity="0">
      <animateMotion path={path} dur={dur} begin={begin} repeatCount="indefinite" />
      <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.1;0.85;1" dur={dur} begin={begin} repeatCount="indefinite" />
    </circle>
  );
}

/** Shows child i for its 1/n share of a repeating cycle. */
function Turn({ i, n, dur, children }: { i: number; n: number; dur: number; children: ReactNode }) {
  const from = i / n;
  const to = (i + 1) / n;
  const values = i === 0 ? "1;0" : "0;1;0";
  const keyTimes = i === 0 ? `0;${to}` : `0;${from};${to}`;
  return (
    <g opacity={i === 0 ? 1 : 0}>
      <animate attributeName="opacity" calcMode="discrete" values={values} keyTimes={keyTimes} dur={`${dur}s`} repeatCount="indefinite" />
      {children}
    </g>
  );
}

const ENGINES = ["GPT", "CLAUDE", "GEMINI", "DEEPSEEK", "LOCAL MODEL"];

/* ---------------- Fig. 01 · vehicle, not engine ---------------- */

const vehicleCopy = {
  en: {
    fig: "FIG. 01 · VEHICLE, NOT ENGINE",
    agent: "THE AGENT",
    owned: "owned by you · lives in files you can read",
    identity: "IDENTITY",
    memory: "MEMORY",
    skills: "SKILLS",
    workspace: "WORKSPACE",
    idLines: ["name: suzent", "persona.md", "your keys"],
    engines: "ENGINE · SWAPPABLE",
    persists: "persists across every engine: memory · skills · context · workspace",
    swap: "switch providers; the agent stays",
    formula: "MODEL ≠ IDENTITY",
    title:
      "A sovereign agent is a vehicle you own, not an engine you rent. Its identity, memory, skills, and workspace live in files you control; the model plugged into it can be GPT, Claude, Gemini, DeepSeek, or a local model, and switching does not reset the agent.",
  },
  "zh-Hans": {
    fig: "图 01 · 是载体，不是引擎",
    agent: "智能体本身",
    owned: "归你所有 · 存在你能读的文件里",
    identity: "身份",
    memory: "记忆",
    skills: "技能",
    workspace: "工作区",
    idLines: ["name: suzent", "persona.md", "你的密钥"],
    engines: "引擎 · 可替换",
    persists: "无论换哪个引擎都会保留：记忆 · 技能 · 上下文 · 工作区",
    swap: "换掉服务商，智能体还在",
    formula: "模型 ≠ 身份",
    title:
      "主权智能体是你拥有的载体，而不是租来的引擎。它的身份、记忆、技能和工作区保存在你掌控的文件里；接入的模型可以是 GPT、Claude、Gemini、DeepSeek 或本地模型，切换模型不会重置智能体。",
  },
};

export function VehicleFigure({ locale }: { locale: Locale }) {
  const t = vehicleCopy[locale];
  const cells = [
    { label: t.identity, lines: t.idLines },
    { label: t.memory, lines: ["2026-12-07.md", "2026-12-08.md", "people.md"] },
    { label: t.skills, lines: ["research/", "briefing/", "release/"] },
    { label: t.workspace, lines: ["~/projects", "~/notebook", "sandbox/"] },
  ];
  const port = { x: 600, y: 189 };
  const engineY = (i: number) => 72 + i * 50;
  const curve = (i: number) =>
    `M${port.x} ${port.y} C640 ${port.y} 630 ${engineY(i) + 19} 664 ${engineY(i) + 19}`;
  const cycle = 10;

  return (
    <figure className={styles.figure}>
      <div className={styles.figureCanvas}>
        <svg viewBox="0 0 960 400" role="img" aria-labelledby="sov-vehicle-title">
          <title id="sov-vehicle-title">{t.title}</title>
          <Mono x={32} y={36} size={11} weight={700} caps>{t.fig}</Mono>
          <Mono x={928} y={36} size={11} weight={700} caps anchor="end">{"{ ∅ }"}</Mono>

          {/* the agent */}
          <rect x="32" y="62" width="560" height="252" fill="none" stroke={INK} strokeWidth="2" />
          <Face x={52} y={82} size={36} />
          <text x="102" y="106" fontFamily={HEAVY} fontSize="22" fontWeight="900" fill={INK}>
            {t.agent}
          </text>
          <Mono x={102} y={126} size={11} muted>{t.owned}</Mono>
          {cells.map((c, i) => {
            const x = 52 + i * 134;
            return (
              <g key={c.label}>
                <rect x={x} y="148" width="126" height="146" fill="none" stroke={INK} strokeWidth="1" />
                <Mono x={x + 12} y={170} size={10} weight={700} caps>{c.label}</Mono>
                <line x1={x + 12} y1="180" x2={x + 114} y2="180" stroke={INK} strokeOpacity="0.25" />
                {c.lines.map((line, k) => (
                  <Mono key={line} x={x + 12} y={204 + k * 22} size={10.5} muted>{line}</Mono>
                ))}
              </g>
            );
          })}

          {/* port */}
          <rect x="592" y="170" width="14" height="38" fill={INK} />

          {/* engines */}
          <Mono x={664} y={60} size={10} weight={700} caps>{t.engines}</Mono>
          {ENGINES.map((name, i) => (
            <g key={name}>
              <path d={curve(i)} fill="none" stroke={INK} strokeOpacity="0.3" strokeDasharray="3 4" />
              <rect x="664" y={engineY(i)} width="264" height="38" fill="none" stroke={INK} strokeWidth="1.2" />
              <text x="680" y={engineY(i) + 25} fontFamily={HEAVY} fontSize="15" fontWeight="900" fill={INK}>
                {name}
              </text>
            </g>
          ))}
          <g className={styles.motion}>
            {ENGINES.map((name, i) => (
              <Turn key={name} i={i} n={ENGINES.length} dur={cycle}>
                <path d={curve(i)} fill="none" stroke={INK} strokeWidth="2" />
                <rect x="664" y={engineY(i)} width="264" height="38" fill={INK} />
                <text x="680" y={engineY(i) + 25} fontFamily={HEAVY} fontSize="15" fontWeight="900" style={PAPER}>
                  {name}
                </text>
                <Mono x={914} y={engineY(i) + 23} size={9} weight={700} caps anchor="end" paper>● ON</Mono>
              </Turn>
            ))}
          </g>
          <g className={styles.still}>
            <path d={curve(1)} fill="none" stroke={INK} strokeWidth="2" />
            <rect x="664" y={engineY(1)} width="264" height="38" fill={INK} />
            <text x="680" y={engineY(1) + 25} fontFamily={HEAVY} fontSize="15" fontWeight="900" style={PAPER}>
              {ENGINES[1]}
            </text>
          </g>
          <Mono x={928} y={340} size={10.5} muted anchor="end">{t.swap}</Mono>

          <Mono x={32} y={340} size={10.5} muted>{t.persists}</Mono>
          <text x="32" y="384" fontFamily={HEAVY} fontSize="30" fontWeight="900" fill={INK}>
            {t.formula}
          </text>
        </svg>
      </div>
    </figure>
  );
}

/* ---------------- the four conditions ---------------- */

const pillarCopy = {
  en: {
    mind: ["ENGINE", "swap the engine · keep the self"],
    authority: ["YOUR LAW", "APPROVE?", "read", "edit", "deploy", "every action crosses a line you drew"],
    vessel: ["YOUR DOMAIN", "laptop", "home server", "phone", "PLATFORM", "runs where you grant it"],
    continuity: ["MACHINE A", "MACHINE B", "memory · skills · config", "keys stay", "the agent moves; secrets do not"],
    titles: [
      "The agent keeps its memory while the model plugged into it changes from GPT to Claude to Gemini to a local model.",
      "Inside your law, the agent may read and edit freely; an action outside it, such as deploy, waits at an approval gate.",
      "The agent runs inside your own domain of laptop, home server, and phone; a platform outside it has no way in.",
      "Memory, skills, and configuration travel from machine A to machine B, while credentials stay on machine A.",
    ],
  },
  "zh-Hans": {
    mind: ["引擎", "换引擎 · 留自我"],
    authority: ["你的规则", "批准？", "read", "edit", "deploy", "每个动作都要跨过你画的线"],
    vessel: ["你的领域", "笔记本", "家用服务器", "手机", "平台", "只在你授权的地方运行"],
    continuity: ["机器 A", "机器 B", "记忆 · 技能 · 配置", "密钥留下", "智能体可以迁移，密钥不会"],
    titles: [
      "智能体保留记忆，接入的模型从 GPT 换到 Claude、Gemini 再到本地模型。",
      "在你的规则之内，智能体可以自由读取和编辑；超出规则的动作（如部署）会停在审批关口等待。",
      "智能体运行在你自己的笔记本、家用服务器和手机组成的领域里；外部平台无法进入。",
      "记忆、技能和配置从机器 A 迁移到机器 B，凭据留在机器 A。",
    ],
  },
};

function PillarSvg({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  return (
    <div className={styles.pillarArt}>
      <svg viewBox="0 0 360 150" role="img" aria-labelledby={id}>
        <title id={id}>{title}</title>
        {children}
      </svg>
    </div>
  );
}

function Chip({ x, y, w, label, solid = false }: { x: number; y: number; w: number; label: string; solid?: boolean }) {
  return (
    <g>
      <rect x={x} y={y} width={w} height="20" fill={solid ? INK : "none"} style={solid ? undefined : PAPER} stroke={INK} strokeWidth="1.2" />
      <Mono x={x + w / 2} y={y + 14} size={10} weight={700} anchor="middle" paper={solid}>{label}</Mono>
    </g>
  );
}

function MindArt({ locale }: { locale: Locale }) {
  const [engine, caption] = pillarCopy[locale].mind;
  const names = ["GPT", "CLAUDE", "GEMINI", "LOCAL"];
  return (
    <PillarSvg id="sov-mind" title={pillarCopy[locale].titles[0]}>
      <rect x="20" y="22" width="150" height="96" fill="none" stroke={INK} strokeWidth="1.8" />
      <Face x={34} y={36} size={24} />
      {[72, 86, 100].map((y, i) => (
        <rect key={y} x="34" y={y} width={120 - i * 26} height="5" fill={INK} opacity="0.3" />
      ))}
      <rect x="170" y="58" width="8" height="24" fill={INK} />
      <line x1="178" y1="70" x2="220" y2="70" stroke={INK} strokeWidth="1.4" />
      <Mono x={222} y={40} size={9} weight={700} caps>{engine}</Mono>
      <rect x="222" y="48" width="118" height="44" fill="none" stroke={INK} strokeWidth="1.8" />
      <g className={styles.motion}>
        <Packet path="M178 70 L220 70" dur="1.2s" />
        {names.map((n, i) => (
          <Turn key={n} i={i} n={names.length} dur={6}>
            <text x="281" y="76" textAnchor="middle" fontFamily={HEAVY} fontSize="15" fontWeight="900" fill={INK}>{n}</text>
          </Turn>
        ))}
      </g>
      <g className={styles.still}>
        <text x="281" y="76" textAnchor="middle" fontFamily={HEAVY} fontSize="15" fontWeight="900" fill={INK}>{names[1]}</text>
      </g>
      <Mono x={20} y={142} size={9.5} muted>{caption}</Mono>
    </PillarSvg>
  );
}

function AuthorityArt({ locale }: { locale: Locale }) {
  const [law, approve, read, edit, deploy, caption] = pillarCopy[locale].authority;
  return (
    <PillarSvg id="sov-authority" title={pillarCopy[locale].titles[1]}>
      <rect x="14" y="22" width="236" height="100" fill="none" stroke={INK} strokeWidth="1.8" />
      <rect x="22" y="14" width={law.length * 9 + 12} height="16" style={PAPER} />
      <Mono x={28} y={26} size={9.5} weight={700} caps>{law}</Mono>
      <Face x={30} y={60} size={24} />
      <path d="M54 72 L136 46" stroke={INK} strokeWidth="1.1" />
      <path d="M54 72 L136 76" stroke={INK} strokeWidth="1.1" />
      <path d="M54 72 L250 104" stroke={INK} strokeWidth="1.1" />
      <path d="M262 104 L284 104" stroke={INK} strokeWidth="1.1" strokeDasharray="3 3" />
      <Chip x={136} y={36} w={64} label={read} />
      <Chip x={136} y={66} w={64} label={edit} />
      <Chip x={286} y={94} w={64} label={deploy} />
      {/* gate on the boundary */}
      <rect x="244" y="92" width="18" height="24" style={PAPER} />
      <line x1="246" y1="90" x2="246" y2="118" stroke={INK} strokeWidth="2" />
      <line x1="260" y1="90" x2="260" y2="118" stroke={INK} strokeWidth="2" />
      <line x1="246" y1="98" x2="260" y2="98" stroke={INK} strokeWidth="2" />
      <Mono x={253} y={84} size={9} weight={700} anchor="middle">{approve}</Mono>
      <g className={styles.motion}>
        <Packet path="M54 72 L136 46" dur="1.6s" />
        <Packet path="M54 72 L136 76" dur="1.6s" begin="0.5s" />
        <circle r="3.5" fill={INK}>
          <animateMotion path="M54 72 L244 102" dur="2.4s" keyTimes="0;0.6;1" keyPoints="0;1;1" calcMode="linear" repeatCount="indefinite" />
          <animate attributeName="opacity" values="1;1;0.2;1;0.2;1" keyTimes="0;0.6;0.7;0.8;0.9;1" dur="2.4s" repeatCount="indefinite" />
        </circle>
      </g>
      <Mono x={14} y={142} size={9.5} muted>{caption}</Mono>
    </PillarSvg>
  );
}

function Laptop({ x, y }: { x: number; y: number }) {
  return (
    <g>
      <rect x={x} y={y} width="34" height="22" fill="none" stroke={INK} strokeWidth="1.4" />
      <path d={`M${x - 5} ${y + 26} h44`} stroke={INK} strokeWidth="1.8" />
    </g>
  );
}

function VesselArt({ locale }: { locale: Locale }) {
  const [domain, laptop, server, phone, platform, caption] = pillarCopy[locale].vessel;
  return (
    <PillarSvg id="sov-vessel" title={pillarCopy[locale].titles[2]}>
      <rect x="14" y="22" width="236" height="100" fill="none" stroke={INK} strokeWidth="1.8" strokeDasharray="6 4" />
      <rect x="22" y="14" width={domain.length * 9 + 12} height="16" style={PAPER} />
      <Mono x={28} y={26} size={9.5} weight={700} caps>{domain}</Mono>
      <line x1="64" y1="64" x2="116" y2="64" stroke={INK} strokeOpacity="0.4" />
      <line x1="150" y1="64" x2="196" y2="64" stroke={INK} strokeOpacity="0.4" />
      <Laptop x={30} y={50} />
      {/* home server running the agent */}
      <rect x="116" y="42" width="34" height="44" fill="none" stroke={INK} strokeWidth="1.4" />
      <Face x={122} y={50} size={22} />
      <line x1="122" y1="80" x2="144" y2="80" stroke={INK} strokeWidth="1.2" />
      {/* phone */}
      <rect x="198" y="46" width="22" height="36" rx="4" fill="none" stroke={INK} strokeWidth="1.4" />
      <line x1="205" y1="77" x2="213" y2="77" stroke={INK} strokeWidth="1.2" />
      <Mono x={47} y={104} size={9} muted anchor="middle">{laptop}</Mono>
      <Mono x={133} y={104} size={9} muted anchor="middle">{server}</Mono>
      <Mono x={209} y={104} size={9} muted anchor="middle">{phone}</Mono>
      {/* platform, kept out */}
      <path d="M286 74 a14 14 0 0 1 8 -26 a18 18 0 0 1 34 4 a12 12 0 0 1 4 22 z" fill="none" stroke={INK} strokeWidth="1.4" strokeOpacity="0.55" />
      <Mono x={312} y={94} size={9} weight={700} caps muted anchor="middle">{platform}</Mono>
      <line x1="250" y1="64" x2="284" y2="64" stroke={INK} strokeOpacity="0.55" strokeDasharray="3 3" />
      <path d="M262 58 l10 10 M272 58 l-10 10" stroke={INK} strokeWidth="1.8" />
      <g className={styles.motion}>
        <Packet path="M64 64 L116 64" dur="1.8s" />
        <Packet path="M196 64 L150 64" dur="1.8s" begin="0.9s" />
      </g>
      <Mono x={14} y={142} size={9.5} muted>{caption}</Mono>
    </PillarSvg>
  );
}

function Key({ x, y }: { x: number; y: number }) {
  return (
    <g>
      <circle cx={x + 5} cy={y + 5} r="5" fill="none" stroke={INK} strokeWidth="1.6" />
      <path d={`M${x + 10} ${y + 5} h12 M${x + 18} ${y + 5} v4 M${x + 22} ${y + 5} v4`} stroke={INK} strokeWidth="1.6" />
    </g>
  );
}

function ContinuityArt({ locale }: { locale: Locale }) {
  const [a, b, cargo, keys, caption] = pillarCopy[locale].continuity;
  const agentIn = (x: number) => (
    <g>
      <Face x={x + 12} y={46} size={22} />
      {[76, 88].map((y, i) => (
        <rect key={y} x={x + 12} y={y} width={80 - i * 24} height="5" fill={INK} opacity="0.3" />
      ))}
    </g>
  );
  return (
    <PillarSvg id="sov-continuity" title={pillarCopy[locale].titles[3]}>
      <Mono x={14} y={26} size={9.5} weight={700} caps>{a}</Mono>
      <Mono x={346} y={26} size={9.5} weight={700} caps anchor="end">{b}</Mono>
      <rect x="14" y="34" width="112" height="76" fill="none" stroke={INK} strokeWidth="1.8" />
      <rect x="234" y="34" width="112" height="76" fill="none" stroke={INK} strokeWidth="1.8" />
      {agentIn(14)}
      <Key x={92} y={48} />
      <Mono x={14} y={124} size={9} muted>{keys}</Mono>
      <line x1="126" y1="72" x2="234" y2="72" stroke={INK} strokeWidth="1.2" strokeDasharray="4 3" />
      <Mono x={180} y={124} size={9} anchor="middle" muted>{cargo}</Mono>
      <g className={styles.motion}>
        <Packet path="M126 72 L234 72" dur="2.4s" />
        <Packet path="M126 72 L234 72" dur="2.4s" begin="0.8s" />
        <Packet path="M126 72 L234 72" dur="2.4s" begin="1.6s" />
        <g opacity="0">
          <animate attributeName="opacity" values="0;0;1;1;0" keyTimes="0;0.35;0.5;0.9;1" dur="4.8s" repeatCount="indefinite" />
          {agentIn(234)}
        </g>
      </g>
      <g className={styles.still}>{agentIn(234)}</g>
      <Mono x={14} y={142} size={9.5} muted>{caption}</Mono>
    </PillarSvg>
  );
}

export const PILLAR_ART = [MindArt, AuthorityArt, VesselArt, ContinuityArt];
