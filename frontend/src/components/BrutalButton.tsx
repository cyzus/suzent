import React from 'react';

type ButtonVariant =
  | 'default'
  | 'light' // always-white surface
  | 'primary' // monochrome ink
  | 'success' // green
  | 'danger' // red
  | 'warning' // yellow
  | 'dark' // black
  | 'ghost';
type ButtonSize = 'xs' | 'sm' | 'md' | 'icon' | 'icon-lg';
type ButtonSurface = 'raised' | 'flat';

interface BrutalActionStyleOptions {
  variant?: ButtonVariant;
  size?: ButtonSize;
  surface?: ButtonSurface;
  isActive?: boolean;
  disabled?: boolean;
  className?: string;
}

function getVariantStyles(
  variant: ButtonVariant,
  surface: ButtonSurface,
  isActive: boolean
): string {
  if (variant === 'ghost') {
    return isActive
      ? 'border border-transparent bg-neutral-200 text-brutal-black dark:bg-zinc-700 dark:text-white transition-colors shadow-none'
      : 'border border-transparent bg-transparent hover:bg-neutral-100 active:bg-neutral-200/70 dark:hover:bg-zinc-700 dark:active:bg-zinc-600 transition-colors shadow-none';
  }
  if (surface === 'flat') {
    switch (variant) {
      case 'primary':
        return 'border border-zinc-900 bg-zinc-900 text-white hover:bg-zinc-800 dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-200 transition-colors shadow-none';
      case 'success':
        return 'border border-emerald-700/80 bg-emerald-600/90 text-white hover:bg-emerald-700 transition-colors shadow-none';
      case 'danger':
        return 'border border-brutal-red bg-brutal-red text-white hover:opacity-90 transition-opacity shadow-none';
      case 'warning':
        return 'border border-amber-400/80 bg-amber-100 text-amber-950 hover:bg-amber-200/80 dark:border-amber-500/60 dark:bg-amber-500/20 dark:text-amber-200 transition-colors shadow-none';
      case 'dark':
        return 'border border-neutral-900 bg-neutral-900 text-white hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 dark:hover:bg-white transition-colors shadow-none';
      case 'light':
        return 'border border-neutral-300 bg-white text-neutral-800 hover:border-neutral-400 hover:bg-neutral-50 transition-colors shadow-none';
      case 'default':
      default:
        return isActive
          ? 'border border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 transition-colors shadow-none'
          : 'border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 text-neutral-700 dark:text-neutral-200 hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:hover:border-zinc-500 dark:hover:bg-zinc-700 transition-colors shadow-none';
    }
  }
  switch (variant) {
    case 'primary':
      return 'border border-zinc-900 bg-zinc-900 text-white shadow-xs hover:bg-zinc-800 active:translate-y-px dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-200 transition-all';
    case 'success':
      return 'border border-emerald-700/80 bg-emerald-600/90 text-white shadow-xs hover:bg-emerald-700 active:translate-y-px transition-all';
    case 'danger':
      return 'border border-brutal-red bg-brutal-red text-white shadow-xs hover:opacity-90 active:translate-y-px transition-all';
    case 'warning':
      return 'border border-amber-400/80 bg-amber-100 text-amber-950 shadow-xs hover:bg-amber-200/80 active:translate-y-px dark:border-amber-500/60 dark:bg-amber-500/20 dark:text-amber-200 transition-all';
    case 'dark':
      return 'border border-neutral-900 bg-neutral-900 text-white shadow-xs hover:bg-neutral-800 active:translate-y-px dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 dark:hover:bg-white transition-all';
    case 'light':
      return 'border border-neutral-300 bg-white text-neutral-800 shadow-xs hover:border-neutral-400 hover:bg-neutral-50 active:translate-y-px transition-all';
    case 'default':
    default:
      return isActive
        ? 'border border-neutral-900 bg-neutral-900 text-white shadow-none transition-colors dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
        : 'border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 text-neutral-800 dark:text-white shadow-xs hover:border-neutral-400 hover:bg-neutral-50 active:translate-y-px dark:hover:border-zinc-500 dark:hover:bg-zinc-700 transition-all';
  }
}

function getSizeStyles(size: ButtonSize): string {
  switch (size) {
    case 'xs':
      return 'text-[11px] px-2.5 py-1 gap-1';
    case 'sm':
      return 'text-xs px-3 py-1.5 gap-1.5';
    case 'icon':
      return 'p-1.5 w-8 h-8';
    case 'icon-lg':
      return 'p-0 w-9 h-9';
    case 'md':
    default:
      return 'text-sm px-4 py-2 gap-2';
  }
}

function brutalActionClassName({
  variant = 'default',
  size = 'md',
  surface = 'raised',
  isActive = false,
  disabled = false,
  className = '',
}: BrutalActionStyleOptions): string {
  const baseStyles = 'font-sans font-semibold inline-flex items-center justify-center';
  const isRaised = surface === 'raised' && variant !== 'ghost';
  const disabledStyles = disabled
    ? isRaised
      ? 'opacity-45 cursor-not-allowed active:translate-y-0'
      : 'opacity-45 cursor-not-allowed pointer-events-none'
    : 'cursor-pointer';

  return `${baseStyles} ${getVariantStyles(variant, surface, isActive)} ${getSizeStyles(size)} ${disabledStyles} ${className}`;
}

interface BrutalButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  surface?: ButtonSurface;
  isActive?: boolean; // For toggle buttons: renders in the pressed-in state
}

/**
 * The canonical neo-brutalist action button. Primary/standalone actions use
 * `surface="raised"` (default, `.brutal-btn` drop shadow + press translation);
 * in-panel toggles and secondary toolbar actions pass `surface="flat"` (L0, no shadow).
 */
export const BrutalButton: React.FC<BrutalButtonProps> = ({
  variant = 'default',
  size = 'md',
  surface = 'raised',
  isActive = false,
  className = '',
  children,
  disabled,
  ...props
}) => {
  return (
    <button
      className={brutalActionClassName({ variant, size, surface, isActive, disabled, className })}
      disabled={disabled}
      {...props}
    >
      {children}
    </button>
  );
};

interface BrutalIconButtonProps extends Omit<BrutalButtonProps, 'size' | 'aria-label'> {
  label: string;
  size?: Extract<ButtonSize, 'icon' | 'icon-lg'>;
}

/**
 * Compact L0 icon-only action, fixed in place when pressed.
 * Defaults to borderless/shadowless `variant="ghost"` for header and toolbar chrome;
 * pass a framed variant (`"default"`, `"primary"`, `"danger"`, …) to keep the
 * uniform `2px` black border on `surface="flat"` (`shadow-none`) action buttons.
 */
export const BrutalIconButton: React.FC<BrutalIconButtonProps> = ({
  label,
  variant = 'ghost',
  surface = 'flat',
  size = 'icon',
  title,
  className = '',
  children,
  ...props
}) => (
  <BrutalButton
    variant={variant}
    surface={surface}
    size={size}
    title={title ?? label}
    aria-label={label}
    className={`active:translate-x-0! active:translate-y-0! ${className}`}
    {...props}
  >
    {children}
  </BrutalButton>
);

interface BrutalLinkProps extends React.AnchorHTMLAttributes<HTMLAnchorElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  surface?: ButtonSurface;
}

/** Link counterpart to BrutalButton for external actions with identical chrome. */
export const BrutalLink: React.FC<BrutalLinkProps> = ({
  variant = 'default',
  size = 'md',
  surface = 'raised',
  className = '',
  children,
  ...props
}) => (
  <a className={brutalActionClassName({ variant, size, surface, className })} {...props}>
    {children}
  </a>
);
