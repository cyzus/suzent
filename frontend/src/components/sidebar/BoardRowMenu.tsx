import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { isImeComposing } from '../../lib/ime';
import { menuFrame, placeMenu } from '../../lib/menuPlacement';

export interface BoardRowMenuItem {
  key: string;
  label: string;
  danger?: boolean;
  onSelect: () => void;
}

interface BoardRowMenuProps {
  anchor: { x: number; y: number };
  title: string;
  items: BoardRowMenuItem[];
  onClose: () => void;
}

/**
 * Right-click menu for a session or task row on the board. Portalled into
 * document.body so the panel's scroll container never clips it.
 */
export function BoardRowMenu({
  anchor,
  title,
  items,
  onClose,
}: BoardRowMenuProps): React.ReactElement {
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null);

  useEffect(() => {
    if (!menuRef.current) return;
    const frame = menuFrame(8);
    menuRef.current.style.maxWidth = `${Math.max(0, frame.right - frame.left)}px`;
    menuRef.current.style.maxHeight = `${Math.max(0, frame.bottom - frame.top)}px`;
    const placed = placeMenu(
      anchor.x,
      anchor.y,
      menuRef.current.offsetWidth,
      menuRef.current.offsetHeight,
      frame
    );
    setPosition({ left: placed.left, top: placed.top });
    menuRef.current.querySelector<HTMLButtonElement>('button')?.focus();
  }, [anchor]);

  useEffect(() => {
    const onMouseDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) onClose();
    };
    const onContextMenu = (e: MouseEvent) => {
      if (menuRef.current?.contains(e.target as Node)) e.preventDefault();
    };
    const onKey = (e: KeyboardEvent) => {
      if (isImeComposing(e)) return;
      if (e.key === 'Escape') onClose();
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      const buttons = [...(menuRef.current?.querySelectorAll('button') ?? [])];
      if (buttons.length === 0) return;
      e.preventDefault();
      const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      buttons[(current + step + buttons.length) % buttons.length].focus();
    };
    const onScroll = () => onClose();
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKey);
    document.addEventListener('contextmenu', onContextMenu);
    window.addEventListener('blur', onClose);
    document.addEventListener('scroll', onScroll, true);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('contextmenu', onContextMenu);
      window.removeEventListener('blur', onClose);
      document.removeEventListener('scroll', onScroll, true);
    };
  }, [onClose]);

  return createPortal(
    <div
      ref={menuRef}
      role="menu"
      aria-label={title}
      style={{
        position: 'fixed',
        left: position?.left ?? -9999,
        top: position?.top ?? -9999,
        visibility: position ? 'visible' : 'hidden',
        zIndex: 9999,
      }}
      className="min-w-[180px] max-w-[260px] border border-neutral-300 bg-white py-1 shadow-lg dark:border-zinc-700 dark:bg-zinc-900"
    >
      <p className="truncate border-b border-neutral-100 px-3 py-1.5 text-[11px] font-medium text-neutral-500 dark:border-zinc-800 dark:text-zinc-400">
        {title}
      </p>
      {items.map((item) => (
        <button
          key={item.key}
          type="button"
          role="menuitem"
          onClick={() => {
            item.onSelect();
            onClose();
          }}
          className={`block w-full px-3 py-2 text-left text-xs font-medium transition-colors focus-visible:outline-hidden ${
            item.danger
              ? 'text-brutal-red hover:bg-brutal-red/10 focus-visible:bg-brutal-red/10 dark:hover:bg-brutal-red/15 dark:focus-visible:bg-brutal-red/15'
              : 'text-neutral-800 hover:bg-neutral-100 hover:text-zinc-900 focus-visible:bg-neutral-100 dark:text-neutral-100 dark:hover:bg-zinc-800 dark:focus-visible:bg-zinc-800'
          }`}
        >
          {item.label}
        </button>
      ))}
    </div>,
    document.body
  );
}
