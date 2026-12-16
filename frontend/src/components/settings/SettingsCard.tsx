import React from 'react';
import { BrutalButton } from '../BrutalButton';

type IconTone = 'blue' | 'green' | 'black' | 'neutral';

const ICON_TONE: Record<IconTone, string> = {
  blue: 'bg-brutal-blue text-white dark:bg-blue-400/10 dark:text-blue-300 dark:border-blue-400/25',
  green:
    'bg-brutal-green text-brutal-black dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/25',
  black: 'bg-brutal-black text-white',
  neutral: 'bg-neutral-100 text-brutal-black dark:bg-zinc-700 dark:text-white',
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
      className={`mb-3 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between ${className}`}
    >
      <div className="flex min-w-0 items-start gap-3">
        {icon && (
          <div
            className={`flex h-9 w-9 shrink-0 items-center justify-center border-2 border-brutal-black dark:border-zinc-500 ${ICON_TONE[iconTone]}`}
          >
            {icon}
          </div>
        )}
        <div className="min-w-0">
          <h3 className="text-base font-black uppercase leading-tight sm:text-lg sm:leading-7">
            {title}
          </h3>
          {description && (
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-neutral-600 dark:text-neutral-400 sm:text-sm sm:leading-5">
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
      className={`flex flex-col border-2 border-brutal-black bg-white dark:border-zinc-600 dark:bg-zinc-900 dark:text-white ${className}`}
    >
      <div className="flex items-center justify-between gap-3 border-b-2 border-brutal-black bg-neutral-50 p-3 dark:border-zinc-600 dark:bg-zinc-800/60">
        <div className="min-w-0">
          <div className="truncate text-base font-black uppercase tracking-wide">{title}</div>
          {subtitle && (
            <div className="text-xs text-neutral-500 dark:text-neutral-400 normal-case font-normal mt-0.5">
              {subtitle}
            </div>
          )}
        </div>
        {headerRight ??
          (active !== undefined && (
            <div
              className={`w-3.5 h-3.5 border-2 border-brutal-black shrink-0 ${active ? 'bg-brutal-green' : 'bg-transparent dark:border-zinc-500'}`}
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
            variant={open ? 'default' : 'primary'}
            surface={open ? 'flat' : 'raised'}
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
    'bg-brutal-green text-brutal-black dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/25',
  blue: 'bg-brutal-blue text-white dark:bg-blue-400/10 dark:text-blue-300 dark:border-blue-400/25',
  amber:
    'bg-amber-400 text-brutal-black dark:bg-amber-400/10 dark:text-amber-200 dark:border-amber-400/25',
  red: 'bg-brutal-red text-white dark:bg-red-400/10 dark:text-red-300 dark:border-red-400/25',
  neutral:
    'bg-neutral-100 text-brutal-black dark:bg-white/5 dark:text-zinc-300 dark:border-white/15',
};

interface BadgeProps {
  tone?: BadgeTone;
  icon?: React.ReactNode;
  title?: string;
  className?: string;
  children: React.ReactNode;
}

/**
 * Small status pill with the shared brutalist border. Replaces the hand-rolled
 * `<span className="px-2 py-1 border-2 border-brutal-black text-[10px]…">`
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
      className={`inline-flex items-center gap-1.5 border-2 border-brutal-black px-2 py-0.5 text-[10px] font-bold uppercase ${BADGE_TONE[tone]} ${className}`}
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
      'bg-brutal-black text-white border-brutal-black dark:bg-white/10 dark:text-zinc-100 dark:border-white/25';
  } else if (tone === 'blue') {
    colorClasses =
      'border-brutal-black dark:border-zinc-600 bg-transparent text-brutal-black dark:text-neutral-300 hover:border-brutal-blue hover:text-brutal-blue dark:hover:border-blue-400 dark:hover:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20';
  } else if (tone === 'red') {
    colorClasses =
      'border-brutal-black dark:border-zinc-600 bg-transparent text-brutal-black dark:text-neutral-300 hover:border-brutal-red hover:text-brutal-red dark:hover:border-red-400 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20';
  } else {
    colorClasses =
      'border-brutal-black dark:border-zinc-600 bg-transparent text-brutal-black dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-zinc-800';
  }

  return (
    <button
      className={`px-3 py-1 border-2 text-[11px] font-bold uppercase whitespace-nowrap transition-colors disabled:opacity-50 ${colorClasses} ${className}`}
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
 * Uses a shadowless 2px Neo-Brutalist border on a solid surface inside borderless SettingsCard sections.
 */
export function SettingsListItem({
  children,
  className = '',
}: SettingsListItemProps): React.ReactElement {
  return (
    <div
      className={`group animate-none! relative overflow-hidden border-2 border-brutal-black bg-white text-neutral-900 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-100 ${className}`}
    >
      <div className="relative z-10 w-full h-full flex flex-col">{children}</div>
    </div>
  );
}
