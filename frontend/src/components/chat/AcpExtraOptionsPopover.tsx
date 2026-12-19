import React from 'react';
import { createPortal } from 'react-dom';
import { AdjustmentsHorizontalIcon } from '@heroicons/react/24/outline';
import type { AcpSessionConfigOption } from '../../types/api';
import { isImeComposing } from '../../lib/ime';

interface AcpExtraOptionsPopoverProps {
  options: AcpSessionConfigOption[];
  disabled?: boolean;
  onChange: (configId: string, currentValue: string, nextVal: string) => void;
}

const INACTIVE_VALUES = new Set(['off', 'default', 'false', 'none', 'auto']);

function isNonDefaultOption(opt: AcpSessionConfigOption): boolean {
  const v = (opt.currentValue || '').trim().toLowerCase();
  if (!v || INACTIVE_VALUES.has(v)) return false;
  return opt.options[0]?.value !== opt.currentValue;
}

export const AcpExtraOptionsPopover: React.FC<AcpExtraOptionsPopoverProps> = ({
  options,
  disabled = false,
  onChange,
}) => {
  const [open, setOpen] = React.useState(false);
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  const panelRef = React.useRef<HTMLDivElement>(null);
  const [pos, setPos] = React.useState<{ right: number; bottom: number } | null>(null);

  const activeBadges = React.useMemo(
    () =>
      options.filter(isNonDefaultOption).map((opt) => {
        const choice = opt.options.find((c) => c.value === opt.currentValue);
        const choiceLabel = choice?.name || opt.currentValue;
        if (choiceLabel.toLowerCase() === 'on') return opt.name.replace(/\s+mode$/i, '');
        return choiceLabel;
      }),
    [options]
  );

  const updatePos = React.useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPos({
      right: Math.max(8, window.innerWidth - rect.right),
      bottom: window.innerHeight - rect.top + 6,
    });
  }, []);

  React.useLayoutEffect(() => {
    if (!open) {
      setPos(null);
      return;
    }
    updatePos();
    window.addEventListener('resize', updatePos);
    window.addEventListener('scroll', updatePos, true);
    return () => {
      window.removeEventListener('resize', updatePos);
      window.removeEventListener('scroll', updatePos, true);
    };
  }, [open, updatePos]);

  React.useEffect(() => {
    if (!open) return;
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (triggerRef.current?.contains(target) || panelRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (isImeComposing(e) || e.key !== 'Escape') return;
      setOpen(false);
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  React.useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  if (options.length === 0) return null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        aria-expanded={open}
        title={options.map((o) => `${o.name}: ${o.currentValue}`).join(' · ')}
        onClick={() => setOpen((v) => !v)}
        className={`inline-flex h-6 items-center gap-1 text-xs font-sans font-medium transition-colors focus:outline-hidden disabled:opacity-40 disabled:cursor-not-allowed ${
          open || activeBadges.length > 0
            ? 'text-brutal-black dark:text-white'
            : 'text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white'
        }`}
      >
        <AdjustmentsHorizontalIcon className="w-3.5 h-3.5 shrink-0 stroke-2" aria-hidden="true" />
        {activeBadges.length > 0 && (
          <span className="font-semibold truncate max-w-[120px]">{activeBadges.join(' · ')}</span>
        )}
      </button>

      {open &&
        pos &&
        createPortal(
          <div
            ref={panelRef}
            className="fixed z-9999 min-w-[230px] max-w-[290px] bg-white dark:bg-zinc-800 border border-neutral-300 dark:border-zinc-600 shadow-lg p-2.5 flex flex-col gap-2.5 animate-brutal-drop"
            style={{ right: pos.right, bottom: pos.bottom }}
          >
            {options.map((opt) => (
              <div key={opt.id} className="flex flex-col gap-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-xs font-semibold text-brutal-black dark:text-white">
                    {opt.name}
                  </span>
                </div>
                {opt.description && (
                  <p className="text-[11px] leading-snug text-neutral-500 dark:text-neutral-400">
                    {opt.description}
                  </p>
                )}
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {opt.options.map((choice) => {
                    const selected = choice.value === opt.currentValue;
                    return (
                      <button
                        key={choice.value}
                        type="button"
                        disabled={disabled}
                        title={choice.description || undefined}
                        onClick={() => onChange(opt.id, opt.currentValue, choice.value)}
                        className={`px-2 py-0.5 text-xs font-medium border transition-colors ${
                          selected
                            ? 'border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
                            : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700'
                        }`}
                      >
                        {choice.name || choice.value}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>,
          document.body
        )}
    </>
  );
};
