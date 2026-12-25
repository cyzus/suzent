import React, { useEffect, useRef, type CSSProperties } from 'react';
import type { ApprovalState } from './ToolCallBlock';
import { normalizeToolName } from './toolSummary';
import {
  createToolGlyphAnimator,
  pickToolSvgGlyphKind,
  toolGlyphMarkup,
  type ToolSvgGlyphKind,
} from '../../../../packages/suzent-bot-core/src/toolGlyph';
export type { ToolSvgGlyphKind } from '../../../../packages/suzent-bot-core/src/toolGlyph';
import {
  ArrowDownOnSquareIcon,
  BoltIcon,
  CalendarDaysIcon,
  ChatBubbleLeftRightIcon,
  CircleStackIcon,
  CodeBracketIcon,
  ClipboardDocumentCheckIcon,
  ClipboardDocumentListIcon,
  ClockIcon,
  CommandLineIcon,
  CpuChipIcon,
  CursorArrowRaysIcon,
  DocumentPlusIcon,
  DocumentTextIcon,
  EyeIcon,
  FilmIcon,
  FlagIcon,
  FolderIcon,
  FolderOpenIcon,
  GlobeAltIcon,
  MagnifyingGlassIcon,
  NoSymbolIcon,
  PaintBrushIcon,
  PaperAirplaneIcon,
  PencilSquareIcon,
  PhotoIcon,
  PlayIcon,
  QuestionMarkCircleIcon,
  RectangleGroupIcon,
  SignalIcon,
  SpeakerWaveIcon,
  StopIcon,
  UserGroupIcon,
  WrenchScrewdriverIcon,
} from '@heroicons/react/24/outline';

export type ToolGroupIconProps = {
  toolName: string;
  approvalState?: ApprovalState;
  isStreaming?: boolean;
  hasOutput?: boolean;
};

export type ToolIconAnimationKind =
  | 'none'
  | 'pending'
  | 'terminal'
  | 'scan'
  | 'typewriter'
  | 'radar'
  | 'signal'
  | 'memory'
  | 'snap'
  | 'cursor';

/** What a running tool's header acts out while it works; see RunningEffect. */
export type RunningSurfaceKind =
  | 'command'
  | 'commandWatch'
  | 'delegate'
  | 'skill'
  | 'schedule'
  | 'generic'
  | 'read'
  | 'edit'
  | 'browser'
  | 'image'
  | 'speech'
  | 'message'
  | 'tasks'
  | 'grep'
  | 'web'
  | 'recall'
  | 'vision'
  | 'list';

const EXACT_TOOL_ICONS = {
  // Filesystem
  read_file: DocumentTextIcon,
  write_file: DocumentPlusIcon,
  edit_file: PencilSquareIcon,
  glob_search: FolderOpenIcon,
  grep_search: MagnifyingGlassIcon,

  // Shell & Processes
  run_command: CommandLineIcon,
  start_command: PlayIcon,
  check_command: SignalIcon,
  stop_command: StopIcon,
  run_code: CodeBracketIcon,

  // Web & Browser
  web_search: GlobeAltIcon,
  webpage_fetch: ArrowDownOnSquareIcon,
  browser_action: CursorArrowRaysIcon,

  // Memory & Recall
  memory_search: CpuChipIcon,
  memory_update: CpuChipIcon,
  session_search: ChatBubbleLeftRightIcon,

  // Planning, Tasks & Automation
  manage_goal: FlagIcon,
  create_tasks: ClipboardDocumentListIcon,
  update_task: ClipboardDocumentCheckIcon,
  manage_board: ClipboardDocumentCheckIcon,
  list_tasks: ClipboardDocumentListIcon,
  schedule_cron: CalendarDaysIcon,
  skill_execute: BoltIcon,
  search_tools: MagnifyingGlassIcon,

  // Multimodal & Interaction
  render_ui: RectangleGroupIcon,
  ask_question: QuestionMarkCircleIcon,
  get_location: QuestionMarkCircleIcon,
  generate_image: PhotoIcon,
  edit_image: PaintBrushIcon,
  analyze_image: EyeIcon,
  analyze_visual: EyeIcon,
  generate_video: FilmIcon,
  check_video_status: FilmIcon,
  speak: SpeakerWaveIcon,
  social_message: PaperAirplaneIcon,

  // Delegation & Agents
  agent: UserGroupIcon,
  agent_list: UserGroupIcon,
  agent_read: UserGroupIcon,
  agent_send: UserGroupIcon,
  agent_dispatch: UserGroupIcon,
  agent_stop: UserGroupIcon,
} as const;

