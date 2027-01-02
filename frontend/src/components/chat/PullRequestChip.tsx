import React, { useEffect, useRef, useState } from 'react';
import type { JSX } from 'react';
import { createPortal } from 'react-dom';
import {
  ArrowPathIcon,
  ArrowTopRightOnSquareIcon,
  ClipboardDocumentIcon,
  CodeBracketIcon,
  DocumentTextIcon,
  LinkIcon,
} from '@heroicons/react/24/outline';
import { I18nContext, tForLocale } from '../../i18n';
import type { GitPullRequestStatus } from '../../lib/api';
import { openUrl } from '../../lib/desktop';
import {
  isPrClosedOrMerged,
  prCiBadge,
  prMergeBadge,
  prReviewBadge,
  prStateMeta,
  refreshActiveChatPullRequests,
  refreshPullRequestStatus,
  requestPullRequestStatusOnHover,
  requestPullRequestStatusOnVisible,
  useActivePullRequestChatId,
  usePullRequestLookupMeta,
  usePullRequestStatus,
  type ParsedPullRequestUrl,
  type PrStateKind,
} from '../../lib/pullRequestStatus';
import { ContextMenu } from '../ContextMenu';
import { InformationPopover } from '../InformationPopover';
import { itemBase, itemDefault } from '../contextMenuStyles';

function useTranslate() {
  const ctx = React.useContext(I18nContext);
  return ctx
    ? ctx.t
    : (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params);
}

const CHIP_TONE_CLASSES: Record<PrStateKind | 'unknown', string> = {
  open:
    'border-emerald-300/80 bg-emerald-50/75 text-emerald-950 hover:border-emerald-400 hover:bg-emerald-100/75 ' +
    'dark:border-emerald-800/80 dark:bg-emerald-950/35 dark:text-emerald-100 dark:hover:border-emerald-700 dark:hover:bg-emerald-950/55',
  merged:
    'border-purple-300/80 bg-purple-50/75 text-purple-950 hover:border-purple-400 hover:bg-purple-100/75 ' +
    'dark:border-purple-800/80 dark:bg-purple-950/35 dark:text-purple-100 dark:hover:border-purple-700 dark:hover:bg-purple-950/55',
  closed:
    'border-rose-300/80 bg-rose-50/75 text-rose-950 hover:border-rose-400 hover:bg-rose-100/75 ' +
    'dark:border-rose-800/80 dark:bg-rose-950/35 dark:text-rose-100 dark:hover:border-rose-700 dark:hover:bg-rose-950/55',
  draft:
    'border-neutral-300/90 bg-neutral-100/85 text-neutral-700 hover:border-neutral-400 hover:bg-neutral-200/75 ' +
    'dark:border-zinc-700 dark:bg-zinc-800/70 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/75',
  unknown:
    'border-neutral-300/85 bg-white text-neutral-800 hover:border-neutral-400 hover:bg-neutral-100 ' +
    'dark:border-zinc-700 dark:bg-zinc-800/90 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/80',
};

const NUMBER_TONE_CLASSES: Record<PrStateKind | 'unknown', string> = {
  open: 'text-emerald-700/80 dark:text-emerald-300/80',
  merged: 'text-purple-700/80 dark:text-purple-300/80',
  closed: 'text-rose-700/80 dark:text-rose-300/80',
  draft: 'text-neutral-500 dark:text-zinc-400',
  unknown: 'text-neutral-500 dark:text-zinc-400',
};

const BADGE_PILL_CLASSES: Record<PrStateKind, string> = {
  open: 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800/80 dark:bg-emerald-950/50 dark:text-emerald-300',
  merged:
    'border-purple-200 bg-purple-50 text-purple-700 dark:border-purple-800/80 dark:bg-purple-950/50 dark:text-purple-300',
  closed:
    'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800/80 dark:bg-rose-950/50 dark:text-rose-300',
  draft:
    'border-neutral-200 bg-neutral-100 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300',
};

