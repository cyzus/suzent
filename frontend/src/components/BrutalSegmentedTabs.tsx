import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';

export interface BrutalSegmentedTab<T extends string> {
  id: T;
  label: string;
  /** Optional trailing content, e.g. a count badge. */
  trailing?: React.ReactNode;
  /** Tooltip; defaults to label. */
  title?: string;
  /** Optional ID of the panel controlled by this tab (sets `aria-controls`). */
  controlsId?: string;
}

interface BrutalSegmentedTabsProps<T extends string> {
  tabs: ReadonlyArray<BrutalSegmentedTab<T>>;
  value: T;
  onChange: (id: T) => void;
  /** Accessible group label. */
  ariaLabel?: string;
  /** Compact height preset when `tabClassName` is not overridden. */
  size?: 'sm' | 'md';
  /** Layout classes for the outer container (margins, etc.). */
  className?: string;
  /** Themed container chrome: border, background, shadow. Overridable per usage. */
  containerClassName?: string;
  /** Background classes for the animated active slider. */
  sliderClassName?: string;
  /** Text classes for the active tab (sits above the slider). */
  activeTextClassName?: string;
  /** Text classes for inactive tabs. */
  inactiveTextClassName?: string;
  /** Sizing/typography classes applied to every tab button. */
  tabClassName?: string;
}

export function BrutalSegmentedTabs<T extends string>({
  tabs,
  value,
  onChange,
  ariaLabel,
  size = 'md',
  className = '',
  containerClassName = 'border border-neutral-200 bg-neutral-100/90 dark:border-zinc-700 dark:bg-zinc-900',
  sliderClassName = 'bg-white shadow-xs dark:bg-zinc-700',
  activeTextClassName = 'text-neutral-900 dark:text-white',
  inactiveTextClassName = 'text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-white',
  tabClassName,
}: BrutalSegmentedTabsProps<T>): React.ReactElement {
  const resolvedTabClassName =
    tabClassName ??
    (size === 'sm'
      ? 'px-2.5 py-1 font-sans text-xs font-medium normal-case tracking-normal'
      : 'px-2 py-0.5 text-[10px] md:text-sm font-bold');
  const navRef = useRef<HTMLDivElement>(null);
  const prevValueRef = useRef<T>(value);
  const [slider, setSlider] = useState({ left: 0, width: 0, animate: false });

  useLayoutEffect(() => {
    const node = navRef.current;
    if (!node) return;

    const valueChanged = prevValueRef.current !== value;
    prevValueRef.current = value;

    const measure = (animate: boolean): void => {
      const activeBtn = node.querySelector<HTMLButtonElement>(`button[data-tab="${value}"]`);
      const nextLeft = activeBtn ? activeBtn.offsetLeft : 0;
      const nextWidth = activeBtn ? activeBtn.offsetWidth : 0;
      setSlider((prev) => {
        const shouldAnimate = animate && prev.width > 0 && nextWidth > 0;
        if (prev.left === nextLeft && prev.width === nextWidth && prev.animate === shouldAnimate) {
          return prev;
        }
        return { left: nextLeft, width: nextWidth, animate: shouldAnimate };
      });
    };

    measure(valueChanged);
    const handleResize = (): void => measure(false);
    const observer = new ResizeObserver(handleResize);
    observer.observe(node);
    const details = node.closest('details');
    details?.addEventListener('toggle', handleResize);
    return () => {
      observer.disconnect();
      details?.removeEventListener('toggle', handleResize);
    };
  }, [value, tabs]);

  // Re-measure once fonts/layout settle after mount, matching the legacy nav timing.
  useEffect(() => {
    const node = navRef.current;
    if (!node) return;
    const timeout = setTimeout(() => {
      const activeBtn = node.querySelector<HTMLButtonElement>(`button[data-tab="${value}"]`);
      if (!activeBtn) return;
      const nextLeft = activeBtn.offsetLeft;
      const nextWidth = activeBtn.offsetWidth;
      setSlider((prev) =>
        prev.left === nextLeft && prev.width === nextWidth
          ? prev
          : { left: nextLeft, width: nextWidth, animate: false }
      );
    }, 10);
    return () => clearTimeout(timeout);
  }, [value, tabs]);

  return (
    <div
      ref={navRef}
      role={ariaLabel ? 'group' : undefined}
      aria-label={ariaLabel}
      className={`relative flex items-center p-0.5 ${containerClassName} ${className}`}
    >
      {/* Animated active-tab slider */}
      <div
        className={`absolute top-0.5 bottom-0.5 pointer-events-none ${slider.animate ? 'transition-all duration-300 ease-out' : ''} ${sliderClassName}`}
        style={{ left: slider.left, width: slider.width }}
      />
      {tabs.map((tab) => (
        <button
          key={tab.id}
          data-tab={tab.id}
          type="button"
          aria-pressed={value === tab.id}
          aria-controls={tab.controlsId}
          onClick={() => onChange(tab.id)}
          title={tab.title ?? tab.label}
          className={`relative z-10 flex items-center justify-center gap-1 uppercase whitespace-nowrap tracking-wide transition-colors ${resolvedTabClassName} ${value === tab.id ? activeTextClassName : inactiveTextClassName}`}
        >
          <span className="truncate">{tab.label}</span>
          {tab.trailing}
        </button>
      ))}
    </div>
  );
}