export function pickToolIcon(toolName: string, approvalState?: ApprovalState) {
  if (approvalState === 'pending') return ClockIcon;
  if (approvalState === 'denied') return NoSymbolIcon;

  const canonical = normalizeToolName(toolName);
  if (canonical in EXACT_TOOL_ICONS) {
    return EXACT_TOOL_ICONS[canonical as keyof typeof EXACT_TOOL_ICONS];
  }

  // Fallback heuristics for custom MCP tools or future extensions
  if (canonical.includes('agent') || canonical.includes('subagent')) return UserGroupIcon;
  if (canonical.includes('memory')) return CpuChipIcon;
  if (canonical.includes('session') || canonical.includes('chat')) return ChatBubbleLeftRightIcon;
  if (canonical.includes('browser')) return CursorArrowRaysIcon;
  if (canonical.includes('fetch') || canonical.includes('scrape')) return ArrowDownOnSquareIcon;
  if (canonical.includes('web')) return GlobeAltIcon;
  if (canonical.includes('glob') || canonical.includes('dir')) return FolderOpenIcon;
  if (canonical.includes('search') || canonical.includes('grep') || canonical.includes('find'))
    return MagnifyingGlassIcon;
  if (canonical.includes('edit') || canonical.includes('patch') || canonical.includes('replace'))
    return PencilSquareIcon;
  if (canonical.includes('write') || canonical.includes('create_file')) return DocumentPlusIcon;
  if (canonical.includes('read')) return DocumentTextIcon;
  if (canonical.includes('file') || canonical.includes('folder')) return FolderIcon;
  if (
    canonical.includes('bash') ||
    canonical.includes('shell') ||
    canonical.includes('python') ||
    canonical.includes('command') ||
    canonical.includes('cmd') ||
    canonical.includes('exec')
  )
    return CommandLineIcon;
  if (canonical.includes('database') || canonical.includes('sql') || canonical.includes('db'))
    return CircleStackIcon;
  if (canonical.includes('goal')) return FlagIcon;
  if (canonical.includes('task') || canonical.includes('plan') || canonical.includes('todo'))
    return ClipboardDocumentListIcon;
  if (canonical.includes('schedule') || canonical.includes('cron')) return CalendarDaysIcon;
  if (canonical.includes('skill')) return BoltIcon;
  if (canonical.includes('image') || canonical.includes('photo')) return PhotoIcon;
  if (canonical.includes('video')) return FilmIcon;
  if (canonical.includes('speak') || canonical.includes('audio') || canonical.includes('voice'))
    return SpeakerWaveIcon;

  return WrenchScrewdriverIcon;
}

export function pickToolAnimationKind(
  toolName: string,
  approvalState?: ApprovalState,
  isStreaming = false,
  hasOutput = false
): ToolIconAnimationKind {
  if (approvalState === 'denied') return 'none';
  if (approvalState === 'pending') return 'pending';
  if (!isStreaming || hasOutput) return 'none';

  const canonical = normalizeToolName(toolName);

  switch (canonical) {
    case 'run_command':
    case 'start_command':
    case 'stop_command':
    case 'run_code':
      return 'terminal';
    case 'check_command':
    case 'speak':
    case 'social_message':
      return 'signal';
    case 'read_file':
    case 'webpage_fetch':
    case 'analyze_image':
    case 'analyze_visual':
    case 'agent_read':
      return 'scan';
    case 'write_file':
    case 'edit_file':
    case 'create_tasks':
    case 'update_task':
    case 'manage_goal':
    case 'edit_image':
    case 'generate_image':
    case 'generate_video':
    case 'render_ui':
      return 'typewriter';
    case 'glob_search':
    case 'grep_search':
    case 'web_search':
    case 'search_tools':
    case 'list_tasks':
    case 'agent_list':
      return 'radar';
    case 'memory_search':
    case 'session_search':
    case 'agent':
    case 'agent_send':
    case 'agent_dispatch':
      return 'memory';
    case 'skill_execute':
    case 'schedule_cron':
      return 'snap';
    case 'browser_action':
      return 'cursor';
    default:
      break;
  }

  if (
    canonical.includes('bash') ||
    canonical.includes('shell') ||
    canonical.includes('command') ||
    canonical.includes('cmd')
  )
    return 'terminal';
  if (canonical.includes('read') || canonical.includes('fetch')) return 'scan';
  if (canonical.includes('write') || canonical.includes('edit')) return 'typewriter';
  if (canonical.includes('search') || canonical.includes('grep') || canonical.includes('glob'))
    return 'radar';
  if (canonical.includes('memory')) return 'memory';
  if (canonical.includes('browser')) return 'cursor';

  return 'terminal';
}