export function PrStateIcon({
  pr,
  className = 'h-3.5 w-3.5 shrink-0',
  fallback = false,
}: {
  pr?: GitPullRequestStatus | null;
  className?: string;
  fallback?: boolean;
}): JSX.Element | null {
  const t = useTranslate();
  const meta = pr ? prStateMeta(t, pr) : null;
  if (!meta) {
    if (!fallback) return null;
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        data-pr-icon="unknown"
        className={`${className} text-neutral-500 dark:text-zinc-400`}
      >
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="12.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M8.5 3.5h1.5a1.5 1.5 0 0 1 1.5 1.5v5.75" />
      </svg>
    );
  }

  if (meta.kind === 'merged') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        data-pr-icon="merged"
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="11.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M4.5 5.25c0 2.5 2 4.5 5.25 4.5" />
      </svg>
    );
  }

  if (meta.kind === 'closed') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        data-pr-icon="closed"
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="12.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M11.5 7.5v3.25" />
        <path d="M10 2.5l3 3M13 2.5l-3 3" />
      </svg>
    );
  }

  if (meta.kind === 'draft') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        data-pr-icon="draft"
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="12.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M11.5 6.5v.5M11.5 9v.5" />
      </svg>
    );
  }

  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      role="img"
      aria-label={meta.label}
      data-pr-icon="open"
      className={`${className} ${meta.className}`}
    >
      <title>{meta.label}</title>
      <circle cx="4.5" cy="3.5" r="1.75" />
      <circle cx="4.5" cy="12.5" r="1.75" />
      <circle cx="11.5" cy="12.5" r="1.75" />
      <path d="M4.5 5.25v5.5" />
      <path d="M8.5 3.5h1.5a1.5 1.5 0 0 1 1.5 1.5v5.75" />
    </svg>
  );
}

function GitBranchMiniIcon({ className }: { className?: string }): JSX.Element {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <circle cx="5" cy="3.5" r="1.5" />
      <circle cx="11" cy="5.5" r="1.5" />
      <circle cx="5" cy="12.5" r="1.5" />
      <path d="M5 5v6" />
      <path d="M11 7c0 2.5-1.5 3.5-6 3.5" />
    </svg>
  );
}

function normalizeUrlForCompare(value: string): string {
  return value
    .trim()
    .replace(/^https?:\/\//i, '')
    .replace(/^www\./i, '')
    .replace(/\/+$/, '')
    .toLowerCase();
}

function usePrHoverCard(disabled: boolean) {
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const clear = () => {
    if (timer.current) {
      clearTimeout(timer.current);
      timer.current = null;
    }
  };
  useEffect(() => {
    if (disabled) {
      clear();
      setOpen(false);
    }
  }, [disabled]);
  useEffect(() => () => clear(), []);

  const onEnter = () => {
    if (disabled) return;
    clear();
    timer.current = setTimeout(() => setOpen(true), 120);
  };
  const onLeave = () => {
    clear();
    timer.current = setTimeout(() => setOpen(false), 160);
  };
  const closeNow = () => {
    clear();
    setOpen(false);
  };
  return { open, onEnter, onLeave, closeNow };
}

function copyText(text: string): void {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    void navigator.clipboard.writeText(text).catch(() => undefined);
  }
}

let sharedChipObserver: IntersectionObserver | null = null;
const chipVisibilityCallbacks = new Map<Element, () => void>();

function ensureChipObserver(): IntersectionObserver | null {
  if (typeof IntersectionObserver === 'undefined') return null;
  if (!sharedChipObserver) {
    sharedChipObserver = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const callback = chipVisibilityCallbacks.get(entry.target);
          chipVisibilityCallbacks.delete(entry.target);
          sharedChipObserver?.unobserve(entry.target);
          if (chipVisibilityCallbacks.size === 0 && sharedChipObserver) {
            sharedChipObserver.disconnect();
            sharedChipObserver = null;
          }
          callback?.();
        }
      },
      { rootMargin: '120px 0px', threshold: 0 }
    );
  }
  return sharedChipObserver;
}

function observeChipVisibility(element: Element, onVisible: () => void): () => void {
  const observer = ensureChipObserver();
  if (!observer) return () => undefined;
  chipVisibilityCallbacks.set(element, onVisible);
  observer.observe(element);
  return () => {
    chipVisibilityCallbacks.delete(element);
    sharedChipObserver?.unobserve(element);
    if (chipVisibilityCallbacks.size === 0 && sharedChipObserver) {
      sharedChipObserver.disconnect();
      sharedChipObserver = null;
    }
  };
}

