import React from 'react';
import { useI18n } from '../i18n';

interface BrutalDeleteOverlayProps {
  onConfirm: (e: React.MouseEvent) => void;
  onCancel: (e: React.MouseEvent) => void;
  isDeleting?: boolean;
  title?: string;
  confirmText?: string;
  cancelText?: string;
  layout?: 'vertical' | 'horizontal';
}

export const BrutalDeleteOverlay: React.FC<BrutalDeleteOverlayProps> = ({
  onConfirm,
  onCancel,
  isDeleting = false,
  title,
  confirmText,
  cancelText,
  layout = 'vertical',
}) => {
  const { t } = useI18n();
  const effectiveTitle = title ?? t('deleteOverlay.title');
  const effectiveConfirmText = confirmText ?? t('deleteOverlay.confirm');
  const effectiveCancelText = cancelText ?? t('deleteOverlay.cancel');
  const isVertical = layout === 'vertical';

  return (
    <div className="absolute inset-0 bg-red-50/95 dark:bg-zinc-900/95 z-30 animate-brutal-pop">
      <div className="absolute pointer-events-none inset-0 border border-brutal-red/40" />
      <div
        className={`relative h-full flex ${isVertical ? 'flex-col items-center justify-center gap-2 p-2' : 'items-center justify-between px-3'} z-10`}
      >
        <span
          className={`${isVertical ? 'text-sm' : 'text-xs'} font-semibold text-brutal-red text-center`}
        >
          {effectiveTitle}
        </span>
        <div className={`flex ${isVertical ? 'gap-2' : 'gap-1.5'}`}>
          <button
            onClick={onConfirm}
            disabled={isDeleting}
            className="px-2.5 py-1 bg-brutal-red text-white text-[11px] font-semibold disabled:opacity-50 hover:opacity-90 transition-opacity border border-brutal-red"
          >
            {isDeleting ? '...' : effectiveConfirmText}
          </button>
          <button
            onClick={onCancel}
            className="px-2.5 py-1 bg-white dark:bg-zinc-800 border border-neutral-300 dark:border-zinc-600 text-neutral-700 dark:text-neutral-200 text-[11px] font-medium hover:border-neutral-400 hover:bg-neutral-50 dark:hover:bg-zinc-700 transition-colors"
          >
            {effectiveCancelText}
          </button>
        </div>
      </div>
    </div>
  );
};
