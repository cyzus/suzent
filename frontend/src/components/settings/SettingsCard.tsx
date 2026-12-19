import React from 'react';
import { BrutalButton } from '../BrutalButton';

type IconTone = 'blue' | 'green' | 'black' | 'neutral';

const ICON_TONE: Record<IconTone, string> = {
  blue: 'text-neutral-700 dark:text-zinc-300',
  green: 'text-emerald-600 dark:text-emerald-400',
  black: 'text-neutral-900 dark:text-zinc-100',
  neutral: 'text-neutral-500 dark:text-zinc-400',
};

interface SectionCardHeaderProps {
  /** Heroicon-style svg path(s) rendered inside the icon tile. */
  icon?: React.ReactNode;
  iconTone?: IconTone;
  title: string;
  description?: React.ReactNode;
  /** Controls aligned to the right of the header (badge, toggle, button…). */
  actions?: React.ReactNode;
  className?: string;
}

/**
 * Standard header for a section card: optional icon tile + title + description,
 * with an optional right-aligned actions slot. Replaces the hand-rolled
 * `flex items-start gap-4` header blocks that drifted across tabs.
 */
export function SectionCardHeader({
  icon,
  iconTone = 'blue',
  title,
  description,
  actions,
  className = '',
}: SectionCardHeaderProps): React.ReactElement {
  return (
    <div
      className={`mb-3 flex flex-col gap-3 sm:flex-row sm:justify-between ${description ? 'sm:items-start' : 'sm:items-center'} ${className}`}
    >
      <div className={`flex min-w-0 gap-2.5 ${description ? 'items-start' : 'items-center'}`}>
        {icon && (
          <div
            className={`flex h-6 w-6 shrink-0 items-center justify-center ${description ? 'mt-0.5' : ''} ${ICON_TONE[iconTone]}`}
          >
            {icon}
          </div>
        )}
        <div className="min-w-0">
          <h3 className="text-sm font-semibold tracking-tight text-neutral-900 dark:text-white sm:text-base sm:leading-6">
            {title}
          </h3>
          {description && (
            <p className="mt-0.5 max-w-2xl text-xs leading-relaxed text-neutral-500 dark:text-neutral-400 sm:text-sm sm:leading-5">
              {description}
            </p>
          )}
        </div>
      </div>
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end">{actions}</div>
      )}
    </div>
  );
}