export const PullRequestHoverCardContent: React.FC<{
  parsed: ParsedPullRequestUrl;
  href: string;
  pr?: GitPullRequestStatus | null;
  isLoading?: boolean;
  isUnavailable?: boolean;
  onTitleClick?: (e: React.MouseEvent<HTMLAnchorElement>) => void;
}> = ({ parsed, href, pr, isLoading = false, isUnavailable = false, onTitleClick }) => {
  const t = useTranslate();
  const stateMeta = pr ? prStateMeta(t, pr) : null;
  const closedOrMerged = pr ? isPrClosedOrMerged(pr) : false;
  const ciBadge = pr && !closedOrMerged ? prCiBadge(t, pr) : null;
  const reviewBadge = pr && !closedOrMerged ? prReviewBadge(t, pr) : null;
  const mergeBadge = pr && !closedOrMerged ? prMergeBadge(t, pr) : null;
  const metaBadges = [ciBadge, reviewBadge, mergeBadge].filter(
    (entry): entry is { label: string; className: string } => entry !== null
  );

  return (
    <div className="space-y-1.5 px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex min-w-0 items-center gap-1.5 font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
          <PrStateIcon
            pr={pr}
            fallback
            className={`h-3.5 w-3.5 shrink-0 ${isLoading ? 'animate-pulse' : ''}`}
          />
          <span className="truncate">
            {parsed.owner}/{parsed.repo}#{parsed.number}
          </span>
        </span>
        {stateMeta ? (
          <span
            className={`shrink-0 border px-1.5 py-px font-sans text-[10px] font-medium leading-tight ${BADGE_PILL_CLASSES[stateMeta.kind]}`}
          >
            {stateMeta.label}
          </span>
        ) : isLoading ? (
          <span
            aria-hidden="true"
            className="h-4 w-11 shrink-0 animate-pulse bg-neutral-200/80 dark:bg-zinc-800"
          />
        ) : null}
      </div>

      {stateMeta ? (
        <>
          {pr?.title && (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              onClick={onTitleClick}
              className="block font-sans text-xs font-medium leading-snug text-zinc-900 hover:underline dark:text-zinc-100 line-clamp-2 no-underline"
            >
              {pr.title}
            </a>
          )}

          {pr?.head_branch && (
            <div className="flex items-center gap-1.5 font-mono text-[10.5px] text-neutral-500 dark:text-zinc-400">
              <GitBranchMiniIcon className="h-3 w-3 shrink-0 text-neutral-400 dark:text-zinc-500" />
              <span className="truncate">{pr.head_branch}</span>
            </div>
          )}

          {metaBadges.length > 0 && (
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 pt-0.5 font-mono text-[10.5px]">
              {metaBadges.map((badge) => (
                <span key={badge.label} className={badge.className}>
                  {badge.label}
                </span>
              ))}
            </div>
          )}
        </>
      ) : isLoading ? (
        <div className="space-y-1.5 pt-0.5" data-pr-loading="true" aria-busy="true">
          <div className="h-3.5 w-4/5 animate-pulse bg-neutral-200/80 dark:bg-zinc-800" />
          <div className="flex items-center gap-2">
            <div className="h-2.5 w-24 animate-pulse bg-neutral-200/65 dark:bg-zinc-800/80" />
            <div className="h-2.5 w-14 animate-pulse bg-neutral-200/65 dark:bg-zinc-800/80" />
          </div>
        </div>
      ) : isUnavailable ? (
        <p
          data-pr-unavailable="true"
          className="font-sans text-[11px] text-neutral-400 dark:text-zinc-500"
        >
          {t('status.gitPrStatusUnavailable')}
        </p>
      ) : null}
    </div>
  );
};