const EXACT_RUNNING_SURFACES: Record<string, RunningSurfaceKind> = {
  run_command: 'command',
  start_command: 'command',
  run_code: 'command',
  check_command: 'commandWatch',
  stop_command: 'commandWatch',
  agent: 'delegate',
  agent_stop: 'delegate',
  agent_dispatch: 'delegate',
  agent_send: 'delegate',
  skill_execute: 'skill',
  schedule_cron: 'schedule',
  read_file: 'read',
  write_file: 'edit',
  edit_file: 'edit',
  webpage_fetch: 'browser',
  browser_action: 'browser',
  generate_image: 'image',
  edit_image: 'image',
  generate_video: 'image',
  speak: 'speech',
  social_message: 'message',
  ask_question: 'message',
  get_location: 'message',
  render_ui: 'message',
  create_tasks: 'tasks',
  update_task: 'tasks',
  manage_board: 'tasks',
  manage_goal: 'tasks',
  grep_search: 'grep',
  glob_search: 'grep',
  search_tools: 'grep',
  web_search: 'web',
  memory_search: 'recall',
  session_search: 'recall',
  analyze_image: 'vision',
  analyze_visual: 'vision',
  check_video_status: 'vision',
  list_tasks: 'list',
  agent_list: 'list',
  agent_read: 'list',
};

export function pickToolRunningSurface(toolName: string): RunningSurfaceKind {
  const canonical = normalizeToolName(toolName);
  const exact = EXACT_RUNNING_SURFACES[canonical];
  if (exact) return exact;

  if (canonical.includes('memory') || canonical.includes('session')) return 'recall';
  if (canonical.includes('search') || canonical.includes('grep') || canonical.includes('glob'))
    return 'grep';
  if (canonical.includes('vision') || canonical.includes('analyze')) return 'vision';
  if (canonical.includes('image') || canonical.includes('video')) return 'image';
  if (canonical.includes('write') || canonical.includes('edit')) return 'edit';
  if (canonical.includes('read') || canonical.includes('file')) return 'read';
  if (canonical.includes('fetch') || canonical.includes('browser')) return 'browser';
  if (canonical.includes('speak')) return 'speech';
  if (canonical.includes('message')) return 'message';
  return 'generic';
}

export function runningSurfaceClass(kind: RunningSurfaceKind): string {
  return `running-surface running-surface--${kind}`;
}

export function pickToolRunningSurfaceClass(toolName: string): string {
  return runningSurfaceClass(pickToolRunningSurface(toolName));
}

/**
 * Typing timing for a command label: --n characters typed at 45ms each, then the Enter flash.
 * Long commands are capped so the output starts within ~1.2s.
 */
export function commandTypingStyle(text: string): CSSProperties {
  const chars = Math.max(1, Math.min(text.length, 26));
  return { '--rs-chars': chars, '--rs-type': `${chars * 45}ms` } as CSSProperties;
}

/** Shared mechanical glyph choreography; native clients draw the same scene. */
const AnimatedToolGlyphSvg: React.FC<{ kind: ToolSvgGlyphKind }> = React.memo(({ kind }) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const step = createToolGlyphAnimator(svg, kind);
    const startedAt = performance.now();
    let frameId = 0;
    const tick = (now: number) => {
      step((now - startedAt) / 1000);
      frameId = requestAnimationFrame(tick);
    };
    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [kind]);
  return (
    <svg
      ref={svgRef}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.25}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="w-3.5 h-3.5 overflow-visible"
      data-tool-svg={kind}
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: toolGlyphMarkup[kind] }}
    />
  );
});
AnimatedToolGlyphSvg.displayName = 'AnimatedToolGlyphSvg';

export function ToolGroupIcon({
  toolName,
  approvalState,
  isStreaming = false,
  hasOutput = false,
}: ToolGroupIconProps) {
  const Icon = pickToolIcon(toolName, approvalState);
  const animKind = pickToolAnimationKind(toolName, approvalState, isStreaming, hasOutput);
  const animClass = animKind !== 'none' ? `tool-icon-anim-${animKind}` : '';

  if (animKind !== 'none') {
    const glyphKind = pickToolSvgGlyphKind(toolName, animKind);
    return (
      <span
        className={`tool-group-icon inline-flex items-center justify-center shrink-0 transition-opacity duration-300 ${animClass}`.trim()}
        data-anim={animKind}
        aria-hidden="true"
      >
        <AnimatedToolGlyphSvg kind={glyphKind} />
      </span>
    );
  }

  return (
    <span
      className="tool-group-icon inline-flex items-center justify-center shrink-0 transition-opacity duration-300"
      data-anim="none"
      aria-hidden="true"
    >
      <Icon className="w-3.5 h-3.5 stroke-[2.25]" />
    </span>
  );
}