interface GridCardProps {
  /** Main heading shown in the header strip. */
  title: React.ReactNode;
  /** Optional secondary line under the title. */
  subtitle?: React.ReactNode;
  /** When provided, shows a status dot (filled green when true, hollow when false). */
  active?: boolean;
  /** Custom controls aligned to the right of the header strip (overrides the status dot). */
  headerRight?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

/**
 * Grid card laid out in responsive multi-column grids (model roles, social
 * platforms) with a quiet hairline boundary rather than heavy nested black boxes.
 */
export function GridCard({
  title,
  subtitle,
  active,
  headerRight,
  className = '',
  children,
}: GridCardProps): React.ReactElement {
  return (
    <div
      className={`flex flex-col border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900 dark:text-white ${className}`}
    >
      <div className="flex items-center justify-between gap-3 border-b border-neutral-200 bg-neutral-50 p-3 dark:border-zinc-700 dark:bg-zinc-800/60">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold tracking-tight text-neutral-900 dark:text-white">
            {title}
          </div>
          {subtitle && (
            <div className="text-xs text-neutral-500 dark:text-neutral-400 normal-case font-normal mt-0.5">
              {subtitle}
            </div>
          )}
        </div>
        {headerRight ??
          (active !== undefined && (
            <div
              className={`w-3 h-3 border shrink-0 ${active ? 'border-emerald-600 bg-emerald-500 dark:border-emerald-400 dark:bg-emerald-400' : 'border-neutral-300 bg-transparent dark:border-zinc-600'}`}
            />
          ))}
      </div>
      <div className="flex-1">{children}</div>
    </div>
  );
}

interface SettingsCardProps {
  className?: string;
  children: React.ReactNode;
}

/**
 * Standard full-width settings section: borderless outer container separated by
 * a clean 1px top hairline and vertical whitespace on a solid surface.
 */
export function SettingsCard({ className = '', children }: SettingsCardProps): React.ReactElement {
  return (
    <div
      className={`border-t border-neutral-200 bg-white pt-5 pb-2 first:border-t-0 first:pt-0 dark:border-zinc-800 dark:bg-zinc-900 dark:text-white ${className}`}
    >
      {children}
    </div>
  );
}

interface SettingsPageProps {
  className?: string;
  children: React.ReactNode;
}

/** Consistent vertical rhythm and bottom breathing room for every settings tab. */
export function SettingsPage({ className = '', children }: SettingsPageProps): React.ReactElement {
  return <div className={`space-y-5 pb-10 ${className}`}>{children}</div>;
}

interface CollapsibleSettingsCardProps extends Omit<SectionCardHeaderProps, 'actions'> {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  openLabel: string;
  closeLabel: string;
  children: React.ReactNode;
}

/** A compact summary row that reveals infrequently used creation forms. */
export function CollapsibleSettingsCard({
  open,
  onOpenChange,
  openLabel,
  closeLabel,
  children,
  ...headerProps
}: CollapsibleSettingsCardProps): React.ReactElement {
  return (
    <SettingsCard>
      <SectionCardHeader
        {...headerProps}
        className={open ? headerProps.className : 'mb-0!'}
        actions={
          <BrutalButton
            type="button"
            variant="default"
            surface="flat"
            size="xs"
            aria-expanded={open}
            onClick={() => onOpenChange(!open)}
          >
            <span aria-hidden="true">{open ? '−' : '+'}</span>
            {open ? closeLabel : openLabel}
          </BrutalButton>
        }
      />
      {open && children}
    </SettingsCard>
  );
}

interface SettingsGridProps {
  density?: 'compact' | 'comfortable';
  className?: string;
  children: React.ReactNode;
}

/** Container-driven card grid that adapts to the settings pane, not the window. */
export function SettingsGrid({
  density = 'comfortable',
  className = '',
  children,
}: SettingsGridProps): React.ReactElement {
  const columns =
    density === 'compact'
      ? 'grid-cols-[repeat(auto-fit,minmax(min(100%,19rem),1fr))]'
      : 'grid-cols-[repeat(auto-fit,minmax(min(100%,23rem),1fr))]';

  return <div className={`grid items-start gap-4 ${columns} ${className}`}>{children}</div>;
}

type BadgeTone = 'green' | 'blue' | 'amber' | 'red' | 'neutral';

const BADGE_TONE: Record<BadgeTone, string> = {
  green:
    'border-emerald-200/70 bg-emerald-50/50 text-emerald-700 dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/20',
  blue: 'border-neutral-200 bg-neutral-100/80 text-neutral-700 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700',
  amber:
    'border-amber-200/80 bg-amber-50/60 text-amber-800 dark:bg-amber-400/10 dark:text-amber-200 dark:border-amber-400/20',
  red: 'border-red-200/80 bg-red-50/60 text-red-700 dark:bg-red-400/10 dark:text-red-300 dark:border-red-400/20',
  neutral:
    'border-neutral-200 bg-neutral-50 text-neutral-600 dark:bg-white/5 dark:text-zinc-400 dark:border-white/15',
};

interface BadgeProps {
  tone?: BadgeTone;
  icon?: React.ReactNode;
  title?: string;
  className?: string;
  children: React.ReactNode;
}

/**
 * Small status pill with a crisp 1px hairline border. Replaces hand-rolled
 * badges that were duplicated across the sync UI (connected, signed-in, lock).
 */
export function Badge({
  tone = 'neutral',
  icon,
  title,
  className = '',
  children,
}: BadgeProps): React.ReactElement {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1.5 border px-2 py-0.5 text-[11px] font-medium leading-4 ${BADGE_TONE[tone]} ${className}`}
    >
      {icon}
      {children}
    </span>
  );
}

interface SettingsListActionProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  tone?: 'blue' | 'red' | 'neutral';
  active?: boolean;
}

/**
 * Standard soft action button for list items (edit, remove, test, etc).
 */
export function SettingsListAction({
  tone = 'neutral',
  active,
  className = '',
  children,
  ...props
}: SettingsListActionProps): React.ReactElement {
  let colorClasses = '';
  if (active) {
    colorClasses =
      'bg-neutral-900 text-white border-neutral-900 dark:bg-white/10 dark:text-zinc-100 dark:border-white/25';
  } else if (tone === 'blue') {
    colorClasses =
      'border-neutral-300 dark:border-zinc-600 bg-transparent text-neutral-800 dark:text-neutral-200 hover:border-neutral-500 hover:text-neutral-950 dark:hover:border-zinc-400 dark:hover:text-white hover:bg-neutral-100/80 dark:hover:bg-zinc-800';
  } else if (tone === 'red') {
    colorClasses =
      'border-neutral-300 dark:border-zinc-600 bg-transparent text-neutral-700 dark:text-neutral-300 hover:border-red-300 hover:text-red-700 dark:hover:border-red-400/50 dark:hover:text-red-300 hover:bg-red-50/70 dark:hover:bg-red-950/30';
  } else {
    colorClasses =
      'border-neutral-300 dark:border-zinc-600 bg-transparent text-neutral-700 dark:text-neutral-300 hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-800';
  }

  return (
    <button
      className={`inline-flex h-7 items-center justify-center border px-2.5 text-xs font-medium whitespace-nowrap shadow-none transition-colors disabled:opacity-50 ${colorClasses} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

interface SettingsListItemProps {
  children: React.ReactNode;
  className?: string;
}

/**
 * Common wrapper for discrete list items in settings (MCP servers, Cron Jobs, ACP agents).
 * Uses a shadowless 1px hairline border on a solid surface inside borderless SettingsCard sections.
 */
export function SettingsListItem({
  children,
  className = '',
}: SettingsListItemProps): React.ReactElement {
  return (
    <div
      className={`group animate-none! relative overflow-hidden border border-neutral-200 bg-white text-neutral-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-neutral-100 ${className}`}
    >
      <div className="relative z-10 w-full h-full flex flex-col">{children}</div>
    </div>
  );
}