export const PullRequestLinkChip: React.FC<{
  parsed: ParsedPullRequestUrl;
  href: string;
  rawText: string;
  children: React.ReactNode;
  onClick: (e: React.MouseEvent<HTMLAnchorElement>) => void;
}> = ({ parsed, href, rawText, children, onClick }) => {
  const t = useTranslate();
  const pr = usePullRequestStatus(parsed.key);
  const lookupMeta = usePullRequestLookupMeta(parsed.key);
  const activeChatId = useActivePullRequestChatId();
  const anchorRef = useRef<HTMLAnchorElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const [cardStyle, setCardStyle] = useState<React.CSSProperties | null>(null);
  const [menuAnchor, setMenuAnchor] = useState<{ x: number; y: number } | null>(null);
  const { open, onEnter, onLeave, closeNow } = usePrHoverCard(menuAnchor !== null);

  const stateMeta = pr ? prStateMeta(t, pr) : null;
  const hasState = Boolean(stateMeta);
  const isLoading = !hasState && lookupMeta?.status === 'loading';
  const isUnavailable = !hasState && lookupMeta?.status === 'unavailable';
  const toneKey: PrStateKind | 'unknown' = stateMeta?.kind ?? 'unknown';
  const closedOrMerged = pr ? isPrClosedOrMerged(pr) : false;
  const ciBadge = pr && !closedOrMerged ? prCiBadge(t, pr) : null;
  const reviewBadge = pr && !closedOrMerged ? prReviewBadge(t, pr) : null;
  const mergeBadge = pr && !closedOrMerged ? prMergeBadge(t, pr) : null;
  const metaBadges = [ciBadge, reviewBadge, mergeBadge].filter(
    (entry): entry is { label: string; className: string } => entry !== null
  );

  const isBareUrl =
    !rawText.trim() || normalizeUrlForCompare(rawText) === normalizeUrlForCompare(href);
  const subpathSuffix = parsed.subpath ? `/${parsed.subpath}` : '';
  const prRef = `${parsed.owner}/${parsed.repo}#${parsed.number}`;
  const filesUrl = `https://github.com/${parsed.owner}/${parsed.repo}/pull/${parsed.number}/files`;

  const ariaLabel = [prRef, stateMeta?.label, pr?.title, ...metaBadges.map((b) => b.label)]
    .filter(Boolean)
    .join(' · ');

  useEffect(() => {
    if (hasState) return;
    const el = anchorRef.current;
    if (!el) return;
    return observeChipVisibility(el, () => {
      requestPullRequestStatusOnVisible({
        owner: parsed.owner,
        repo: parsed.repo,
        number: parsed.number,
      });
    });
  }, [hasState, parsed.owner, parsed.repo, parsed.number]);

  const handleChipEnter = () => {
    requestPullRequestStatusOnHover({
      owner: parsed.owner,
      repo: parsed.repo,
      number: parsed.number,
    });
    onEnter();
  };

  useEffect(() => {
    if (!open || !anchorRef.current) return;

    const updatePosition = () => {
      const anchor = anchorRef.current;
      if (!anchor) return;
      const rect = anchor.getBoundingClientRect();
      const margin = 12;
      const gap = 6;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const width = Math.min(340, Math.max(220, vw - margin * 2));
      const left = Math.min(
        Math.max(rect.left + rect.width / 2 - width / 2, margin),
        vw - width - margin
      );
      const naturalHeight = cardRef.current?.scrollHeight ?? 96;
      const spaceBelow = vh - rect.bottom - margin - gap;
      const spaceAbove = rect.top - margin - gap;
      const placeBelow = naturalHeight <= spaceBelow || spaceBelow >= spaceAbove;
      const top = Math.min(
        Math.max(placeBelow ? rect.bottom + gap : rect.top - gap - naturalHeight, margin),
        vh - naturalHeight - margin
      );
      setCardStyle({ left, top, width });
    };

    updatePosition();
    const raf = requestAnimationFrame(updatePosition);
    window.addEventListener('resize', updatePosition);
    window.addEventListener('scroll', updatePosition, true);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', updatePosition);
      window.removeEventListener('scroll', updatePosition, true);
    };
  }, [open, pr, lookupMeta?.status]);

  const hoverPopover =
    open && typeof document !== 'undefined'
      ? createPortal(
          <InformationPopover
            ref={cardRef}
            data-pr-popover={parsed.key}
            className="fixed z-9999 p-0 overflow-hidden"
            style={cardStyle ?? { left: -9999, top: -9999, width: 320 }}
            onMouseEnter={onEnter}
            onMouseLeave={onLeave}
          >
            <PullRequestHoverCardContent
              parsed={parsed}
              href={href}
              pr={pr}
              isLoading={isLoading}
              isUnavailable={isUnavailable}
              onTitleClick={(e) => {
                closeNow();
                onClick(e);
              }}
            />
          </InformationPopover>,
          document.body
        )
      : null;

  const contextMenu =
    menuAnchor && typeof document !== 'undefined' ? (
      <ContextMenu
        anchor={menuAnchor}
        onClose={() => setMenuAnchor(null)}
        returnFocus={anchorRef.current ?? undefined}
        label={t('status.gitPrMenuLabel')}
        rootDataAttrs={{ 'data-pr-context-menu': parsed.key }}
      >
        <button
          type="button"
          role="menuitem"
          className={`${itemBase} ${itemDefault}`}
          onClick={() => {
            setMenuAnchor(null);
            void openUrl(href);
          }}
        >
          <ArrowTopRightOnSquareIcon aria-hidden="true" />
          <span>{t('status.gitPrOpenOnGitHub')}</span>
        </button>
        <button
          type="button"
          role="menuitem"
          className={`${itemBase} ${itemDefault}`}
          onClick={() => {
            setMenuAnchor(null);
            void openUrl(filesUrl);
          }}
        >
          <DocumentTextIcon aria-hidden="true" />
          <span>{t('status.gitPrOpenFilesChanged')}</span>
        </button>
        <div className="my-0.5 border-t border-neutral-200 dark:border-zinc-700" role="separator" />
        <button
          type="button"
          role="menuitem"
          className={`${itemBase} ${itemDefault}`}
          onClick={() => {
            setMenuAnchor(null);
            copyText(href);
          }}
        >
          <LinkIcon aria-hidden="true" />
          <span>{t('status.gitPrCopyLink')}</span>
        </button>
        <button
          type="button"
          role="menuitem"
          className={`${itemBase} ${itemDefault}`}
          onClick={() => {
            setMenuAnchor(null);
            copyText(prRef);
          }}
        >
          <ClipboardDocumentIcon aria-hidden="true" />
          <span>{t('status.gitPrCopyRef')}</span>
        </button>
        {pr?.head_branch && (
          <button
            type="button"
            role="menuitem"
            className={`${itemBase} ${itemDefault}`}
            onClick={() => {
              setMenuAnchor(null);
              copyText(pr.head_branch!);
            }}
          >
            <CodeBracketIcon aria-hidden="true" />
            <span>{t('status.gitPrCopyBranch')}</span>
          </button>
        )}
        <div className="my-0.5 border-t border-neutral-200 dark:border-zinc-700" role="separator" />
        <button
          type="button"
          role="menuitem"
          className={`${itemBase} ${itemDefault}`}
          onClick={() => {
            setMenuAnchor(null);
            void refreshPullRequestStatus({
              owner: parsed.owner,
              repo: parsed.repo,
              number: parsed.number,
            }).catch(() => undefined);
            if (activeChatId) {
              void refreshActiveChatPullRequests().catch(() => undefined);
            }
          }}
        >
          <ArrowPathIcon aria-hidden="true" />
          <span>{t('status.gitPrRefreshStatus')}</span>
        </button>
      </ContextMenu>
    ) : null;

  return (
    <>
      <a
        ref={anchorRef}
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        onClick={(e) => {
          closeNow();
          onClick(e);
        }}
        onMouseEnter={handleChipEnter}
        onMouseLeave={onLeave}
        onContextMenu={(e) => {
          e.preventDefault();
          e.stopPropagation();
          closeNow();
          setMenuAnchor({ x: e.clientX, y: e.clientY });
        }}
        data-pr-chip={parsed.key}
        data-pr-state={toneKey}
        aria-label={ariaLabel}
        className={`group/pr inline-flex max-w-full items-center gap-1 mx-[0.15em] px-1.5 py-[0.06em] align-[-0.18em] border text-[0.84em] font-medium leading-[1.35] no-underline transition-colors cursor-pointer whitespace-nowrap ${CHIP_TONE_CLASSES[toneKey]}`}
      >
        <PrStateIcon
          pr={pr}
          fallback
          className={`h-[1.05em] w-[1.05em] shrink-0 ${isLoading ? 'animate-pulse' : ''}`}
        />
        {isBareUrl ? (
          pr?.title ? (
            <>
              <span className={`shrink-0 font-mono ${NUMBER_TONE_CLASSES[toneKey]}`}>
                #{parsed.number}
                {subpathSuffix}
              </span>
              <span className="min-w-0 max-w-[24em] truncate font-sans">{pr.title}</span>
            </>
          ) : (
            <span className="min-w-0 truncate font-mono">
              {parsed.repo}#{parsed.number}
              {subpathSuffix}
            </span>
          )
        ) : (
          <span className="min-w-0 truncate">{children}</span>
        )}
        {ciBadge && (
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${ciBadge.dotClassName}`}
            aria-hidden="true"
          />
        )}
      </a>
      {hoverPopover}
      {contextMenu}
    </>
  );
};
